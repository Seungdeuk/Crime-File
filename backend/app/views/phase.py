"""진행 보조 DTO 빌더 (Game 에이전트 소유). 투표 현황은 제출 인원 수와 본인 선택뿐이다."""
from ..context import AppContext
from ..engine import machine
from ..scenario.models import AdvanceMode, ResolvedVariant
from .game_dto import ReadyMemberDTO, RoundReadyDTO, VoteDTO


def _stage(room, rv: ResolvedVariant):
    if room["status"] != "RUNNING" or not 0 <= room["round_index"] < len(rv.rounds):
        return None
    from ..services.game import state_of
    s = state_of(room)
    return s, machine.stage_of(s, rv)


def build_round_ready(conn, ctx: AppContext, rv: ResolvedVariant, room, player_id: str, connected: set[str]) -> RoundReadyDTO | None:
    """진행 동의는 착석자 기준. 역할 숙지 중에는 본인 상태와 합계만 보인다."""
    cur = _stage(room, rv)
    if cur is None:
        return None
    s, st = cur
    if st.advance_mode != AdvanceMode.all_ready.value or st.kind in ("vote", "revote"):
        return None
    rows = conn.execute("SELECT id, character_id, round_ready_index FROM players WHERE room_id = ? AND kicked = 0 "
                        "ORDER BY seat_no", (room["id"],)).fetchall()
    me = next((r for r in rows if r["id"] == player_id), None)
    members = [] if st.kind == "role_read" else [
        ReadyMemberDTO(characterId=r["character_id"], ready=r["round_ready_index"] == s.round_index,
                              connected=r["id"] in connected) for r in rows if r["character_id"]]
    return RoundReadyDTO(you=bool(me and me["round_ready_index"] == s.round_index), total=len(rows),
                         requiredCount=len(rows),
                         count=sum(1 for r in rows if r["round_ready_index"] == s.round_index), members=members)


def build_vote(conn, ctx: AppContext, rv: ResolvedVariant, room, player_id: str) -> VoteDTO | None:
    """현재 단계가 vote 또는 revote 일 때만."""
    cur = _stage(room, rv)
    if cur is None:
        return None
    s, st = cur
    if st.kind not in ("vote", "revote"):
        return None
    me = conn.execute("SELECT character_id FROM players WHERE id = ? AND room_id = ?", (player_id, room["id"])).fetchone()
    mine = me["character_id"] if me else None
    candidates = [c for c in machine.revote_candidates_for(s, rv.cast) if c != mine]
    total = conn.execute("SELECT COUNT(*) FROM players WHERE room_id = ? AND kicked = 0", (room["id"],)).fetchone()[0]
    voted = conn.execute("SELECT COUNT(*) FROM votes WHERE room_id = ? AND vote_round = ?", (room["id"], s.vote_round)).fetchone()[0]
    mine_row = conn.execute("SELECT target_character_id FROM votes WHERE room_id = ? AND vote_round = ? AND voter_id = ?",
                            (room["id"], s.vote_round, player_id)).fetchone()
    return VoteDTO(voteRound=s.vote_round or 1, candidates=candidates, youVoted=mine_row is not None,
                   youTarget=mine_row["target_character_id"] if mine_row else None, votedCount=voted, total=total)
