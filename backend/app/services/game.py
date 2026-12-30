"""게임 진행 서비스 (Phase 3 계약 §2).

- `ensure_current` : 시각이 지났거나 조건이 충족된 방을 **한 단계만** 전이시킨다. 해당 없으면 쓰기 트랜잭션을 열지 않는다.
- `tick_all` / `recover_rooms` : 티커와 서버 시작 복구.
- `round_ready` / `pause` / `resume` / `cast_vote` : 참가자 행동. 모두 `BEGIN IMMEDIATE` 한 트랜잭션,
  검증 → 변경 → `rooms.version` +1 → 이벤트(ID 만) → 멱등 기록 → 커밋 후 notify.
- 득표·투표 대상·정답은 어떤 로그·이벤트·오류 메시지에도 남기지 않는다.
"""
import json
import logging
import sqlite3
from contextlib import closing

from ..auth import AuthedPlayer
from ..context import AppContext
from ..engine import machine, vote as vote_engine
from ..engine.machine import RoomState, Status, Sub
from ..engine.rules import mandatory_due
from ..scenario.models import AdvanceMode, ResolvedVariant
from ..security import idempotency
from .errors import ApiError
from .refs import display_order_key
from .rooms import ActionResult, _bump, _deal_roles, _event, _idem_check, _lock_room, write_tx
from .scenarios import get_pinned_variant, get_variant

log = logging.getLogger("crimefile")

HASH_PREFIX = "h2:"  # 시나리오 해시 형식 (계약 §6, DESIGN §21). 접두사가 없으면 구 형식.
_VOTE_KINDS = ("vote", "revote")


# ───────────────────────── 행 <-> 엔진 상태 ─────────────────────────


def state_of(room) -> RoomState:
    return RoomState(
        status=Status(room["status"]), round_index=room["round_index"], sub=Sub(room["sub"]), ends_at=room["ends_at"],
        paused_remaining_ms=room["paused_remaining_ms"], phase_seq=room["phase_seq"], vote_round=room["vote_round"],
        revote_candidates=tuple(json.loads(room["revote_candidates"] or "[]")), reveal_step=room["reveal_step"],
        winner=room["winner"], accused=room["accused"])


def _save(conn, room_id: str, old_seq: int, new: RoomState, *, paused_at: int | None = None, pause_count_inc: int = 0) -> None:
    cur = conn.execute(
        "UPDATE rooms SET status=?, round_index=?, sub=?, ends_at=?, paused_remaining_ms=?, paused_at=?, phase_seq=?, "
        "vote_round=?, revote_candidates=?, reveal_step=?, winner=?, accused=?, pause_count = pause_count + ? "
        "WHERE id = ? AND phase_seq = ?",
        (new.status.value, new.round_index, new.sub.value, new.ends_at, new.paused_remaining_ms, paused_at, new.phase_seq,
         new.vote_round, json.dumps(list(new.revote_candidates)), new.reveal_step, new.winner, new.accused,
         pause_count_inc, room_id, old_seq))
    if cur.rowcount != 1:
        raise machine.StaleTransition("이미 처리된 요청입니다.")


def _auth_check(conn, who: AuthedPlayer):
    room = _lock_room(conn, who.room_id)
    if room is None or conn.execute("SELECT 1 FROM players WHERE id = ?", (who.player_id,)).fetchone() is None:
        raise ApiError(401, "unauthorized", "인증이 필요합니다.", {"WWW-Authenticate": "Bearer"})
    return room


# ───────────────────────── 조회 헬퍼 ─────────────────────────


def seated_count(conn, room_id: str) -> int:
    return conn.execute("SELECT COUNT(*) FROM players WHERE room_id = ? AND kicked = 0", (room_id,)).fetchone()[0]


def voted_count(conn, room_id: str, vote_round: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM votes WHERE room_id = ? AND vote_round = ?", (room_id, vote_round)).fetchone()[0]


def ready_ids(conn, room_id: str, round_index: int) -> set[str]:
    return {r[0] for r in conn.execute(
        "SELECT id FROM players WHERE room_id = ? AND kicked = 0 AND round_ready_index = ?", (room_id, round_index))}


def seated_ids(conn, room_id: str) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM players WHERE room_id = ? AND kicked = 0", (room_id,))}


# ───────────────────────── 전이 판단 ─────────────────────────


def _decide(conn, ctx: AppContext, room, rv: ResolvedVariant, now: int) -> str | None:
    """지금 해야 할 전이: 'resume' | 'advance' | 'close_vote' | 'reveal' | None. 읽기만 한다."""
    s = state_of(room)
    if s.status == Status.RESULT:
        return "reveal" if machine.reveal_due(s, now) else None
    if s.status != Status.RUNNING:
        return None
    if s.paused:
        paused_at = room["paused_at"]
        if paused_at is not None and now - paused_at >= ctx.settings.pause_max_sec * 1000:
            return "resume"
        return None
    if not 0 <= s.round_index < len(rv.rounds):
        return None
    st = machine.stage_of(s, rv)
    is_vote = st.kind in _VOTE_KINDS
    ready: set[str] = set()
    seated: set[str] = set()
    all_voted = False
    if is_vote:
        total = seated_count(conn, room["id"])
        all_voted = total > 0 and voted_count(conn, room["id"], s.vote_round) >= total
    elif st.advance_mode == AdvanceMode.all_ready.value and not machine.is_due(s, now):
        seated = seated_ids(conn, room["id"])
        ready = ready_ids(conn, room["id"], s.round_index)
    reason = machine.advance_reason(s, rv, now, ready=ready, seated=seated, all_voted=all_voted)
    if reason is None:
        return None
    return "close_vote" if is_vote else "advance"


def _reveal_mandatory(conn, ctx: AppContext, rv: ResolvedVariant, room_id: str, leaving_index: int, now: int) -> None:
    """라운드를 떠날 때 필수 증거를 같은 트랜잭션에서 공용 증거함에 넣는다 (shared_by NULL)."""
    shared = [r[0] for r in conn.execute("SELECT evidence_id FROM shared_evidence WHERE room_id = ?", (room_id,))]
    due = mandatory_due(rv, leaving_index, shared)
    if not due:
        return
    due = sorted(due, key=lambda eid: display_order_key(ctx, room_id, eid))  # 시나리오 파일 순서가 드러나지 않게
    round_id = rv.rounds[leaving_index].id
    for eid in due:
        conn.execute("INSERT INTO shared_evidence (room_id, evidence_id, shared_by_player_id, round_id, created_at) "
                     "VALUES (?, ?, NULL, ?, ?) ON CONFLICT DO NOTHING", (room_id, eid, round_id, now))
    _event(conn, room_id, "evidence_auto_shared", {"count": len(due)}, now)


def _collect_outcome(conn, rv: ResolvedVariant, room, s: RoomState) -> vote_engine.VoteOutcome:
    rows = conn.execute(
        "SELECT p.character_id AS voter, v.target_character_id AS target FROM votes v JOIN players p ON p.id = v.voter_id "
        "WHERE v.room_id = ? AND v.vote_round = ?", (room["id"], s.vote_round)).fetchall()
    cast = rv.cast
    candidates = machine.revote_candidates_for(s, cast)
    votes = {r["voter"]: r["target"] for r in rows if r["voter"] in cast}
    return vote_engine.resolve(votes, candidates, rv.solution.culpritId, s.vote_round)


def _perform(conn, ctx: AppContext, room, rv: ResolvedVariant, action: str, now: int) -> None:
    s = state_of(room)
    rid = room["id"]
    if action == "resume":
        new = machine.resume(s, now, expected_seq=s.phase_seq)
        _save(conn, rid, s.phase_seq, new)
        _event(conn, rid, "resumed", {"auto": True}, now)
    elif action == "advance":
        st = machine.stage_of(s, rv)
        new = machine.advance(s, rv, now, expected_seq=s.phase_seq)
        if s.round_index == 0 and machine.has_untimed_opening(rv):
            # 이전 버전에서 이미 배정한 방은 복구 후에도 기존 배정을 유지한다.
            players = conn.execute("SELECT id, character_id FROM players WHERE room_id = ?", (rid,)).fetchall()
            if all(p["character_id"] is None for p in players):
                _deal_roles(conn, rv.cast, [p["id"] for p in players])
        if st.kind != "revote_discussion":
            _reveal_mandatory(conn, ctx, rv, rid, s.round_index, now)
        _save(conn, rid, s.phase_seq, new)
        _event(conn, rid, "advanced", {"roundIndex": new.round_index, "stage": new.sub.value}, now)
    elif action == "close_vote":
        outcome = _collect_outcome(conn, rv, room, s)
        new = machine.close_vote(s, rv, outcome, now, expected_seq=s.phase_seq)
        _reveal_mandatory(conn, ctx, rv, rid, s.round_index, now)
        _save(conn, rid, s.phase_seq, new)
        _event(conn, rid, "vote_closed", {"voteRound": s.vote_round, "revote": new.status == Status.RUNNING}, now)
    elif action == "reveal":
        new = machine.advance_reveal(s, rv, now, expected_seq=s.phase_seq)
        _save(conn, rid, s.phase_seq, new)
        _event(conn, rid, "finished" if new.status == Status.FINISHED else "reveal_step", {"step": new.reveal_step}, now)
    else:  # pragma: no cover
        raise ValueError(action)
    _bump(conn, rid, now)


def ensure_current(conn: sqlite3.Connection, ctx: AppContext, room_id: str) -> bool:
    """전이할 때가 된 방을 **한 단계** 전이시키고 notify. 해당 없으면 읽기만 한다. 전이했으면 True."""
    if conn.in_transaction:  # 호출자의 트랜잭션 안에서는 쓰기를 시작하지 않는다
        return False
    room = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if room is None or room["status"] not in ("RUNNING", "RESULT"):
        return False
    rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"])
    if rv is None:
        return False
    if _decide(conn, ctx, room, rv, ctx.clock.now_ms()) is None:
        return False
    done = False
    with write_tx(conn, ctx, room_id) as tx:
        room = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if room is None:
            return False
        now = ctx.clock.now_ms()
        action = _decide(conn, ctx, room, rv, now)
        if action is not None:  # 다른 요청이 먼저 처리했으면 None
            _perform(conn, ctx, room, rv, action, now)
            tx.notify(room_id)
            done = True
    return done


def tick_all(ctx: AppContext) -> int:
    """활성 방(RUNNING/RESULT) 전부에 ensure_current. 처리한 전이 수."""
    n = 0
    with closing(ctx.connect()) as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM rooms WHERE status IN ('RUNNING','RESULT')")]
        for rid in ids:
            try:
                n += 1 if ensure_current(conn, ctx, rid) else 0
            except Exception as e:  # noqa: BLE001 - 한 방의 오류가 다른 방을 멈추면 안 된다
                log.error("tick failed room=%s err=%s", rid, type(e).__name__)
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
    return n


def recover_rooms(ctx: AppContext) -> dict[str, int]:
    """서버 시작 복구 (계약 §2.2). 결과는 건수만 돌려준다."""
    stats = {"aborted": 0, "repinned": 0, "extended": 0}
    with closing(ctx.connect()) as conn:
        with write_tx(conn, ctx) as tx:
            now = ctx.clock.now_ms()
            grace_end = now + ctx.settings.restart_grace_sec * 1000
            rows = conn.execute("SELECT * FROM rooms WHERE status IN ('LOBBY','RUNNING','RESULT')").fetchall()
            for room in rows:
                rid = room["id"]
                rv = get_variant(ctx, room["scenario_id"], room["variant"])
                legacy = not str(room["scenario_hash"]).startswith(HASH_PREFIX)
                if room["status"] == "LOBBY":
                    if rv is None:
                        _abort(conn, room, now, "scenario_missing")
                        stats["aborted"] += 1
                    elif legacy and room["scenario_hash"] != rv.hash:
                        conn.execute("UPDATE rooms SET scenario_hash = ? WHERE id = ?", (rv.hash, rid))
                        _bump(conn, rid, now)
                        _event(conn, rid, "repinned", {}, now)
                        stats["repinned"] += 1
                    else:
                        continue
                    tx.notify(rid)
                    continue
                if rv is None or rv.hash != room["scenario_hash"] or legacy:
                    _abort(conn, room, now, "scenario_changed")
                    stats["aborted"] += 1
                    tx.notify(rid)
                    continue
                if room["paused_remaining_ms"] is not None:
                    # 일시정지 중 서버가 멈췄다 돌아온 경우 (DESIGN §25): 일시정지 상한(pause_max_sec)을 '지금'부터 다시 센다.
                    # 중단 시간은 플레이어 탓이 아니고, 그대로 두면 첫 tick 에 자동 재개되어 아무도 돌아오기 전에 타이머가 흐른다.
                    # 재개 시 남은 시간도 최소 restart_grace_sec 로 늘린다 (일시정지 중이 아닌 방과 같은 보호).
                    grace_ms = ctx.settings.restart_grace_sec * 1000
                    conn.execute("UPDATE rooms SET paused_at = ?, paused_remaining_ms = CASE WHEN paused_remaining_ms < ? THEN ? ELSE paused_remaining_ms END WHERE id = ?",
                                 (now, grace_ms, grace_ms, rid))
                    _bump(conn, rid, now)
                    _event(conn, rid, "restart_pause_extended", {}, now)
                    stats["extended"] += 1
                    tx.notify(rid)
                elif room["ends_at"] is not None and room["ends_at"] < grace_end:
                    conn.execute("UPDATE rooms SET ends_at = ? WHERE id = ?", (grace_end, rid))
                    _bump(conn, rid, now)
                    _event(conn, rid, "restart_grace", {}, now)
                    stats["extended"] += 1
                    tx.notify(rid)
    return stats


def _abort(conn, room, now: int, reason: str) -> None:
    s = state_of(room) if room["status"] != "LOBBY" else RoomState(status=Status.LOBBY, phase_seq=room["phase_seq"])
    conn.execute("UPDATE rooms SET status='ABORTED', ends_at=NULL, paused_remaining_ms=NULL, paused_at=NULL, phase_seq=? WHERE id=?",
                 (machine.abort(s).phase_seq, room["id"]))
    _bump(conn, room["id"], now)
    _event(conn, room["id"], "aborted", {"reason": reason}, now)


# ───────────────────────── 참가자 행동 ─────────────────────────


def _paused_error() -> ApiError:
    return ApiError(409, "paused", "일시정지 중에는 할 수 없습니다.")


def round_ready(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str, agree: bool = True,
                round_index: int | None = None) -> ActionResult:
    """다음 단계 진행 동의(agree=True) / 동의 취소(False). `round_index` 가 오면 현재 라운드와 같을 때만 받는다(지연 요청 차단)."""
    ensure_current(conn, ctx, who.room_id)
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _auth_check(conn, who)
        if room["status"] != "RUNNING":
            raise ApiError(409, "not_ready_stage", "지금은 완료를 누를 수 없는 단계입니다.")
        if room["paused_remaining_ms"] is not None:
            raise _paused_error()
        rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"])
        if rv is None:
            raise ApiError(409, "scenario_changed", "시나리오를 불러올 수 없습니다.")
        st = machine.stage_of(state_of(room), rv)
        if st.advance_mode != AdvanceMode.all_ready.value or st.kind in _VOTE_KINDS:
            raise ApiError(409, "not_ready_stage", "지금은 완료를 누를 수 없는 단계입니다.")
        if round_index is not None and round_index != room["round_index"]:
            raise ApiError(409, "stale_round", "이미 다음 단계로 넘어갔습니다.")
        now = ctx.clock.now_ms()
        cur = conn.execute("SELECT round_ready_index FROM players WHERE id = ?", (who.player_id,)).fetchone()[0]
        agreed = cur == room["round_index"]
        dup = agreed == agree
        if not dup:
            conn.execute("UPDATE players SET round_ready_index = ? WHERE id = ?", (room["round_index"] if agree else -1, who.player_id))
            _bump(conn, who.room_id, now)
            _event(conn, who.room_id, "round_ready" if agree else "round_unready",
                   {"playerId": who.player_id, "roundIndex": room["round_index"]}, now)
            tx.notify(who.room_id)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
    ensure_current(conn, ctx, who.room_id)
    return ActionResult(dup)


def pause(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str) -> ActionResult:
    ensure_current(conn, ctx, who.room_id)
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _auth_check(conn, who)
        if room["host_player_id"] != who.player_id:
            raise ApiError(403, "not_host", "방장만 일시정지할 수 있습니다.")
        if room["status"] != "RUNNING":
            raise ApiError(409, "not_running", "진행 중인 게임에서만 일시정지할 수 있습니다.")
        if room["paused_remaining_ms"] is not None:
            raise _paused_error()
        if room["ends_at"] is None:
            raise ApiError(409, "no_timer", "시간 제한이 없는 단계입니다.")
        if room["pause_count"] >= ctx.settings.max_pauses:
            raise ApiError(409, "pause_limit", "일시정지 가능 횟수를 모두 사용했습니다.")
        now = ctx.clock.now_ms()
        s = state_of(room)
        new = machine.pause(s, now, expected_seq=s.phase_seq)
        _save(conn, who.room_id, s.phase_seq, new, paused_at=now, pause_count_inc=1)
        _bump(conn, who.room_id, now)
        _event(conn, who.room_id, "paused", {"by": who.player_id}, now)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        tx.notify(who.room_id)
    return ActionResult(False)


def resume(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str) -> ActionResult:
    ensure_current(conn, ctx, who.room_id)
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _auth_check(conn, who)
        if room["host_player_id"] != who.player_id:
            raise ApiError(403, "not_host", "방장만 재개할 수 있습니다.")
        if room["status"] != "RUNNING" or room["paused_remaining_ms"] is None:
            raise ApiError(409, "not_paused", "일시정지 상태가 아닙니다.")
        now = ctx.clock.now_ms()
        s = state_of(room)
        new = machine.resume(s, now, expected_seq=s.phase_seq)
        _save(conn, who.room_id, s.phase_seq, new)
        _bump(conn, who.room_id, now)
        _event(conn, who.room_id, "resumed", {"by": who.player_id}, now)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        tx.notify(who.room_id)
    return ActionResult(False)


def cast_vote(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str, target: str | None) -> ActionResult:
    ensure_current(conn, ctx, who.room_id)
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _auth_check(conn, who)
        if room["status"] != "RUNNING":
            raise ApiError(409, "not_vote_stage", "투표 단계가 아닙니다.")
        if room["paused_remaining_ms"] is not None:
            raise _paused_error()
        rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"])
        if rv is None:
            raise ApiError(409, "scenario_changed", "시나리오를 불러올 수 없습니다.")
        s = state_of(room)
        if machine.stage_of(s, rv).kind not in _VOTE_KINDS:
            raise ApiError(409, "not_vote_stage", "투표 단계가 아닙니다.")
        voter = conn.execute("SELECT character_id FROM players WHERE id = ?", (who.player_id,)).fetchone()[0]
        if voter is None:
            raise ApiError(409, "not_vote_stage", "투표 단계가 아닙니다.")
        try:
            vote_engine.validate_vote(voter, target, machine.revote_candidates_for(s, rv.cast))
        except vote_engine.InvalidVote:
            raise ApiError(400, "invalid_target", "선택할 수 없는 대상입니다.") from None
        now = ctx.clock.now_ms()
        vround = s.vote_round if s.vote_round in (1, 2) else 1  # 비정상 DB 행 방어
        prev = conn.execute("SELECT target_character_id FROM votes WHERE room_id = ? AND vote_round = ? AND voter_id = ?",
                            (who.room_id, vround, who.player_id)).fetchone()
        if prev is not None:
            if prev[0] != target:
                raise ApiError(409, "already_voted", "이미 투표했습니다. 투표는 바꿀 수 없습니다.")
            idempotency.record(conn, who.player_id, request_id, fp, 200, now)
            return ActionResult(True)
        conn.execute("INSERT INTO votes (room_id, vote_round, voter_id, target_character_id, created_at) VALUES (?,?,?,?,?)",
                     (who.room_id, vround, who.player_id, target, now))
        _bump(conn, who.room_id, now)
        _event(conn, who.room_id, "voted", {"playerId": who.player_id, "voteRound": vround}, now)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        tx.notify(who.room_id)
    ensure_current(conn, ctx, who.room_id)
    return ActionResult(False)
