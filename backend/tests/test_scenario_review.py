"""합성 자료와 모형으로 스포일러 없는 검수 지표를 검사한다."""
import json
from pathlib import Path
from types import SimpleNamespace as Obj

from app.scenario.review import budget, cut_count, review


def sample(mode="hotspot"):
    inv = Obj(mode=mode, charges=1, objectsPerLocation=2)
    rounds = [Obj(id=x, investigation=inv) for x in ("first", "second")]
    items = [Obj(id=str(i), locationId="one", hotspotId=str(i), availableRounds=["first"]) for i in range(3)]
    return Obj(rounds=rounds, evidence=items, puzzles=[])


def test_hotspot_budget():
    rv = sample()
    keys = {"0", "1", "2"}
    assert budget(rv, keys, 1) is False
    assert budget(rv, keys, 2) is True
    rv.evidence[-1].availableRounds.append("second")
    assert budget(rv, keys, 1) is True
    rv.evidence[0].hotspotId = "1"
    assert budget(rv, keys, 1) is True
    assert budget(rv, keys, 1, limit=1) is None


def test_other_modes():
    assert budget(sample("location"), {"0", "1"}, 1)
    assert not budget(sample("evidence"), {"0", "1"}, 1)
    assert budget(sample("evidence"), {"0", "1"}, 2)


def test_branch_order_and_puzzle_timing():
    rv = sample()
    rv.evidence[0].availableRounds.append("second")
    rv.evidence[0].locationId = "two"
    assert budget(rv, {"0", "1", "2"}, 1)
    rv.puzzles = [Obj(rewards=["0"], discoverRounds=["first", "second"], solveRounds=["first"], discussionAccess="none")]
    assert not budget(rv, {"0", "1", "2"}, 1)
    rv.rounds.append(Obj(id="discussion", type="discussion", investigation=None))
    rv.puzzles[0].discussionAccess = "solve"
    assert budget(rv, {"0", "1", "2"}, 1)


def test_cut_count():
    assert cut_count({"a": {"b"}, "b": {"a", "c"}, "c": {"b"}, "d": set()}) == 1
    assert cut_count({"a": {"b", "c"}, "b": {"a", "c"}, "c": {"b", "a"}}) == 0


def test_redacted_report(tmp_path):
    fixture = Path(__file__).parent / "fixtures/scenarios/syn-location"
    report = review(fixture)
    assert report["구조 오류"] == 0 and report["의미 검수 대기"]
    assert {r["인원"] for r in report["조사 분석"]} == {4, 5, 6}
    for case in (report, review(tmp_path)):
        txt = json.dumps(case)
        assert "SENTINEL" not in txt and "syn-location" not in txt and str(tmp_path) not in txt
    assert review(tmp_path)["구조 오류"] and not review(tmp_path)["조사 분석"]
