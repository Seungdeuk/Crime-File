"""퍼즐 진행 규칙 (순수 함수). 지금 라운드에서 볼 수 있는지·낼 수 있는지."""
from ..scenario.models import Puzzle, ResolvedVariant


def at_hotspot(rv: ResolvedVariant, location_id: str, hotspot_id: str) -> Puzzle | None:
    return next((z for z in rv.puzzles if z.locationId == location_id and z.hotspotId == hotspot_id), None)


def reward_ids(rv: ResolvedVariant) -> set[str]:
    return {e for z in rv.puzzles for e in z.rewards}


def access(z: Puzzle, round_id: str, round_type: str, sub: str) -> tuple[bool, bool]:
    """(viewable, can_solve). 발견한 사람 기준."""
    if round_type == "investigation" and sub == "main":
        return True, round_id in (z.solveRounds or z.discoverRounds)
    if round_type == "discussion" or sub == "revote_discussion":
        return z.discussionAccess != "none", z.discussionAccess == "solve" and sub == "main"
    return False, False
