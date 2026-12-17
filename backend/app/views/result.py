"""결과 DTO 빌더 (Game 에이전트 소유). RESULT 는 reveal_step 까지만, FINISHED 만 진상 전체."""
from ..context import AppContext
from ..engine import machine
from ..scenario.models import ResolvedVariant
from .assets import asset_url
from .puzzles import build_puzzle_record
from .reveal import build_character_secrets, build_evidence_record
from .game_dto import (BallotDTO, EndingDTO, ImageDTO, KeyEvidenceDTO, ResultDTO, TimelineEntryDTO, TruthDTO,
                       VoteCountDTO)


def _image(rv: ResolvedVariant, code: str, path: str | None, kind: str, key: str | None = None) -> ImageDTO | None:
    if not path:
        return None
    return ImageDTO(url=asset_url(code, kind, key), alt=rv.imageAlt.get(path))


def build_truth(conn, ctx: AppContext, rv: ResolvedVariant, room) -> TruthDTO:
    """FINISHED 에서만 호출한다."""
    code = room["code"]
    sol = rv.solution
    titles = {e.id: e.title for e in rv.evidence}
    endings = [EndingDTO(characterId=c, text=sol.endings[c],
                         image=_image(rv, code, sol.endingImages.get(c), "ending", c)) for c in rv.cast if c in sol.endings]
    return TruthDTO(
        motive=sol.motive, story=list(sol.truth),
        timeline=[TimelineEntryDTO(time=t.time, text=t.text) for t in sol.timeline],
        keyEvidence=[KeyEvidenceDTO(title=titles[k.evidenceId], explanation=k.explanation)
                     for k in sol.keyEvidence if k.evidenceId in titles],
        endings=endings, truthImage=_image(rv, code, sol.truthImage, "truth"),
        characterSecrets=build_character_secrets(rv), evidenceRecord=build_evidence_record(conn, ctx, rv, room),
        puzzles=build_puzzle_record(conn, ctx, rv, room))


def build_result(conn, ctx: AppContext, rv: ResolvedVariant, room, player_id: str) -> ResultDTO | None:
    """status 가 RESULT/FINISHED 일 때만. reveal_step 을 넘는 정보는 절대 포함하지 않는다."""
    status = room["status"]
    if status not in ("RESULT", "FINISHED"):
        return None
    final = status == "FINISHED"
    step = machine.REVEAL_LAST_STEP if final else room["reveal_step"]
    out = ResultDTO(step=step, final=final)
    if step >= 1:
        vr = room["vote_round"] or 1
        s = machine.RoomState(vote_round=vr, revote_candidates=tuple(_json_list(room["revote_candidates"])))
        candidates = machine.revote_candidates_for(s, rv.cast)
        rows = conn.execute(
            "SELECT p.character_id AS voter, v.target_character_id AS target FROM votes v JOIN players p ON p.id = v.voter_id "
            "WHERE v.room_id = ? AND v.vote_round = ?", (room["id"], vr)).fetchall()
        cast_votes = {r["voter"]: r["target"] for r in rows}
        out.counts = [VoteCountDTO(characterId=c, count=sum(1 for t in cast_votes.values() if t == c)) for c in candidates]
        if rv.options.revealVoters:
            seated = [r[0] for r in conn.execute("SELECT character_id FROM players WHERE room_id = ? AND kicked = 0", (room["id"],))]
            out.ballots = [BallotDTO(voterId=c, targetId=cast_votes.get(c)) for c in rv.cast if c in seated]
    if step >= 2:
        out.accusedId = room["accused"]
    if step >= 3:
        out.culpritId = rv.solution.culpritId
    if step >= 4:
        out.winner = room["winner"]
    if final:
        out.truth = build_truth(conn, ctx, rv, room)
    return out


def _json_list(raw) -> list[str]:
    import json
    return list(json.loads(raw or "[]"))

