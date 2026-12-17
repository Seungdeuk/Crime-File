"""수락 1·(4·5·6인) 합성 location 시나리오의 전체 게임: 방 생성 -> 입장 -> 준비 -> 시작 -> 모든 라운드 유형 -> 투표 -> 결과 -> FINISHED."""
import pytest

from . import flows
from .harness import G


@pytest.mark.parametrize("size", [4, 5, 6])
@pytest.mark.parametrize("outcome", flows.OUTCOMES)
def test_complete_syn_game(syn_env, size, outcome):
    g = G.create(syn_env, "syn-location", size, start=False)
    flows.pregame_checks(g)
    g.start()
    assert g.row()["status"] == "RUNNING"
    flows.play_syn(g, outcome)
    assert g.row()["status"] == "FINISHED"
    syn_env.integrity()
    # FINISHED 이후의 행동은 모두 막힌다
    p = g.players[0]
    assert g.vote(p, None).status_code == 409
    assert g.inv(p, location="atrium").status_code == 409
    assert g.ready(p).status_code == 409
    assert g.post(p, "pause").status_code == 409
    # 이벤트 로그는 순번이 끊기지 않는다
    seqs = [r["seq"] for r in g.q("SELECT seq FROM events WHERE room_id = ? ORDER BY seq", g.room_id)]
    assert seqs == list(range(1, len(seqs) + 1))
    # 투표 행: 투표 1회차 n 행(+ 재투표 시 2회차 n 행), 중복 없음
    rows = g.q("SELECT voter_id, vote_round FROM votes WHERE room_id = ?", g.room_id)
    assert len(rows) == len({(r["voter_id"], r["vote_round"]) for r in rows})
