"""방 로비 서비스: 생성·입장·준비·시작·퇴장·방장 이양.

- 변경은 모두 `BEGIN IMMEDIATE` 트랜잭션 안에서 실행되고 `rooms.version` 을 +1 한다.
- 멱등성 기록(`idempotency`)은 행동과 같은 트랜잭션에서 한다. 같은 키를 다시 받으면 행동을 실행하지 않는다.
- `notifier.notify` / `revoke` 는 커밋 **후** 호출한다.
- 로그·이벤트에는 토큰·복구 코드·역할 내용을 남기지 않는다 (ID 만).
"""
import hashlib
import hmac
import json
import secrets
import sqlite3
import unicodedata
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass

from ..auth import AuthedPlayer, normalize_code
from ..context import AppContext
from ..db.connection import begin_write
from ..engine import machine
from ..engine.assign import assign_roles
from ..security import idempotency, recovery, tokens
from .errors import ApiError
from .scenarios import get_announcement, get_package, get_pinned_variant, get_variant

ROOM_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ROOM_CODE_LEN = 6
NICKNAME_MAX = 12
PURGE_EVERY_MS = 10 * 60 * 1000
HOST_TRANSFER_STATUSES = ("LOBBY", "RUNNING", "RESULT")  # 방장 이양(수동·자동)이 가능한 방 상태


# ───────────────────────── 트랜잭션 ─────────────────────────


class _Tx:
    def __init__(self) -> None:
        self.notify_rooms: list[str] = []
        self.revoke_players: list[str] = []
        self.host_changed_rooms: list[str] = []

    def host_changed(self, room_id: str) -> None:
        """방장이 (수동·퇴장으로) 바뀌었다: 새 방장이 접속 중이 아니면 Realtime 이 유예를 시작한다."""
        if room_id not in self.host_changed_rooms:
            self.host_changed_rooms.append(room_id)

    def notify(self, room_id: str) -> None:
        if room_id not in self.notify_rooms:
            self.notify_rooms.append(room_id)

    def revoke(self, player_id: str) -> None:
        self.revoke_players.append(player_id)


@contextmanager
def write_tx(conn: sqlite3.Connection, ctx: AppContext | None, room_id=None, *, code=None):
    """쓰기 트랜잭션. 이미 트랜잭션 안이면 중첩 실행(커밋·알림은 바깥 호출자 몫)."""
    tx = _Tx()
    if conn.in_transaction:
        yield tx
        return
    with ctx.writer() if ctx is not None else nullcontext():
        begin_write(conn, room_id, code=code)
        try:
            if ctx is not None:
                now = ctx.clock.now_ms()
                if now - ctx.last_purge_ms > PURGE_EVERY_MS:
                    idempotency.purge(conn, now)
                    ctx.last_purge_ms = now
            yield tx
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    if ctx is not None:
        for rid in tx.notify_rooms:
            ctx.notifier.notify(rid)
        for pid in tx.revoke_players:
            ctx.notifier.revoke(pid)
        hc = getattr(ctx.notifier, "host_changed", None)  # 선택적 알림 (NullNotifier 에는 없다)
        if hc is not None:
            for rid in tx.host_changed_rooms:
                hc(rid)


# ───────────────────────── 결과 타입 ─────────────────────────


@dataclass(frozen=True)
class JoinResult:
    room_code: str
    room_id: str
    player_id: str
    token: str
    seat_no: int
    duplicate: bool


@dataclass(frozen=True)
class ActionResult:
    duplicate: bool


# ───────────────────────── 공통 헬퍼 ─────────────────────────


def _bump(conn, room_id: str, now: int) -> None:
    conn.execute("UPDATE rooms SET version = version + 1, updated_at = ? WHERE id = ?", (now, room_id))


def _event(conn, room_id: str, type_: str, meta: dict, now: int) -> None:
    seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE room_id = ?", (room_id,)).fetchone()[0]
    conn.execute("INSERT INTO events (room_id, seq, type, meta_json, created_at) VALUES (?, ?, ?, ?, ?)",
                 (room_id, seq, type_, json.dumps(meta, separators=(",", ":")), now))


def _room_by_code(conn, code: str):
    return conn.execute("SELECT * FROM rooms WHERE code = ?", (normalize_code(code),)).fetchone()


def _room_not_found() -> ApiError:
    return ApiError(404, "room_not_found", "방을 찾을 수 없습니다.")


def _idem_check(conn, scope: str, request_id: str, fp: str) -> bool:
    """True 면 중복 요청 (행동을 다시 실행하지 않는다)."""
    try:
        return idempotency.check(conn, scope, request_id, fp) == "duplicate"
    except idempotency.IdempotencyConflict:
        raise ApiError(409, "idempotency_key_reuse", "같은 requestId 로 다른 요청을 보냈습니다.") from None


def _player_id_for(ctx: AppContext, scope: str, request_id: str) -> str:
    """requestId 에서 결정적으로 만든 player id (재전송 시 같은 플레이어/토큰을 다시 찾기 위함)."""
    mac = hmac.new(ctx.settings.server_secret, f"pid|{scope}|{request_id}".encode(), hashlib.sha256).hexdigest()
    return "p" + mac[:24]


_INVISIBLE = set("ㅤᅟᅠﾠ⠀᠎͏؜")


def _bad_char(ch: str) -> bool:
    # Mn/Me(결합 표식)·변이 선택자는 보이지 않거나 모양이 같은 중복 닉네임을 만들 수 있어 막는다 (한글 완성형은 해당 없음)
    return (unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Mn", "Me")
            or ch in _INVISIBLE or "︀" <= ch <= "️" or "󠄀" <= ch <= "󠇯")


# 라틴 소문자와 모양이 (거의) 같은 키릴·그리스·기타 문자 → 라틴 (UTS #39 confusables 중 소문자로 접힌 뒤에도 남는 흔한 것만).
# 한글·한자·일본어는 건드리지 않는다. 라틴 내부 혼동(l/I/1, O/0)은 이 표가 아니라 `nick_skeleton` 이 따로 본다.
_CONFUSABLE_TABLE = str.maketrans({
    # 키릴
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "к": "k", "і": "i", "ї": "i", "ј": "j",
    "ѕ": "s", "һ": "h", "ԁ": "d", "ԛ": "q", "ԝ": "w", "ӏ": "l", "ɡ": "g", "ѵ": "v",
    # 그리스
    "α": "a", "ο": "o", "ν": "v", "ρ": "p", "ι": "i", "κ": "k", "υ": "u", "χ": "x", "ϲ": "c", "ϳ": "j",
    # 라틴 확장 (점 없는 i, 긴 s 등)
    "ı": "i", "ſ": "s", "ȷ": "j",
})


# 대문자일 때만 라틴과 모양이 같은 키릴·그리스 (소문자는 모양이 달라 casefold 뒤에는 표로 못 잡는다 → casefold **전에** 접는다).
# 소문자만 접는 표(_CONFUSABLE_TABLE)와 겹쳐도 무해하다. ς(어말 시그마)는 casefold 가 σ 로 바꾸고 c 와 모양이 다르므로 접지 않는다.
_CAPITAL_CONFUSABLE_TABLE = str.maketrans({
    "А": "a", "В": "b", "Е": "e", "К": "k", "М": "m", "Н": "h", "О": "o", "Р": "p", "С": "c", "Т": "t", "У": "y", "Х": "x",
    "І": "i", "Ј": "j", "Ѕ": "s",
    "Α": "a", "Β": "b", "Ε": "e", "Ζ": "z", "Η": "h", "Ι": "i", "Κ": "k", "Μ": "m", "Ν": "n", "Ο": "o", "Ρ": "p", "Τ": "t",
    "Υ": "y", "Χ": "x",
})


def nick_key(nick: str) -> str:
    """중복 판정용 키: NFKC + 대문자 혼동 문자 접기 + 소문자 접기 + 혼동 문자 접기."""
    folded = unicodedata.normalize("NFKC", nick).translate(_CAPITAL_CONFUSABLE_TABLE).casefold().translate(_CONFUSABLE_TABLE)
    return unicodedata.normalize("NFKC", folded)


# 글꼴에 따라 구별되지 않는 글자: 대문자 I · 소문자 l · 숫자 1 · | (키릴/그리스 대문자 І Ι, 키릴 ӏ Ӏ 포함), 숫자 0 · 문자 O.
# 소문자 i(점 있음)와 대문자 L 은 모양이 달라 넣지 않는다.
_BAR_LIKE = "Il1|\u0406\u0399\u04cf\u04c0"
_BAR_TABLE = str.maketrans({**{c: "\x01" for c in _BAR_LIKE}, "0": "o"})
_LOOKALIKE_ONLY = frozenset(_BAR_LIKE + "0Oo")


def nick_skeleton(nick: str) -> str | None:
    """방 안 중복 판정에만 쓰는 보조 키: `nick_key` 에 더해 I/l/1/| 와 0/O 를 접는다. 저장·표시에는 쓰지 않는다.

    닮은 글자로만 된 이름(`l1I`, `O0`)은 흉내 낼 '다른 글자'가 없으므로 접지 않는다(None → `nick_key` 로만 비교).
    """
    n = unicodedata.normalize("NFKC", nick)
    if not any(ch.isalnum() and ch not in _LOOKALIKE_ONLY for ch in n):
        return None
    return nick_key(n.translate(_BAR_TABLE))


def validate_nickname(raw: str) -> str:
    raw = raw or ""
    msg = f"닉네임은 1~{NICKNAME_MAX}자여야 하며 제어·보이지 않는 문자를 쓸 수 없습니다."
    if len(raw) > 256 or any(_bad_char(ch) for ch in raw):
        raise ApiError(400, "invalid_nickname", msg)
    nick = " ".join(raw.split())  # 앞뒤·중복 공백 정리
    if not nick or len(nick) > NICKNAME_MAX or any(_bad_char(ch) for ch in nick):
        raise ApiError(400, "invalid_nickname", msg)
    return nick


def _nickname_taken(conn, room_id: str, nick: str) -> bool:
    key, skeleton = nick_key(nick), nick_skeleton(nick)
    for r in conn.execute("SELECT nickname FROM players WHERE room_id = ?", (room_id,)):
        if nick_key(r["nickname"]) == key or (skeleton is not None and nick_skeleton(r["nickname"]) == skeleton):
            return True
    return False


def _free_seat(conn, room_id: str, capacity: int) -> int | None:
    used = {r[0] for r in conn.execute("SELECT seat_no FROM players WHERE room_id = ?", (room_id,))}
    return next((s for s in range(1, capacity + 1) if s not in used), None)


def _insert_player(conn, ctx, room_id: str, player_id: str, token_hash: str, nick: str, seat: int, now: int) -> None:
    conn.execute(
        "INSERT INTO players (id, room_id, token_hash, nickname, seat_no, joined_at, last_seen_at) VALUES (?,?,?,?,?,?,?)",
        (player_id, room_id, token_hash, nick, seat, now, now))


def join_url(ctx: AppContext, code: str) -> str:
    return f"{ctx.settings.public_base_url}/r/{code}"


# ───────────────────────── 생성 / 입장 ─────────────────────────


def purge_stale_rooms(conn, now: int) -> int:
    """비활성 방 정리 (CASCADE): 로비 6시간 무활동, 종료/중단 방 24시간 경과. 진행 중(RUNNING/RESULT)은 건드리지 않는다."""
    cur = conn.execute(
        "DELETE FROM rooms WHERE (status = 'LOBBY' AND (updated_at < ? OR created_at < ?)) "
        "OR (status IN ('FINISHED','ABORTED') AND updated_at < ?)",
        (now - 6 * 3600 * 1000, now - 12 * 3600 * 1000, now - 24 * 3600 * 1000))
    return cur.rowcount


def create_room(conn, ctx: AppContext, *, request_id: str, fp: str, scenario_id: str, players: int, nickname: str, ip: str | None = None) -> JoinResult:
    pid = _player_id_for(ctx, "new", request_id)
    with write_tx(conn, ctx) as tx:
        if _idem_check(conn, "new", request_id, fp):
            row = conn.execute(
                "SELECT p.seat_no, r.code, r.id AS rid FROM players p JOIN rooms r ON r.id = p.room_id WHERE p.id = ?", (pid,)
            ).fetchone()
            if row is None:
                raise ApiError(409, "request_expired", "이미 처리된 요청이지만 결과를 다시 만들 수 없습니다.")
            token, _ = tokens.derive_token(ctx.settings.server_secret, request_id, pid)
            return JoinResult(row["code"], row["rid"], pid, token, row["seat_no"], True)

        pkg = get_package(ctx, scenario_id)
        if pkg is None:
            if get_announcement(ctx, scenario_id) is not None:
                raise ApiError(409, "episode_unavailable", "아직 제작 중인 에피소드입니다.")
            raise ApiError(404, "scenario_not_found", "시나리오를 찾을 수 없습니다.")
        if players not in pkg.scenario.supportedPlayers or players not in pkg.variants:
            raise ApiError(400, "unsupported_players", "이 시나리오가 지원하지 않는 인원입니다.")
        nick = validate_nickname(nickname)
        rv = pkg.variants[players]
        now = ctx.clock.now_ms()
        purge_stale_rooms(conn, now)
        if conn.execute("SELECT COUNT(*) FROM rooms WHERE status = 'LOBBY'").fetchone()[0] >= ctx.settings.max_lobby_rooms:
            raise ApiError(503, "server_busy", "지금은 방을 더 만들 수 없습니다. 잠시 후 다시 시도하세요.", {"Retry-After": "60"})
        if ip is not None:
            owned = ctx.lobby_owners.setdefault(ip, set())
            owned -= {rid_ for rid_ in owned
                      if conn.execute("SELECT 1 FROM rooms WHERE id = ? AND status = 'LOBBY'", (rid_,)).fetchone() is None}
            if len(owned) >= ctx.settings.max_lobbies_per_ip:
                raise ApiError(429, "too_many_open_rooms", "열어 둔 방이 너무 많습니다. 기존 방을 시작하거나 잠시 후 다시 시도하세요.", {"Retry-After": "300"})
        room_id = "r" + secrets.token_hex(12)
        for _ in range(50):
            code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LEN))
            if conn.execute("SELECT 1 FROM rooms WHERE code = ?", (code,)).fetchone() is None:
                break
        else:  # pragma: no cover
            raise ApiError(503, "code_exhausted", "방 코드를 만들 수 없습니다. 잠시 후 다시 시도하세요.")
        token, token_hash = tokens.derive_token(ctx.settings.server_secret, request_id, pid)
        conn.execute(
            "INSERT INTO rooms (id, code, scenario_id, scenario_hash, variant, host_player_id, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)", (room_id, code, scenario_id, rv.hash, players, pid, now, now))
        _insert_player(conn, ctx, room_id, pid, token_hash, nick, 1, now)
        _bump(conn, room_id, now)
        _event(conn, room_id, "room_created", {"scenarioId": scenario_id, "players": players}, now)
        _event(conn, room_id, "joined", {"playerId": pid, "seatNo": 1}, now)
        idempotency.record(conn, "new", request_id, fp, 201, now)
        if ip is not None:
            ctx.lobby_owners.setdefault(ip, set()).add(room_id)
        tx.notify(room_id)
        return JoinResult(code, room_id, pid, token, 1, False)


def join_room(conn, ctx: AppContext, code: str, *, request_id: str, fp: str, nickname: str) -> JoinResult:
    with write_tx(conn, ctx, code=normalize_code(code)) as tx:
        room = _room_by_code(conn, code)
        if room is None:
            raise _room_not_found()
        scope = f"room:{room['id']}"
        pid = _player_id_for(ctx, scope, request_id)
        if _idem_check(conn, scope, request_id, fp):
            row = conn.execute("SELECT seat_no FROM players WHERE id = ? AND room_id = ?", (pid, room["id"])).fetchone()
            if row is None:
                raise ApiError(409, "request_expired", "이미 처리된 요청이지만 결과를 다시 만들 수 없습니다.")
            token, _ = tokens.derive_token(ctx.settings.server_secret, request_id, pid)
            return JoinResult(room["code"], room["id"], pid, token, row["seat_no"], True)

        if room["status"] == "ABORTED":
            raise ApiError(409, "room_closed", "닫힌 방입니다.")
        if room["status"] != "LOBBY":
            raise ApiError(409, "room_started", "이미 게임이 시작된 방입니다.")
        nick = validate_nickname(nickname)
        seat = _free_seat(conn, room["id"], room["variant"])
        if seat is None:
            raise ApiError(409, "room_full", "정원이 가득 찼습니다.")
        if _nickname_taken(conn, room["id"], nick):
            raise ApiError(409, "nickname_taken", "이미 사용 중인 닉네임입니다.")
        now = ctx.clock.now_ms()
        token, token_hash = tokens.derive_token(ctx.settings.server_secret, request_id, pid)
        _insert_player(conn, ctx, room["id"], pid, token_hash, nick, seat, now)
        _bump(conn, room["id"], now)
        _event(conn, room["id"], "joined", {"playerId": pid, "seatNo": seat}, now)
        idempotency.record(conn, scope, request_id, fp, 201, now)
        tx.notify(room["id"])
        return JoinResult(room["code"], room["id"], pid, token, seat, False)


# ───────────────────────── 준비 / 시작 ─────────────────────────


def _lock_room(conn, room_id: str):
    return conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()


def set_ready(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str, ready: bool) -> ActionResult:
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _lock_room(conn, who.room_id)
        if room is None or conn.execute("SELECT 1 FROM players WHERE id = ?", (who.player_id,)).fetchone() is None:
            raise ApiError(401, "unauthorized", "인증이 필요합니다.", {"WWW-Authenticate": "Bearer"})
        if room["status"] != "LOBBY":
            raise ApiError(409, "not_in_lobby", "대기실에서만 준비 상태를 바꿀 수 있습니다.")
        now = ctx.clock.now_ms()
        conn.execute("UPDATE players SET ready = ? WHERE id = ?", (1 if ready else 0, who.player_id))
        _bump(conn, who.room_id, now)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        tx.notify(who.room_id)
        return ActionResult(False)


def _deal_roles(conn, cast, player_ids: list[str]) -> None:
    for player_id, character_id in assign_roles(cast, player_ids).items():
        conn.execute("UPDATE players SET character_id = ? WHERE id = ?", (character_id, player_id))


def start_game(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str) -> ActionResult:
    abort_room = False
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _lock_room(conn, who.room_id)
        if room is None:
            raise ApiError(401, "unauthorized", "인증이 필요합니다.", {"WWW-Authenticate": "Bearer"})
        if room["host_player_id"] != who.player_id:
            raise ApiError(403, "not_host", "방장만 시작할 수 있습니다.")
        if room["status"] != "LOBBY":
            raise ApiError(409, "not_in_lobby", "대기실에서만 시작할 수 있습니다.")
        now = ctx.clock.now_ms()
        pkg = get_package(ctx, room["scenario_id"])
        rv = pkg.variants.get(room["variant"]) if pkg else None
        if rv is None:
            # 서버 재시작 등으로 시나리오(해시)를 잃은 방은 이어갈 수 없다 → ABORTED
            conn.execute("UPDATE rooms SET status = 'ABORTED', ends_at = NULL, phase_seq = phase_seq + 1 WHERE id = ?", (who.room_id,))
            _bump(conn, who.room_id, now)
            _event(conn, who.room_id, "aborted", {"reason": "scenario_missing"}, now)
            tx.notify(who.room_id)
            abort_room = True
        elif rv.hash != room["scenario_hash"]:
            raise ApiError(409, "scenario_changed", "시나리오가 변경되어 시작할 수 없습니다. 새 방을 만들어 주세요.")
        else:
            prows = conn.execute("SELECT id, ready FROM players WHERE room_id = ? ORDER BY joined_at, seat_no", (who.room_id,)).fetchall()
            if len(prows) != room["variant"]:
                raise ApiError(409, "room_not_full", "정원이 모두 모여야 시작할 수 있습니다.")
            if not all(r["ready"] for r in prows):
                raise ApiError(409, "not_all_ready", "모든 참가자가 준비해야 시작할 수 있습니다.")
            if sum(1 for c in rv.characters if c.role.isCulprit) != 1 or len(set(rv.cast)) != len(rv.cast):
                raise ApiError(500, "scenario_invalid", "시나리오 구성이 올바르지 않습니다.")
            state = machine.RoomState(status=machine.Status.LOBBY, round_index=room["round_index"], phase_seq=room["phase_seq"])
            new = machine.start(state, rv, now, expected_seq=room["phase_seq"])
            cur = conn.execute(
                "UPDATE rooms SET status = ?, round_index = ?, sub = ?, ends_at = ?, phase_seq = ?, vote_round = ? "
                "WHERE id = ? AND phase_seq = ?",
                (new.status.value, new.round_index, new.sub.value, new.ends_at, new.phase_seq, new.vote_round,
                 who.room_id, room["phase_seq"]))
            if cur.rowcount != 1:
                raise ApiError(409, "not_in_lobby", "이미 처리된 요청입니다.")
            conn.execute("UPDATE rooms SET briefing_snapshot = ?, rules_snapshot = ? WHERE id = ?",
                         (pkg.scenario.publicSynopsis, json.dumps(list(pkg.scenario.rules), ensure_ascii=False), who.room_id))
            if not machine.has_untimed_opening(rv):
                _deal_roles(conn, rv.cast, [r["id"] for r in prows])
            _bump(conn, who.room_id, now)
            _event(conn, who.room_id, "started", {"players": len(prows)}, now)
            idempotency.record(conn, who.player_id, request_id, fp, 200, now)
            tx.notify(who.room_id)
    if abort_room:
        raise ApiError(409, "scenario_changed", "시나리오를 찾을 수 없어 방이 닫혔습니다.")
    return ActionResult(False)


# ───────────────────────── 퇴장 / 방장 이양 ─────────────────────────


def _next_host(conn, room_id: str, exclude: str, allowed: set[str] | None = None) -> str | None:
    for r in conn.execute("SELECT id FROM players WHERE room_id = ? AND id != ? ORDER BY joined_at, seat_no", (room_id, exclude)):
        if allowed is None or r["id"] in allowed:
            return r["id"]
    return None


def leave(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str) -> ActionResult:
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _lock_room(conn, who.room_id)
        if room is None or conn.execute("SELECT 1 FROM players WHERE id = ?", (who.player_id,)).fetchone() is None:
            raise ApiError(401, "unauthorized", "인증이 필요합니다.", {"WWW-Authenticate": "Bearer"})
        now = ctx.clock.now_ms()
        if room["status"] == "LOBBY":
            if room["host_player_id"] == who.player_id:
                nxt = _next_host(conn, who.room_id, who.player_id)
                conn.execute("UPDATE rooms SET host_player_id = ? WHERE id = ?", (nxt, who.room_id))
                if nxt is None:
                    conn.execute("UPDATE rooms SET status = 'ABORTED', ends_at = NULL, phase_seq = phase_seq + 1 WHERE id = ?", (who.room_id,))
                    _event(conn, who.room_id, "aborted", {"reason": "empty"}, now)
                else:
                    _event(conn, who.room_id, "host_transferred", {"to": nxt, "reason": "host_left"}, now)
                    tx.host_changed(who.room_id)
            _event(conn, who.room_id, "left", {"playerId": who.player_id}, now)
            conn.execute("DELETE FROM players WHERE id = ?", (who.player_id,))
            tx.revoke(who.player_id)
        else:
            _event(conn, who.room_id, "left", {"playerId": who.player_id, "seatKept": True}, now)
        _bump(conn, who.room_id, now)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        tx.notify(who.room_id)
        return ActionResult(False)


def transfer_host(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str, to_player_id: str) -> ActionResult:
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _lock_room(conn, who.room_id)
        if room is None:
            raise ApiError(401, "unauthorized", "인증이 필요합니다.", {"WWW-Authenticate": "Bearer"})
        if room["host_player_id"] != who.player_id:
            raise ApiError(403, "not_host", "방장만 방장을 넘길 수 있습니다.")
        if room["status"] not in HOST_TRANSFER_STATUSES:
            raise ApiError(409, "room_closed", "방장을 넘길 수 없는 상태입니다.")
        # 대상이 접속 중인지는 보지 않는다 (끊긴 좌석에도 넘길 수 있다. 자동 이양이 다시 접속자에게 돌려줄 수 있다).
        target = conn.execute("SELECT id FROM players WHERE id = ? AND room_id = ?", (to_player_id, who.room_id)).fetchone()
        if target is None or to_player_id == who.player_id:
            raise ApiError(400, "invalid_target", "방장을 넘길 수 없는 대상입니다.")
        now = ctx.clock.now_ms()
        conn.execute("UPDATE rooms SET host_player_id = ? WHERE id = ?", (to_player_id, who.room_id))
        _bump(conn, who.room_id, now)
        _event(conn, who.room_id, "host_transferred", {"to": to_player_id, "reason": "manual"}, now)
        tx.host_changed(who.room_id)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        tx.notify(who.room_id)
        return ActionResult(False)


def auto_transfer_host(conn, room_id: str, now_ms: int, *, ctx: AppContext | None = None,
                       connected: set[str] | None = None) -> str | None:
    """LOBBY/RUNNING/RESULT 에서 방장이 `HOST_GRACE_SEC` 이상 끊겨 있을 때 Realtime 이 호출한다.

    접속 중(`connected`, None 이면 전원)이며 가장 먼저 입장한 사람에게 이양하고 새 방장 id 를 돌려준다. 후보가 없으면 None.
    게임 진행은 방장과 무관하다(이양은 방장 권한만 옮긴다).
    """
    with write_tx(conn, ctx, room_id) as tx:
        room = _lock_room(conn, room_id)
        if room is None or room["status"] not in HOST_TRANSFER_STATUSES or room["host_player_id"] is None:
            return None
        nxt = _next_host(conn, room_id, room["host_player_id"], connected)
        if nxt is None:
            return None
        conn.execute("UPDATE rooms SET host_player_id = ? WHERE id = ?", (nxt, room_id))
        _bump(conn, room_id, now_ms)
        _event(conn, room_id, "host_transferred", {"to": nxt, "reason": "auto"}, now_ms)
        tx.notify(room_id)
        return nxt


# ───────────────────────── 복구 ─────────────────────────


def issue_recovery_code(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str) -> tuple[bool, str | None, int | None]:
    """(duplicate, 평문 코드(최초 1회), 만료 ms). 중복 요청은 코드를 다시 만들지 않는다."""
    with write_tx(conn, ctx, who.room_id):
        if _idem_check(conn, who.player_id, request_id, fp):
            return True, None, None
        now = ctx.clock.now_ms()
        code, expires = recovery.issue(conn, ctx.settings.server_secret, who.room_id, who.player_id, now)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        return False, code, expires


def redeem_recovery(conn, ctx: AppContext, room_code: str, seat_no: int, code: str) -> recovery.Redeemed | None:
    with write_tx(conn, ctx, code=normalize_code(room_code)) as tx:
        room = _room_by_code(conn, room_code)
        if room is None:
            return None
        now = ctx.clock.now_ms()
        res = recovery.redeem(conn, ctx.settings.server_secret, room["id"], seat_no, code, now)
        if res is None:
            return None
        if not res.replay:  # 120초 재전송은 같은 토큰을 다시 돌려줄 뿐: 이벤트·토큰 폐기·버전 증가 없음
            _event(conn, room["id"], "recovered", {"playerId": res.player_id}, now)
            tx.revoke(res.player_id)
        return res


# ───────────────────────── 서버 시작 시 복구 ─────────────────────────


def abort_orphan_rooms(conn, ctx: AppContext, *, fail_on_missing: bool = False) -> int:
    """카탈로그에서 시나리오(해시)를 찾을 수 없는 진행 중 방을 ABORTED 로 만든다 (Phase 1 정책)."""
    n = 0
    with write_tx(conn, ctx):
        now = ctx.clock.now_ms()
        for r in conn.execute("SELECT id, scenario_id, variant, scenario_hash, status FROM rooms "
                              "WHERE status IN ('LOBBY','RUNNING','RESULT')").fetchall():
            rv = get_variant(ctx, r["scenario_id"], r["variant"])
            if rv is None or (r["status"] != "LOBBY" and rv.hash != r["scenario_hash"]):
                if fail_on_missing:
                    raise RuntimeError("진행 중인 방의 시나리오 버전이 없어 기동을 중단합니다.")
                conn.execute("UPDATE rooms SET status='ABORTED', ends_at=NULL, phase_seq=phase_seq+1 WHERE id=?", (r["id"],))
                _bump(conn, r["id"], now)
                _event(conn, r["id"], "aborted", {"reason": "scenario_changed"}, now)
                n += 1
    return n
