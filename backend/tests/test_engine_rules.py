from app.engine.rules import charges_in_round, evidence_available, locations_in_round, mandatory_due, visible_private_updates


def idx(rv, rid):
    return next(i for i, r in enumerate(rv.rounds) if r.id == rid)


def test_mandatory_due_at_deadline(rv5):
    assert mandatory_due(rv5, idx(rv5, "r-inv1"), []) == []
    assert mandatory_due(rv5, idx(rv5, "r-talk1"), []) == ["ev-glass-log"]


def test_mandatory_not_duplicated_when_shared(rv5):
    assert mandatory_due(rv5, idx(rv5, "r-talk1"), ["ev-glass-log"]) == []


def test_mandatory_catches_up_after_missed_transition(rv5):
    assert mandatory_due(rv5, idx(rv5, "r-talk2"), []) == ["ev-glass-log"]


def test_private_update_hidden_before_round(rv5):
    role = rv5.character("winner").role
    assert visible_private_updates(role, rv5, idx(rv5, "r-inv1")) == []
    assert [u.id for u in visible_private_updates(role, rv5, idx(rv5, "r-talk1"))] == ["winner-doubt"]
    # 재접속(이후 라운드)해도 계속 보인다
    assert [u.id for u in visible_private_updates(role, rv5, idx(rv5, "r-vote"))] == ["winner-doubt"]


def test_evidence_availability_by_round_and_location(rv5):
    inv1 = {e.id for e in evidence_available(rv5, "r-inv1")}
    assert "ev-glass-log" in inv1 and "ev-scoresheet" not in inv1
    inv2_lane = {e.id for e in evidence_available(rv5, "r-inv2", "lane")}
    assert inv2_lane == {"ev-scoresheet", "ev-host-script"}
    assert evidence_available(rv5, "r-talk1") == []


def test_round_helpers(rv4, rv5):
    assert charges_in_round(rv4, "r-inv1") == 3 and charges_in_round(rv5, "r-inv1") == 2
    assert locations_in_round(rv5, "r-inv1") == ["counter", "storage"]
    assert charges_in_round(rv5, "r-talk1") == 0
