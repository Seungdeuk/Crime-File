"""퍼즐 정답 제출·힌트. 검증과 변경은 `BEGIN IMMEDIATE` 한 트랜잭션. 입력한 답은 저장하지도 로그에 남기지도 않는다."""
from dataclasses import dataclass

from ..auth import AuthedPlayer
from ..context import AppContext
from ..engine import puzzles as rules
from ..scenario import answers
from ..security import idempotency
from .errors import ApiError
from .investigation import _grant, _load, _not_found, _progress, _rv
from .refs import resolve_puzzle
from .rooms import _bump, _event, _idem_check, write_tx


@dataclass
class AnswerResult:
    duplicate: bool
    correct: bool


def _open(conn, ctx: AppContext, who: AuthedPlayer, ref: str, round_index: int):
    """(room, rv, rnd, puzzle, progress). 발견하지 않은 퍼즐은 없는 것과 같다."""
    room = _load(conn, who, ctx)
    if round_index != room["round_index"]:
        raise ApiError(409, "stale_round", "이미 다음 단계로 넘어갔습니다.")
    if room["status"] != "RUNNING":
        raise ApiError(409, "puzzle_closed", "지금은 풀 수 없습니다.")
    rv = _rv(ctx, room)
    puzzle = resolve_puzzle(ctx, who.room_id, rv, ref)
    progress = _progress(conn, who.player_id, puzzle.id) if puzzle else None
    if progress is None:
        raise _not_found()
    return room, rv, rv.rounds[room["round_index"]], puzzle, progress


def _require_open(room, rnd, puzzle) -> None:
    if not rules.access(puzzle, rnd.id, rnd.type.value, room["sub"])[1]:
        raise ApiError(409, "puzzle_closed", "지금은 풀 수 없습니다.")


def answer(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str, ref: str, round_index: int, text: str) -> AnswerResult:
    ctx.ensure_current(conn, who.room_id)
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            # `_load` 를 쓰지 않는다: 처리된 요청의 재전송은 일시정지 중에도 같은 결과를 돌려준다
            room = conn.execute("SELECT * FROM rooms WHERE id = ?", (who.room_id,)).fetchone()
            puzzle = resolve_puzzle(ctx, who.room_id, _rv(ctx, room), ref)
            progress = _progress(conn, who.player_id, puzzle.id) if puzzle else None
            return AnswerResult(True, bool(progress and progress["solved_at"] is not None))
        room, rv, rnd, puzzle, progress = _open(conn, ctx, who, ref, round_index)
        now = ctx.clock.now_ms()
        correct = progress["solved_at"] is not None
        if not correct:
            _require_open(room, rnd, puzzle)
            wait = ctx.puzzle_limiter.acquire(f"{who.player_id}|{puzzle.id}")
            if wait:
                raise ApiError(429, "rate_limited", "잠시 뒤에 다시 입력할 수 있습니다.", {"Retry-After": str(wait)})
            correct = answers.matches(puzzle, text)
            if correct:
                conn.execute("UPDATE puzzle_progress SET solved_at = ? WHERE player_id = ? AND puzzle_id = ?",
                             (now, who.player_id, puzzle.id))
                _grant(conn, ctx, who.room_id, who.player_id, rnd.id, [e for e in rv.evidence if e.id in puzzle.rewards], now)
                _event(conn, who.room_id, "puzzle_solved", {"playerId": who.player_id, "roundId": rnd.id}, now)
                _bump(conn, who.room_id, now)
                tx.notify(who.room_id)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        return AnswerResult(False, correct)


def hint(conn, ctx: AppContext, who: AuthedPlayer, *, request_id: str, fp: str, ref: str, round_index: int) -> bool:
    """다음 힌트 1개를 연다. 반환값 = 중복 요청."""
    ctx.ensure_current(conn, who.room_id)
    with write_tx(conn, ctx, who.room_id) as tx:
        if _idem_check(conn, who.player_id, request_id, fp):
            return True
        room, rv, rnd, puzzle, progress = _open(conn, ctx, who, ref, round_index)
        _require_open(room, rnd, puzzle)
        if progress["solved_at"] is not None:
            raise ApiError(409, "puzzle_closed", "이미 푼 퍼즐입니다.")
        if progress["hints_used"] >= len(puzzle.hints):
            raise ApiError(409, "no_hints", "남은 힌트가 없습니다.")
        now = ctx.clock.now_ms()
        conn.execute("UPDATE puzzle_progress SET hints_used = hints_used + 1 WHERE player_id = ? AND puzzle_id = ?",
                     (who.player_id, puzzle.id))
        _bump(conn, who.room_id, now)
        tx.notify(who.room_id)
        idempotency.record(conn, who.player_id, request_id, fp, 200, now)
        return False
