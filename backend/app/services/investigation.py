"""조사·증거 공유 서비스 (계약 §3.2, §3.3).

- 모든 검증과 변경은 `BEGIN IMMEDIATE` 한 트랜잭션 안에서 한다 (같은 플레이어의 동시 요청도 직렬화되어 횟수를 넘지 않는다).
- 먼저 `ctx.ensure_current` 로 시각이 지난 라운드 전이를 반영한 뒤 검증한다. 실패한 요청은 아무것도 바꾸지 않는다(횟수 차감 없음).
- 이벤트에는 플레이어·장소·라운드 ID 만 남긴다 (증거 ID·ref 없음). 알림은 커밋 후.
- 증거는 삭제·수정되지 않고, 공유는 회수되지 않는다.
"""
from ..auth import AuthedPlayer
from ..context import AppContext
from ..engine import puzzles, rules
from ..security import idempotency
from .errors import ApiError
from .refs import display_order_key, resolve_evidence, resolve_hotspot
from .rooms import ActionResult, _bump, _event, _idem_check, write_tx
from .scenarios import get_pinned_variant

_MAX_ID = 64


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "찾을 수 없습니다.")


def _invalid() -> ApiError:
    return ApiError(400, "invalid_request", "요청 형식이 올바르지 않습니다.")


def _unauthorized() -> ApiError:
    return ApiError(401, "unauthorized", "인증이 필요합니다.", {"WWW-Authenticate": "Bearer"})


def _load(conn, who: AuthedPlayer, ctx: AppContext):
    """(room, rv). 인증된 플레이어의 방과 고정된 Variant."""
    room = conn.execute("SELECT * FROM rooms WHERE id = ?", (who.room_id,)).fetchone()
    if room is None or conn.execute("SELECT 1 FROM players WHERE id = ? AND room_id = ?", (who.player_id, who.room_id)).fetchone() is None:
        raise _unauthorized()
    if room["status"] == "RUNNING" and room["paused_remaining_ms"] is not None:
        raise ApiError(409, "paused", "일시정지 중입니다.")
    return room


def _rv(ctx: AppContext, room):
    rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"])
    if rv is None:
        raise ApiError(409, "scenario_changed", "시나리오를 불러올 수 없습니다.")
    return rv


def _grant(conn, ctx: AppContext, room_id: str, pid: str, round_id: str, evidence, now: int) -> None:
    # 한 번에 여러 증거를 얻으면 시나리오 파일 순서(중요도 암시 가능)가 아니라 방별 고정 섞기 순서로 얻는다
    for e in sorted(evidence, key=lambda e: display_order_key(ctx, room_id, e.id)):
        conn.execute("INSERT INTO investigations (room_id, player_id, evidence_id, location_id, round_id, created_at) "
                     "VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING", (room_id, pid, e.id, e.locationId, round_id, now))


def _progress(conn, player_id: str, puzzle_id: str):
    return conn.execute("SELECT discovered_at, solved_at, hints_used FROM puzzle_progress WHERE player_id = ? AND puzzle_id = ?",
                        (player_id, puzzle_id)).fetchone()


def _check_hotspot(conn, ctx: AppContext, rv, rnd, room_id: str, pid: str, ref: str, now: int) -> bool:
    """오브젝트 1개 조사. 이번 라운드에 들어간 장소의 오브젝트만 가능하고, 같은 라운드의 재확인은 무료다."""
    found = resolve_hotspot(ctx, room_id, rv, ref)
    inv = rnd.investigation
    if found is None or found[0].id not in inv.locations:
        raise _not_found()
    loc, spot = found
    if not conn.execute("SELECT 1 FROM location_visits WHERE player_id = ? AND round_id = ? AND location_id = ?",
                        (pid, rnd.id, loc.id)).fetchone():
        raise _not_found()
    if conn.execute("SELECT 1 FROM hotspot_checks WHERE player_id = ? AND round_id = ? AND location_id = ? AND hotspot_id = ?",
                    (pid, rnd.id, loc.id, spot.id)).fetchone():
        return False
    puzzle = puzzles.at_hotspot(rv, loc.id, spot.id)
    if puzzle and _progress(conn, pid, puzzle.id):  # 발견한 퍼즐은 다시 열어도 횟수를 쓰지 않는다
        return False
    used = conn.execute("SELECT COUNT(*) FROM hotspot_checks WHERE player_id = ? AND round_id = ? AND location_id = ?",
                        (pid, rnd.id, loc.id)).fetchone()[0]
    if used >= inv.objectsPerLocation:
        raise ApiError(409, "no_object_charges", "이 장소에서 조사할 수 있는 수를 모두 썼습니다.")
    conn.execute("INSERT INTO hotspot_checks (room_id, player_id, round_id, location_id, hotspot_id, created_at) VALUES (?,?,?,?,?,?)",
                 (room_id, pid, rnd.id, loc.id, spot.id, now))
    if puzzle and rnd.id in puzzle.discoverRounds:
        conn.execute("INSERT INTO puzzle_progress (room_id, player_id, puzzle_id, discovered_at) VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
                     (room_id, pid, puzzle.id, now))
    locked = puzzles.reward_ids(rv)  # 퍼즐 보상은 조사만으로 나오지 않는다
    _grant(conn, ctx, room_id, pid, rnd.id,
           [e for e in rules.evidence_available(rv, rnd.id, loc.id) if e.hotspotId == spot.id and e.id not in locked], now)
    _event(conn, room_id, "investigated", {"playerId": pid, "roundId": rnd.id, "locationId": loc.id}, now)
    return True


def investigate(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str,
                location_id: str | None, evidence_ref: str | None, round_index: int,
                hotspot_ref: str | None = None) -> ActionResult:
    targets = [t for t in (location_id, evidence_ref, hotspot_ref) if t is not None]
    if len(targets) != 1:
        raise _invalid()
    target = targets[0]
    if not isinstance(target, str) or not target or len(target) > _MAX_ID:
        raise _invalid()
    ctx.ensure_current(conn, who.room_id)  # 시각이 지난 전이를 먼저 반영 (라운드가 바뀌었으면 아래에서 409)
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _load(conn, who, ctx)
        if round_index != room["round_index"]:  # 단계 검사보다 먼저: 지난 라운드의 요청은 항상 stale_round
            raise ApiError(409, "stale_round", "이미 다음 단계로 넘어갔습니다.")
        if room["status"] != "RUNNING" or room["sub"] != "main":
            raise ApiError(409, "not_investigation_stage", "지금은 조사할 수 없습니다.")
        rv = _rv(ctx, room)
        idx = room["round_index"]
        rnd = rv.rounds[idx] if 0 <= idx < len(rv.rounds) else None
        if rnd is None or rnd.type.value != "investigation" or rnd.investigation is None:
            raise ApiError(409, "not_investigation_stage", "지금은 조사할 수 없습니다.")
        inv = rnd.investigation
        mode = inv.mode.value
        allowed = {"location": (location_id,), "evidence": (evidence_ref,), "hotspot": (location_id, hotspot_ref)}[mode]
        if all(t is None for t in allowed):
            raise _invalid()
        now = ctx.clock.now_ms()
        room_id, pid = who.room_id, who.player_id
        changed = False
        if mode == "hotspot" and hotspot_ref is not None:
            changed = _check_hotspot(conn, ctx, rv, rnd, room_id, pid, hotspot_ref, now)
        elif location_id is not None:  # location 모드의 장소 선택, hotspot 모드의 장소 입장
            if location_id not in inv.locations:
                raise _not_found()
            already = conn.execute("SELECT 1 FROM location_visits WHERE player_id = ? AND round_id = ? AND location_id = ?",
                                   (pid, rnd.id, location_id)).fetchone()
            if not already:
                used = conn.execute("SELECT COUNT(*) FROM location_visits WHERE player_id = ? AND round_id = ?",
                                    (pid, rnd.id)).fetchone()[0]
                if used >= inv.charges:
                    raise ApiError(409, "no_charges", "이번 라운드의 조사 횟수를 모두 썼습니다.")
                conn.execute("INSERT INTO location_visits (room_id, player_id, round_id, location_id, created_at) VALUES (?,?,?,?,?)",
                             (room_id, pid, rnd.id, location_id, now))
                if mode == "location":  # hotspot 모드는 입장만으로 아무것도 주지 않는다
                    _grant(conn, ctx, room_id, pid, rnd.id, rules.evidence_available(rv, rnd.id, location_id), now)
                changed = True
                _event(conn, room_id, "investigated", {"playerId": pid, "roundId": rnd.id, "locationId": location_id}, now)
        else:
            e = resolve_evidence(ctx, room_id, rv, evidence_ref)
            if e is None or e.id not in {x.id for x in rules.evidence_available(rv, rnd.id)}:
                raise _not_found()
            if not conn.execute("SELECT 1 FROM investigations WHERE player_id = ? AND evidence_id = ?", (pid, e.id)).fetchone():
                used = conn.execute("SELECT COUNT(*) FROM investigations WHERE player_id = ? AND round_id = ?",
                                    (pid, rnd.id)).fetchone()[0]
                if used >= inv.charges:
                    raise ApiError(409, "no_charges", "이번 라운드의 조사 횟수를 모두 썼습니다.")
                conn.execute("INSERT INTO investigations (room_id, player_id, evidence_id, location_id, round_id, created_at) "
                             "VALUES (?,?,?,?,?,?)", (room_id, pid, e.id, e.locationId, rnd.id, now))
                changed = True
                _event(conn, room_id, "investigated", {"playerId": pid, "roundId": rnd.id}, now)
        if changed:
            # 실제 조사 기회를 쓴 경우에만 같은 트랜잭션에서 본인의 스킵 동의를 철회한다.
            if conn.execute("UPDATE players SET round_ready_index = -1 WHERE id = ? AND round_ready_index = ?",
                            (pid, idx)).rowcount:
                _event(conn, room_id, "round_unready", {"playerId": pid, "roundIndex": idx}, now)
            _bump(conn, room_id, now)
            tx.notify(room_id)
        idempotency.record(conn, pid, request_id, fp, 200, now)
        return ActionResult(False)


def share_evidence(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str, evidence_ref: str) -> ActionResult:
    if not isinstance(evidence_ref, str) or not evidence_ref or len(evidence_ref) > _MAX_ID:
        raise _invalid()
    ctx.ensure_current(conn, who.room_id)
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return ActionResult(True)
        room = _load(conn, who, ctx)
        if room["status"] != "RUNNING":
            raise ApiError(409, "not_share_stage", "지금은 증거를 공개할 수 없습니다.")
        rv = _rv(ctx, room)
        idx = room["round_index"]
        rnd = rv.rounds[idx] if 0 <= idx < len(rv.rounds) else None
        sub, rtype = room["sub"], (rnd.type.value if rnd else None)
        if rnd is None or not ((sub == "main" and rtype in ("investigation", "discussion")) or sub == "revote_discussion"):
            raise ApiError(409, "not_share_stage", "지금은 증거를 공개할 수 없습니다.")
        e = resolve_evidence(ctx, who.room_id, rv, evidence_ref)
        pid = who.player_id
        if e is None or not conn.execute("SELECT 1 FROM investigations WHERE player_id = ? AND evidence_id = ?", (pid, e.id)).fetchone():
            raise _not_found()
        now = ctx.clock.now_ms()
        if not conn.execute("SELECT 1 FROM shared_evidence WHERE room_id = ? AND evidence_id = ?", (who.room_id, e.id)).fetchone():
            conn.execute("INSERT INTO shared_evidence (room_id, evidence_id, shared_by_player_id, round_id, created_at) VALUES (?,?,?,?,?)",
                         (who.room_id, e.id, pid, rnd.id, now))
            _bump(conn, who.room_id, now)
            _event(conn, who.room_id, "evidence_shared", {"playerId": pid, "roundId": rnd.id}, now)
            tx.notify(who.room_id)
        idempotency.record(conn, pid, request_id, fp, 200, now)
        return ActionResult(False)
