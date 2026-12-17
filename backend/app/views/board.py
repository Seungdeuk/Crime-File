"""개인 수사 기록 DTO 빌더. 본인 것만 읽는다 (키는 인증된 player_id)."""
from ..context import AppContext
from ..services.refs import evidence_ref, viewable_evidence_ids
from ..services.scenarios import get_pinned_variant
from .game_dto import BoardDTO, EvidenceMemoDTO


def build_board(conn, ctx: AppContext, room_id: str, player_id: str) -> BoardDTO:
    row = conn.execute("SELECT note, note_rev, suspect_character_id FROM player_board WHERE player_id = ? AND room_id = ?",
                       (player_id, room_id)).fetchone()
    note, rev, suspect = (row["note"], row["note_rev"], row["suspect_character_id"]) if row else ("", 0, None)
    starred: list[str] = []
    memos: list[EvidenceMemoDTO] = []
    room = conn.execute("SELECT scenario_id, variant, scenario_hash FROM rooms WHERE id = ?", (room_id,)).fetchone()
    rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"]) if room else None
    if rv is not None:
        ok = viewable_evidence_ids(conn, room_id, player_id)
        ids = [r[0] for r in conn.execute(
            "SELECT evidence_id FROM evidence_stars WHERE player_id = ? AND room_id = ? ORDER BY created_at, evidence_id",
            (player_id, room_id))]
        known = {e.id for e in rv.evidence}
        starred = [evidence_ref(ctx, room_id, i) for i in ids if i in ok and i in known]
        memos = [EvidenceMemoDTO(ref=evidence_ref(ctx, room_id, r[0]), text=r[1]) for r in conn.execute(
            "SELECT evidence_id, text FROM evidence_memos WHERE player_id = ? AND room_id = ? ORDER BY updated_at, evidence_id",
            (player_id, room_id)) if r[0] in ok and r[0] in known]
    return BoardDTO(note=note, noteRev=rev, suspectId=suspect, starred=starred, memos=memos)
