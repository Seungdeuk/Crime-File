"""Races / time-based abuse on the new routes, and the confirmed findings of the Phase 3 security review (xfail strict)."""
import concurrent.futures as cf
import json
import shutil

import pytest

from .syn_env import SYN_DIR, SynEnv, rid, scan_rec


@pytest.fixture
def mk(tmp_path):
    made = []

    def _mk(size=5, *, to=None, start=True, **kw):
        e = SynEnv(tmp_path, size, name=f"rc{len(made)}", **kw)
        made.append(e)
        e.create()
        if start:
            e.start()
            if to:
                e.goto(to)
        return e
    yield _mk
    for e in made:
        e.close()


def _par(fn, n=12, workers=12):
    with cf.ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, range(n)))


def test_parallel_investigations_never_exceed_the_charges(mk):
    e = mk(5, to="r-inv1")
    p = e.players[1]
    ri = e.snap().round_index
    locs = ["atrium", "lab", "garden", "vault"]
    codes = _par(lambda i: e.client.post(e.url("investigate"), json={"requestId": rid(), "roundIndex": ri, "locationId": locs[i % 4]},
                                         headers=p.h).status_code, n=16)
    assert set(codes) <= {200, 409}
    assert codes.count(200) >= 2
    assert len(e.snap().round_visits[p.id]) == 2, e.snap().round_visits[p.id]
    # other players are not affected
    assert e.investigate(e.players[2], "garden").status_code == 200
    assert all(x.status < 500 for x in e.log)


def test_same_request_id_in_parallel_executes_once_without_5xx(mk):
    e = mk(5, to="r-inv1")
    p = e.players[1]
    ri = e.snap().round_index
    rq = rid()
    res = _par(lambda i: e.client.post(e.url("investigate"), json={"requestId": rq, "roundIndex": ri, "locationId": "lab"}, headers=p.h), n=12)
    assert all(r.status_code == 200 for r in res), [r.status_code for r in res]
    assert [r.json()["duplicate"] for r in res].count(False) == 1
    assert len(e.snap().round_visits[p.id]) == 1
    # same for a vote / share
    e.goto("r-vote")
    rq2 = rid()
    others = [c for c in e.m.cast if c != p.cid]
    res = _par(lambda i: e.client.post(e.url("vote"), json={"requestId": rq2, "target": others[0]}, headers=p.h), n=12)
    assert all(r.status_code == 200 for r in res)
    assert [r.json()["duplicate"] for r in res].count(False) == 1
    c = e.db()
    assert c.execute("SELECT COUNT(*) FROM votes WHERE voter_id = ?", (p.id,)).fetchone()[0] == 1
    c.close()


def test_vote_after_time_is_up_is_refused_and_unsubmitted_votes_are_abstentions(mk):
    e = mk(5, to="r-vote")
    cul = e.culprit_player
    first = e.players[1]
    assert e.post(first, "vote", {"target": cul.cid if first is not cul else e.players[2].cid}).status_code == 200
    e.clock.advance(11_000)                       # r-vote lasts 10 s: time is up before anyone else voted
    late = e.players[2]
    r = e.post(late, "vote", {"target": cul.cid if late is not cul else e.players[3].cid})
    assert r.status_code == 409 and r.json()["error"]["code"] in ("not_vote_stage",)
    c = e.db()
    n = c.execute("SELECT COUNT(*) FROM votes WHERE voter_id = ?", (late.id,)).fetchone()[0]
    c.close()
    assert n == 0
    st = e.get(late, "state").json()
    assert st["room"]["status"] in ("RESULT", "RUNNING")
    probs = []
    for x in e.log:
        probs += scan_rec(e, x)
    assert not probs, probs[:3]


def test_stale_page_cannot_act_in_the_next_round(mk):
    """A request prepared in r-inv1 but delivered after the round changed is refused (state is re-evaluated server side)."""
    e = mk(5, to="r-inv1")
    p = e.players[1]
    e.clock.advance(25_000)                        # r-inv1 lasts 20 s
    old = e.snap().round_index
    r = e.post(p, "investigate", {"locationId": "atrium", "roundIndex": old})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_round"
    # even with the new round number the server refuses: discussion is not an investigation stage
    new = e.snap().round_index
    assert new == old + 1
    r = e.post(p, "investigate", {"locationId": "atrium", "roundIndex": new})
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_investigation_stage"
    assert e.snap().round_visits.get(p.id, set()) == set()


def test_private_update_id_is_visible_only_to_its_owner_after_its_round(mk):
    """Phase 4: raw author-chosen private-update ids ('pu-hidden-twist') appear in NO response for anyone; the owner gets a
    per-room opaque ref (role card id + image URL key) after the round, others never see that update at all."""
    e = mk(5, to="r-inv1")
    alpha = e.by_cid("alpha")
    ref = e.pu_ref("pu-hidden-twist")
    for p in e.players:
        assert "pu-hidden-twist" not in e.get(p, "me/role").text and ref not in e.get(p, "me/role").text
    e.goto("r-talk1")
    for p in e.players:
        txt = e.get(p, "me/role").text + e.get(p, "state").text
        assert "pu-hidden-twist" not in txt
        assert (ref in txt) == (p is alpha)


# ───────────────────────────── findings ─────────────────────────────

def test_regression_state_never_500_on_vote_round_zero(mk):
    """Was a finding (VoteDTO.voteRound Literal[1,2] vs rooms.vote_round 0 -> ValidationError -> 500 on /state).
    Fixed by the Lead in views/phase.build_vote (`s.vote_round or 1`); a 500 from /state must never happen."""
    e = mk(5, to="r-vote")
    c = e.db()
    c.execute("UPDATE rooms SET vote_round = 0 WHERE code = ?", (e.code,))
    c.commit()
    c.close()
    for p in e.players:
        r = e.get(p, "state")
        assert r.status_code == 200, r.status_code
        assert r.json()["vote"]["voteRound"] == 1


# FIXED in Phase 3 (was a LOW finding)
def test_finding_vote_write_500_on_vote_round_zero(mk):
    e = mk(5, to="r-vote")
    c = e.db()
    c.execute("UPDATE rooms SET vote_round = 0 WHERE code = ?", (e.code,))
    c.commit()
    c.close()
    p = e.players[1]
    r = e.post(p, "vote", {"target": "alpha" if p.cid != "alpha" else "bravo"})
    assert r.status_code < 500, r.status_code


# FIXED in Phase 3 (was a LOW finding)
def test_finding_auto_reveal_batch_follows_scenario_order(tmp_path):
    root = tmp_path / "roots"
    shutil.copytree(SYN_DIR, root / "syn-location")
    vp = root / "syn-location" / "variants" / "5.json"
    v = json.loads(vp.read_text(encoding="utf-8"))
    for ev in v["evidence"]:
        if ev["id"] in ("ev-atrium-note", "ev-garden-memo", "ev-atrium-ledger", "ev-vault-chat"):
            ev["mandatory"] = True
            ev["mandatoryRevealBy"] = "r-talk1"
    vp.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    orders = set()
    for i in range(8):
        e = SynEnv(tmp_path, 5, name=f"ord{i}", root=root)
        try:
            e.create()
            e.start()
            e.goto("r-inv1")
            for p in e.players:
                e.investigate(p, "atrium")
                e.investigate(p, "garden")
            e.goto("r-talk1")
            e.goto("r-inv2")
            batch = tuple(x for x in e.snap().shared_order if x in ("ev-atrium-note", "ev-garden-memo", "ev-atrium-ledger", "ev-vault-chat"))
            assert len(batch) == 4
            orders.add(batch)
        finally:
            e.close()
    assert len(orders) > 1, f"all 8 rooms revealed the mandatory batch in the same order: {orders}"
