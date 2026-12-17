"""(1) Mutation controls: deliberately break the application (monkeypatch) and prove the Phase 3 scanners notice.
(2) Evidence-mode (EP.00 planted copy) leak checks: teasers, card order, opened flags, per-viewer content.
(3) Findings that are confirmed weaknesses (xfail strict, one test per finding)."""
import json
import re

import pytest

from .syn_env import SynEnv, rid, scan_rec, scan_syn, struct_problems


# ───────────────────────── (1) mutation controls ─────────────────────────

@pytest.fixture
def senv(tmp_path):
    made = []

    def _mk(size=5):
        e = SynEnv(tmp_path, size, name=f"mut{len(made)}")
        made.append(e)
        e.create()
        e.start()
        return e
    yield _mk
    for e in made:
        e.close()


def _problems(env):
    out = []
    for rec in env.log:
        out += scan_rec(env, rec)
        if rec.kind == "state" and rec.status == 200 and rec.viewer is not None and rec.url.endswith("/state"):
            out += struct_problems(env, json.loads(rec.text), rec.viewer, rec.snap, "x")
    return out


def _small_game(e):
    e.goto("r-inv1")
    for i, p in enumerate(e.players):
        e.investigate(p, ["atrium", "lab", "garden", "vault"][i % 4])
    for p in e.players:
        e.get(p, "state")
        e.get(p, "me/role")


def test_control_clean_run_has_no_problems(senv):
    e = senv()
    _small_game(e)
    assert _problems(e) == []


def test_control_scanner_detects_evidence_boxes_of_another_player(senv, monkeypatch):
    import app.views.state as st
    orig = st.build_evidence_boxes
    e = senv()
    host_id = e.host.id
    monkeypatch.setattr(st, "build_evidence_boxes", lambda conn, ctx, rv, room, player_id: orig(conn, ctx, rv, room, host_id))
    _small_game(e)
    probs = _problems(e)
    assert any("forbidden sentinel" in p or "mine box" in p for p in probs), probs[:3]


def test_control_scanner_detects_early_truth(senv, monkeypatch):
    import app.views.state as st
    import app.views.result as rs
    e = senv()
    orig = st.build_result
    from app.engine import machine
    monkeypatch.setattr(st, "build_result", lambda conn, ctx, rv, room, pid: rs.ResultDTO(step=4, final=True, truth=rs.build_truth(conn, ctx, rv, room)))
    _small_game(e)
    probs = _problems(e)
    assert any("solution" in p or "result present" in p for p in probs), probs[:3]


def test_control_scanner_detects_asset_policy_hole(senv, monkeypatch):
    import app.api.assets as api_assets
    e = senv()
    e.goto("r-inv1")
    monkeypatch.setattr(api_assets, "can_view_asset", lambda *a, **k: True)
    probs = e.sweep_assets([e.players[1]])
    assert any("expected 404 got 200" in p for p in probs), probs[:3]


def test_control_scanner_detects_leaked_internal_ids_and_kinds(senv, monkeypatch):
    import app.views.evidence as ev
    e = senv()
    orig = ev.EvidenceCardDTO

    class Leaky(orig):
        pass
    # add a hidden field through the serializer to mimic a careless DTO change
    import app.views.state as st
    real = st.build_state

    def leaky(*a, **k):
        d = real(*a, **k)
        d.__dict__["_x"] = 1
        return d
    probs = scan_syn(e, json.dumps({"evidence": {"mine": [{"kind": "decisive", "ref": "e0", "title": "x", "id": "ev-smoking-gun"}]}}),
                     {}, e.host, "state", 200, e.snap(), "mutant")
    assert any("ev-smoking-gun" in p for p in probs) and any("decisive" in p for p in probs)
    from .harness import scan_keys, Rec
    rec = Rec(e.host, "GET", f"/api/rooms/{e.code}/state", 200, {}, json.dumps({"evidence": {"mine": [{"kind": "x", "pointsTo": []}]}}),
              b"", "post")
    assert scan_keys(rec)


# ───────────────────────── (2) evidence mode on the planted EP.00 copy ─────────────────────────

EVT = re.compile(r"SENTINEL_(evtitle|evteaser|evcontent)_(\d)_([A-Za-z0-9]+)")


def _goto(g, app, clock, round_id: str):
    ctx = app.state.ctx
    from contextlib import closing
    for _ in range(30):
        with closing(ctx.connect()) as c:
            row = c.execute("SELECT status, round_index, ends_at FROM rooms WHERE code = ?", (g.code,)).fetchone()
        rounds = ["r-read", "r-brief", "r-intro", "r-inv1", "r-talk1", "r-inv2", "r-talk2", "r-vote"]
        if rounds[row["round_index"]] == round_id:
            return
        clock.advance(max(0, row["ends_at"] - clock.now_ms()) + 1)
        g.get(g.host, "state")
    raise AssertionError(round_id)


def _sealed(state):
    return {l["id"]: l.get("cards", []) for l in state["investigation"]["locations"]}


def test_evidence_mode_sealed_cards_teasers_order_and_opened(rc, mk, clock, app, reg):
    size = 5
    orders = []
    for i in range(10):
        g = mk(size, start=True)
        _goto(g, app, clock, "r-inv1")
        states = {p.id: g.get(p, "state").json() for p in g.players}
        inv0 = states[g.host.id]["investigation"]
        assert inv0["mode"] == "evidence"
        sealed0 = _sealed(states[g.host.id])
        assert set(sealed0) == {"counter", "storage"}
        for p in g.players:                      # same cards, same order, same teasers for everybody; nobody has opened any
            assert _sealed(states[p.id]) == sealed0
            assert all(c["opened"] is False for cs in sealed0.values() for c in cs)
            assert states[p.id]["evidence"]["mine"] == []
        for cs in sealed0.values():
            for c in cs:
                assert set(c) == {"ref", "title", "teaser", "opened"}
        # round-2-only evidence is not offered (nor its title / teaser) in round 1
        blob = json.dumps(states[g.host.id])
        r2_only = [t for t in reg.toks.values() if t.kind == "evidence" and t.variant == size and
                   any(x in t.token for x in ("scoresheet", "chatrunner", "photoshelf", "hostscript"))]
        assert r2_only
        for t in r2_only:
            assert t.token not in blob, t.token
        # content sentinels are not present before opening, title / teaser are (sealed card)
        assert not [m for m in EVT.findall(blob) if m[0] == "evcontent"]
        assert [m for m in EVT.findall(blob) if m[0] in ("evtitle", "evteaser")]
        orders.append(tuple(c["ref"] for c in sealed0["counter"]))
        # opening: only the opener gets content and the opened flag
        p1, p2 = g.players[1], g.players[2]
        ref = sealed0["counter"][0]["ref"]
        ri = states[g.host.id]["phase"]["roundIndex"]
        r = g.post(p1, "investigate", {"roundIndex": ri, "evidenceRef": ref})
        assert r.status_code == 200, r.text
        s1 = g.get(p1, "state").json()
        s2 = g.get(p2, "state").json()
        sh = g.get(g.host, "state").json()
        assert [c["opened"] for c in _sealed(s1)["counter"]][0] is True
        assert all(c["opened"] is False for cs in _sealed(s2).values() for c in cs)
        assert len(s1["evidence"]["mine"]) == 1 and s2["evidence"]["mine"] == [] and sh["evidence"]["mine"] == []
        opened_eid = None
        for t in reg.toks.values():
            if t.kind == "evidence" and t.variant == size and "evcontent" in t.token and t.token in json.dumps(s1):
                opened_eid = t.token
        assert opened_eid
        assert opened_eid not in json.dumps(s2) and opened_eid not in json.dumps(sh)
        # wrong mode / both / none are 400; a round-2 ref is the same 404 as a random ref
        assert g.post(p1, "investigate", {"roundIndex": ri, "locationId": "counter"}).status_code == 400
        assert g.post(p1, "investigate", {"roundIndex": ri, "locationId": "counter", "evidenceRef": ref}).status_code == 400
        assert g.post(p1, "investigate", {"roundIndex": ri}).status_code == 400
        a = g.post(p1, "investigate", {"roundIndex": ri, "evidenceRef": "e" + "1" * 16})
        assert a.status_code == 404
        # charges: 2 per round, re-opening an owned card is free
        assert g.post(p1, "investigate", {"roundIndex": ri, "evidenceRef": ref}).status_code == 200
        other = sealed0["storage"][0]["ref"]
        assert g.post(p1, "investigate", {"roundIndex": ri, "evidenceRef": other}).status_code == 200
        third = sealed0["counter"][1]["ref"]
        r = g.post(p1, "investigate", {"roundIndex": ri, "evidenceRef": third})
        assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
        assert g.post(p1, "investigate", {"roundIndex": ri, "evidenceRef": ref}).status_code == 200
        # nothing else of the content leaks to other players via WS-shaped state or errors
        for rec in rc.log[-12:]:
            assert "evcontent" not in rec.text or rec.viewer is p1 or rec.status >= 400 and "evcontent" not in rec.text
    assert len(set(orders)) == 10          # refs are room specific
    assert all(len(o) == len(set(o)) for o in orders)


def test_evidence_mode_card_order_is_not_scenario_order(rc, mk, clock, app):
    """Position of the same evidence inside a location varies between rooms (shuffled by a room key)."""
    seen = set()
    from app.services.refs import evidence_ref
    from contextlib import closing
    pos = []
    for i in range(14):
        g = mk(5, start=True)
        _goto(g, app, clock, "r-inv1")
        ctx = app.state.ctx
        with closing(ctx.connect()) as c:
            room_id = c.execute("SELECT id FROM rooms WHERE code = ?", (g.code,)).fetchone()[0]
        cards = _sealed(g.get(g.host, "state").json())["counter"]
        scen_order = [evidence_ref(ctx, room_id, e) for e in ("ev-key-log", "ev-winner-pos")]   # EP.00 file order
        pos.append(tuple(c["ref"] for c in cards) == tuple(scen_order))
        seen.add(tuple(c["ref"] == scen_order[0] for c in cards))
    assert len(seen) == 2, "order of the cards does not vary between rooms"
    assert 0 < sum(pos) < len(pos)


# ───────────────────────── (3) findings ─────────────────────────

# FIXED in Phase 3 (was a LOW finding)
def test_finding_json_responses_lack_nosniff(tmp_path):
    e = SynEnv(tmp_path, 4, name="ns")
    try:
        e.create()
        e.start()
        r = e.raw_post(e.players[1], "me/notes", {"text": "<img src=x onerror=alert(1)>", "baseRev": 0})
        assert r.status_code == 200
        assert r.headers.get("x-content-type-options") == "nosniff"
    finally:
        e.close()


# FIXED in Phase 4 (was F1): per-player rate limit on game writes. NOTE: the previous xfail posted WITHOUT a requestId
# (-> 422 invalid_request for every call), so it could never see a 429 regardless of the limiter. Fresh requestIds now.
def test_finding_game_writes_have_rate_limit(tmp_path):
    e = SynEnv(tmp_path, 4, name="rl")
    try:
        e.create()
        e.start()
        e.goto("r-inv1")  # real investigation stage (not the role-read/lobby stage)
        limit = e.settings.game_write_limit_per_min
        a, b = e.players[1], e.players[2]
        codes = []
        for _ in range(limit + 40):
            r = e.post(a, "investigate", {"locationId": "atrium"})
            codes.append(r.status_code)
            if r.status_code == 429:
                break
        assert 429 in codes, "fresh-requestId investigate calls were never rate limited"
        assert r.headers["retry-after"].isdigit() and int(r.headers["retry-after"]) >= 1
        assert r.json()["error"]["code"] == "rate_limited"
        # limit is per player, not per IP / room: another player on the same (test client) address is unaffected
        assert e.post(b, "investigate", {"locationId": "lab"}).status_code == 200
        # other game writes of the limited player are limited too (one shared per-player bucket)
        assert e.post(a, "round/ready", {}).status_code == 429
        # the window slides: after a minute the player can act again
        e.clock.advance(61_000)
        assert e.post(a, "investigate", {"locationId": "atrium"}).status_code in (200, 409)
    finally:
        e.close()


def test_idempotent_replay_does_not_consume_game_write_budget(tmp_path):
    e = SynEnv(tmp_path, 4, name="rlr")
    try:
        e.create()
        e.start()
        e.goto("r-inv1")
        a = e.players[1]
        first = e.post(a, "investigate", {"locationId": "atrium"}, request_id="11111111-1111-4111-8111-111111111111")
        assert first.status_code == 200
        for _ in range(e.settings.game_write_limit_per_min + 30):  # replays of the same requestId
            r = e.post(a, "investigate", {"locationId": "atrium"}, request_id="11111111-1111-4111-8111-111111111111")
            assert r.status_code == 200 and r.json()["duplicate"] is True
        assert e.post(a, "investigate", {"locationId": "lab"}).status_code in (200, 409)  # budget untouched
    finally:
        e.close()


def test_reused_request_id_with_changed_body_is_not_exempt_from_rate_limit(tmp_path):
    """재전송 면제는 요청 지문이 같을 때만. 성공한 requestId 를 재사용하며 본문만 바꾸면 한도에 센다(서비스는 409)."""
    e = SynEnv(tmp_path, 4, name="rlfp")
    try:
        e.create()
        e.start()
        e.goto("r-inv1")
        a = e.players[1]
        rid = "22222222-2222-4222-8222-222222222222"
        assert e.post(a, "investigate", {"locationId": "atrium"}, request_id=rid).status_code == 200
        codes = []
        for _ in range(e.settings.game_write_limit_per_min + 30):
            r = e.post(a, "investigate", {"locationId": "lab"}, request_id=rid)
            codes.append(r.status_code)
            if r.status_code == 429:
                break
        assert codes[0] == 409 and 429 in codes, codes[:5]
        assert r.json()["error"]["code"] == "rate_limited"
    finally:
        e.close()


def test_sliding_limiter_acquire_is_atomic_under_threads():
    import threading
    from app.services.limits import SlidingLimiter
    lim = SlidingLimiter(lambda: 1000, 20, 60_000)
    ok = []
    def worker():
        for _ in range(50):
            if lim.acquire("k") == 0:
                ok.append(1)
    ts = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(ok) == 20
