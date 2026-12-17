import random

import pytest

from app.engine.assign import assign_roles
from app.engine.vote import InvalidVote, resolve, validate_vote

C = ["a", "b", "c", "d"]


def test_assign_is_permutation():
    players = ["p1", "p2", "p3", "p4"]
    m = assign_roles(C, players, random.Random(1))
    assert set(m) == set(players) and sorted(m.values()) == sorted(C)


def test_assign_varies():
    seen = {tuple(assign_roles(C, ["p1", "p2", "p3", "p4"], random.Random(i)).values()) for i in range(30)}
    assert len(seen) > 1


@pytest.mark.parametrize("cast,players", [(C, ["p1", "p2", "p3"]), (C, ["p1", "p1", "p2", "p3"])])
def test_assign_rejects_bad_input(cast, players):
    with pytest.raises(ValueError):
        assign_roles(cast, players)


def test_no_self_vote_and_unknown_target():
    with pytest.raises(InvalidVote):
        validate_vote("a", "a", C)
    with pytest.raises(InvalidVote):
        validate_vote("a", "zzz", C)
    validate_vote("a", None, C)


def test_unique_top_culprit_accused_suspects_win():
    o = resolve({"a": "d", "b": "d", "c": "d", "d": "a"}, C, "d", 1)
    assert o.kind == "decided" and o.accused == "d" and o.winner == "suspects"


def test_unique_top_wrong_person_culprit_wins():
    o = resolve({"a": "b", "c": "b", "d": "b", "b": "a"}, C, "d", 1)
    assert o.winner == "culprit" and o.accused == "b"


def test_abstain_not_counted():
    o = resolve({"a": "d", "b": None, "c": None}, C, "d", 1)
    assert o.counts["d"] == 1 and o.winner == "suspects"


def test_tie_stage1_revote_among_tied():
    o = resolve({"a": "b", "b": "a", "c": "a", "d": "b"}, C, "d", 1)
    assert o.kind == "tie" and o.top == ("a", "b") and o.winner is None


def test_tie_stage2_culprit_wins():
    o = resolve({"c": "a", "d": "b"}, ["a", "b"], "d", 2)
    assert o.kind == "culprit_wins_tie" and o.winner == "culprit"


def test_zero_votes_full_tie():
    o = resolve({}, C, "d", 1)
    assert o.kind == "tie" and set(o.top) == set(C)
