"""수락 2 — EP.00(evidence 모드, 봉인 카드·횟수·무료 재열람) 4·5·6인 전체 게임 회귀."""
import pytest

from . import flows
from .harness import G


@pytest.mark.parametrize("size", [4, 5, 6])
@pytest.mark.parametrize("outcome", ["caught", "escapes", "tie_tie"])
def test_complete_ep00_game(ep_env, size, outcome):
    g = G.create(ep_env, "ep00-lost-trophy", size, start=False)
    flows.pregame_checks(g)
    g.start()
    flows.play_ep(g, outcome)
    assert g.row()["status"] == "FINISHED"
    ep_env.integrity()
    assert g.count("shared_evidence") >= 1
