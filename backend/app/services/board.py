"""개인 수사 기록 서비스: 메모·별표·임시 지목.

- 본인(인증된 player_id) 것만 다룬다. 클라이언트가 보낸 플레이어 ID 는 받지 않는다.
- `rooms.version` 을 올리지 않고 notify 하지 않는다. 조사·증거·공용 증거함·투표·진행 테이블은 읽기만 한다.
- 메모 본문·길이는 로그·이벤트에 남기지 않는다.
"""
import sqlite3
import threading
from contextlib import contextmanager

from ..context import AppContext
from ..db.connection import begin_write
from ..views.board import build_board
from ..views.game_dto import BoardDTO
from .errors import ApiError
from .limits import SlidingLimiter
from .refs import resolve_evidence, viewable_evidence_ids
from .scenarios import get_pinned_variant

NOTE_MAX = 4000
MEMO_MAX = 500
WRITES_PER_MIN = 60

_limiter_lock = threading.Lock()


class NoteConflict(Exception):
    def __init__(self, board: BoardDTO) -> None:
        super().__init__("note_conflict")
        self.board = board


def _rate_check(ctx: AppContext, player_id: str) -> None:
    """쓰기 요청 1건을 센다 (거부된 요청도 센다). 한도를 넘으면 429."""
    with _limiter_lock:
        lim = getattr(ctx, "_board_limiter", None)
        if lim is None:
            lim = SlidingLimiter(ctx.clock.now_ms, WRITES_PER_MIN, 60_000)
            ctx._board_limiter = lim  # type: ignore[attr-defined]
        wait = lim.retry_after(player_id)
        if wait:
            raise ApiError(429, "rate_limited", "요청이 너무 많습니다. 잠시 후 다시 시도하세요.", {"Retry-After": str(wait)})
        lim.record(player_id)


def _status(conn: sqlite3.Connection, ctx: AppContext, room_id: str) -> str:
    ctx.ensure_current(conn, room_id)
    row = conn.execute("SELECT status FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", "찾을 수 없습니다.")
    if row["status"] in ("LOBBY", "ABORTED"):
        raise ApiError(409, "not_started", "게임이 시작된 뒤에 사용할 수 있습니다.")
    return row["status"]


def _writable_status(conn: sqlite3.Connection, ctx: AppContext, room_id: str) -> None:
    if _status(conn, ctx, room_id) == "FINISHED":
        raise ApiError(409, "game_finished", "게임이 끝나 더 이상 기록할 수 없습니다.")


@contextmanager
def _tx(conn: sqlite3.Connection, ctx: AppContext, room_id: str):
    with ctx.writer():
        begin_write(conn, room_id)
        try:
            yield
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")


def _valid_note(text: str, limit: int = NOTE_MAX) -> bool:
    if len(text) > limit:
        return False
    for ch in text:
        o = ord(ch)
        if o == 0 or (o < 32 and ch not in "\n\t") or o == 127 or 0x80 <= o <= 0x9F or 0xD800 <= o <= 0xDFFF:
            return False
    return True


def _pinned(conn, ctx, room_id):
    room = conn.execute("SELECT scenario_id, variant, scenario_hash FROM rooms WHERE id = ?", (room_id,)).fetchone()
    rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"]) if room else None
    if rv is None:
        raise ApiError(409, "scenario_changed", "시나리오를 불러올 수 없습니다.")
    return rv


def get_board(conn: sqlite3.Connection, ctx: AppContext, who) -> BoardDTO:
    _status(conn, ctx, who.room_id)
    return build_board(conn, ctx, who.room_id, who.player_id)


def save_note(conn: sqlite3.Connection, ctx: AppContext, who, text: str, base_rev: int) -> BoardDTO:
    _rate_check(ctx, who.player_id)
    if not _valid_note(text):
        raise ApiError(400, "invalid_note", "메모에 사용할 수 없는 문자가 있거나 너무 깁니다.")
    _writable_status(conn, ctx, who.room_id)
    with _tx(conn, ctx, who.room_id):
        row = conn.execute("SELECT note, note_rev FROM player_board WHERE player_id = ?", (who.player_id,)).fetchone()
        cur_text, cur_rev = (row["note"], row["note_rev"]) if row else ("", 0)
        if row is not None and text == cur_text:
            return build_board(conn, ctx, who.room_id, who.player_id)  # 같은 내용 재전송: 멱등
        if row is None and text == "" and base_rev == 0:
            return build_board(conn, ctx, who.room_id, who.player_id)
        if base_rev != cur_rev:
            raise NoteConflict(build_board(conn, ctx, who.room_id, who.player_id))
        now = ctx.clock.now_ms()
        conn.execute(
            "INSERT INTO player_board (player_id, room_id, note, note_rev, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(player_id) DO UPDATE SET note = excluded.note, note_rev = excluded.note_rev, updated_at = excluded.updated_at",
            (who.player_id, who.room_id, text, cur_rev + 1, now))
        return build_board(conn, ctx, who.room_id, who.player_id)


def set_star(conn: sqlite3.Connection, ctx: AppContext, who, ref: str, starred: bool) -> BoardDTO:
    _rate_check(ctx, who.player_id)
    _writable_status(conn, ctx, who.room_id)
    rv = _pinned(conn, ctx, who.room_id)
    with _tx(conn, ctx, who.room_id):
        ev = resolve_evidence(ctx, who.room_id, rv, ref)
        if ev is None or ev.id not in viewable_evidence_ids(conn, who.room_id, who.player_id):
            raise ApiError(404, "not_found", "찾을 수 없습니다.")
        if starred:
            conn.execute("INSERT INTO evidence_stars (player_id, room_id, evidence_id, created_at) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                         (who.player_id, who.room_id, ev.id, ctx.clock.now_ms()))
        else:
            conn.execute("DELETE FROM evidence_stars WHERE player_id = ? AND evidence_id = ?", (who.player_id, ev.id))
        return build_board(conn, ctx, who.room_id, who.player_id)


def set_memo(conn: sqlite3.Connection, ctx: AppContext, who, ref: str, text: str) -> BoardDTO:
    _rate_check(ctx, who.player_id)
    if not _valid_note(text, MEMO_MAX):
        raise ApiError(400, "invalid_note", "메모에 사용할 수 없는 문자가 있거나 너무 깁니다.")
    _writable_status(conn, ctx, who.room_id)
    rv = _pinned(conn, ctx, who.room_id)
    with _tx(conn, ctx, who.room_id):
        ev = resolve_evidence(ctx, who.room_id, rv, ref)
        if ev is None or ev.id not in viewable_evidence_ids(conn, who.room_id, who.player_id):
            raise ApiError(404, "not_found", "찾을 수 없습니다.")
        if text:
            conn.execute(
                "INSERT INTO evidence_memos (player_id, room_id, evidence_id, text, updated_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(player_id, evidence_id) DO UPDATE SET text = excluded.text, updated_at = excluded.updated_at",
                (who.player_id, who.room_id, ev.id, text, ctx.clock.now_ms()))
        else:
            conn.execute("DELETE FROM evidence_memos WHERE player_id = ? AND evidence_id = ?", (who.player_id, ev.id))
        return build_board(conn, ctx, who.room_id, who.player_id)


def set_suspect(conn: sqlite3.Connection, ctx: AppContext, who, suspect_id: str | None) -> BoardDTO:
    _rate_check(ctx, who.player_id)
    _writable_status(conn, ctx, who.room_id)
    rv = _pinned(conn, ctx, who.room_id)
    with _tx(conn, ctx, who.room_id):
        me = conn.execute("SELECT character_id FROM players WHERE id = ?", (who.player_id,)).fetchone()
        if suspect_id is not None and (suspect_id not in rv.cast or not me or not me["character_id"] or suspect_id == me["character_id"]):
            raise ApiError(400, "invalid_target", "지목할 수 없는 대상입니다.")
        conn.execute(
            "INSERT INTO player_board (player_id, room_id, suspect_character_id, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(player_id) DO UPDATE SET suspect_character_id = excluded.suspect_character_id, updated_at = excluded.updated_at",
            (who.player_id, who.room_id, suspect_id, ctx.clock.now_ms()))
        return build_board(conn, ctx, who.room_id, who.player_id)
