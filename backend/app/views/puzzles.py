"""퍼즐 DTO 빌더. `build_puzzles` 는 본인이 발견한 것만, `build_puzzle_record` 는 FINISHED 전용(views.result)."""
from ..context import AppContext
from ..engine import puzzles as rules
from ..scenario.models import Puzzle, ResolvedVariant
from ..services.refs import evidence_ref, puzzle_ref
from .assets import make_image
from .evidence import player_names
from .game_dto import PuzzleDTO, PuzzleInputDTO, PuzzleRecordDTO, PuzzleRewardDTO


def _place(rv: ResolvedVariant, z: Puzzle) -> tuple[str, str]:
    loc = next(x for x in rv.locations if x.id == z.locationId)
    return loc.name, next(h.label for h in loc.hotspots if h.id == z.hotspotId)


def build_puzzles(conn, ctx: AppContext, rv: ResolvedVariant, room, player_id: str) -> list[PuzzleDTO] | None:
    idx = room["round_index"]
    if not rv.puzzles or room["status"] != "RUNNING" or not 0 <= idx < len(rv.rounds):
        return None
    rnd = rv.rounds[idx]
    if rnd.type.value not in ("investigation", "discussion") and room["sub"] != "revote_discussion":
        return None
    room_id, code = room["id"], room["code"]
    by_id = {z.id: z for z in rv.puzzles}
    out = []
    for row in conn.execute("SELECT puzzle_id, solved_at, hints_used FROM puzzle_progress WHERE room_id = ? AND player_id = ? "
                            "ORDER BY discovered_at, rowid", (room_id, player_id)):
        z = by_id.get(row["puzzle_id"])
        if z is None:
            continue
        solved = row["solved_at"] is not None
        viewable, can_solve = rules.access(z, rnd.id, rnd.type.value, room["sub"])
        ref = puzzle_ref(ctx, room_id, z.id)
        location_name, object_name = _place(rv, z)
        used = min(row["hints_used"], len(z.hints))
        item = PuzzleDTO(ref=ref, title=z.title, locationName=location_name, objectName=object_name, solved=solved,
                         canSolve=can_solve and not solved and room["paused_remaining_ms"] is None, viewable=viewable,
                         hintsLeft=len(z.hints) - used,
                         rewardRefs=[evidence_ref(ctx, room_id, e) for e in z.rewards] if solved else [])
        if viewable:
            item.prompt = list(z.prompt)
            item.image = make_image(code, rv, z.image, "puzzle", ref)
            item.input = PuzzleInputDTO(type=z.input.type, length=z.input.length)
            item.hints = list(z.hints[:used])
        if item.canSolve:
            item.retryAfterSec = ctx.puzzle_limiter.retry_after(f"{player_id}|{z.id}") or None
        out.append(item)
    return out or None


def build_puzzle_record(conn, ctx: AppContext, rv: ResolvedVariant, room) -> list[PuzzleRecordDTO] | None:
    if not rv.puzzles:
        return None
    room_id, code = room["id"], room["code"]
    names = player_names(conn, rv, room_id)
    titles = {e.id: e.title for e in rv.evidence}
    rows = conn.execute("SELECT player_id, puzzle_id, solved_at FROM puzzle_progress WHERE room_id = ?", (room_id,)).fetchall()
    out = []
    for z in rv.puzzles:
        found = {r["player_id"] for r in rows if r["puzzle_id"] == z.id}
        solved = {r["player_id"] for r in rows if r["puzzle_id"] == z.id and r["solved_at"] is not None}
        location_name, object_name = _place(rv, z)
        out.append(PuzzleRecordDTO(
            title=z.title, locationName=location_name, objectName=object_name, prompt=list(z.prompt),
            image=make_image(code, rv, z.image, "puzzle", puzzle_ref(ctx, room_id, z.id)),
            answers=list(z.answers), explanation=list(z.explanation),
            discoveredBy=[n for pid, n in names if pid in found], solvedBy=[n for pid, n in names if pid in solved],
            rewards=[PuzzleRewardDTO(ref=evidence_ref(ctx, room_id, e), title=titles[e]) for e in z.rewards]))
    return out
