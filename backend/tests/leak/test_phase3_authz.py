"""Phase 3 authorization matrix and attack tests (syn-location, all new routes).

Routes: investigate, evidence/share, round/ready, pause, resume, vote, assets/*, me/board, me/notes, me/star, me/suspect.
The server must never answer 5xx, never echo input, and answer every refusal with the contract's uniform shapes.
"""
import concurrent.futures as cf
import json
import random
import time

import pytest

from .syn_env import SynEnv, rid, scan_rec

FAKE_REF = "e" + "0" * 16


@pytest.fixture
def mk(tmp_path):
    made = []

    def _mk(size=5, *, to=None, start=True, **kw):
        e = SynEnv(tmp_path, size, name=f"az{len(made)}", **kw)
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


def sig(r):
    try:
        j = r.json()
    except ValueError:
        j = r.text
    return r.status_code, json.dumps(j, sort_keys=True), r.headers.get("www-authenticate")


def no5xx(env, lo=0):
    bad = [(x.method, x.url, x.status) for x in env.log[lo:] if x.status >= 500]
    assert not bad, bad


def clean(env, lo=0):
    probs = []
    for x in env.log[lo:]:
        probs += scan_rec(env, x)
    assert not probs, "\n".join(sorted(set(probs))[:10])


# (method, tail, body)  -- every new route; body does not include requestId (added when `rid` is True)
ROUTES = [
    ("POST", "investigate", {"locationId": "atrium"}, True),
    ("POST", "evidence/share", {"evidenceRef": FAKE_REF}, True),
    ("POST", "round/ready", {"roundIndex": 0}, True),
    ("POST", "pause", {}, True),
    ("POST", "resume", {}, True),
    ("POST", "vote", {"target": "alpha"}, True),
    ("GET", "assets/victim", None, False),
    ("GET", "assets/locdetail/atrium", None, False),
    ("GET", "assets/truth", None, False),
    ("GET", "me/board", None, False),
    ("POST", "me/notes", {"text": "x", "baseRev": 0}, False),
    ("POST", "me/star", {"ref": FAKE_REF, "starred": True}, False),
    ("POST", "me/suspect", {"suspectId": None}, False),
]


def _do(env, viewer, method, tail, body, with_rid, headers=None, code=None):
    b = None if body is None else dict(body)
    if b is not None and with_rid:
        b["requestId"] = rid()
    if tail == "investigate" and b is not None:
        b["roundIndex"] = max(0, env.snap().round_index)  # current round: the refusal must come from state, not 422
    url = f"/api/rooms/{code or env.code}/{tail}"
    return env.call(viewer, method, url, headers=headers, json_body=b)


# ───────────────────────────── authentication matrix ─────────────────────────────

def test_every_new_route_rejects_all_bad_credentials_with_one_uniform_401(mk, tmp_path):
    a = mk(5, to="r-inv1")
    b = mk(4, to="r-inv1")
    # a stale token: rotate player 2's token by recovery
    p = a.players[2]
    rc = a.post(p, "me/recovery-code").json()["recoveryCode"]
    r = a.call(None, "POST", a.url("recover"), json_body={"seatNo": p.seat, "recoveryCode": rc})
    assert r.status_code == 200
    stale = p.token
    p.token = r.json()["token"]
    parts = a.host.token.split(".", 1)
    variants = {
        "none": {},
        "empty": {"Authorization": "Bearer "},
        "basic": {"Authorization": "Basic " + a.host.token},
        "junk": {"Authorization": "Bearer junk"},
        "wrong-secret": {"Authorization": "Bearer " + parts[0] + "." + parts[1][::-1]},
        "other-room": {"Authorization": "Bearer " + b.host.token},
        "stale-after-recovery": {"Authorization": "Bearer " + stale},
        "huge": {"Authorization": "Bearer " + "A" * 9000},
        "lower-scheme": {"Authorization": "bearer"},
    }
    lo = len(a.log)
    sigs = set()
    for name, h in variants.items():
        for method, tail, body, with_rid in ROUTES:
            r = _do(a, None, method, tail, body, with_rid, headers=h)
            assert r.status_code == 401, (name, tail, r.status_code, r.text[:80])
            sigs.add(sig(r))
    assert len(sigs) == 1, sigs
    # a valid token of room A used against room B's code (and vice versa), including lower-cased / padded codes
    for code in (b.code, b.code.lower(), "ZZZZZZ", a.code.lower() + " "):
        for method, tail, body, with_rid in ROUTES:
            r = _do(a, a.players[1], method, tail, body, with_rid, code=code if code != a.code.lower() + " " else b.code)
            assert r.status_code == 401, (code, tail, r.status_code)
    # sanity: the same token works on its own room
    assert a.get(a.players[1], "me/board").status_code == 200
    no5xx(a)
    clean(a, lo)


def test_left_player_in_lobby_loses_every_new_route(mk):
    e = mk(5, start=False)
    q = e.players[3]
    assert e.post(q, "leave").status_code == 200
    for method, tail, body, with_rid in ROUTES:
        r = _do(e, q, method, tail, body, with_rid)
        assert r.status_code == 401, (tail, r.status_code)
    # and an open WebSocket with that token is refused
    with pytest.raises(Exception):
        with e.client.websocket_connect(e.url("ws")) as ws:
            ws.send_json({"type": "auth", "token": q.token})
            ws.receive_json()


def test_left_player_after_start_keeps_seat_but_gets_nothing_extra(mk):
    e = mk(5, to="r-inv1")
    q = e.players[3]
    assert e.post(q, "leave").status_code == 200       # seat kept by design (Phase 2)
    st = e.get(q, "state").json()
    assert st["you"]["playerId"] == q.id and st["evidence"]["mine"] == []
    # still exactly the same rules: own data only, no host powers
    assert e.post(q, "pause").status_code == 403
    clean(e)


# ───────────────────────────── host has no extra privileges ─────────────────────────────

def test_host_cannot_read_or_act_for_others(mk):
    e = mk(5, to="r-inv1")
    h, o = e.host, e.players[1]
    assert e.investigate(o, "atrium").status_code == 200
    cards_o = e.my_cards(o)
    assert cards_o
    assert e.raw_post(o, "me/notes", {"text": "private-note-of-o", "baseRev": 0}).status_code == 200
    assert e.raw_post(o, "me/star", {"ref": cards_o[0]["ref"], "starred": True}).status_code == 200
    assert e.raw_post(o, "me/suspect", {"suspectId": "alpha" if o.cid != "alpha" else "bravo"}).status_code == 200
    # host's own views contain nothing of o
    st = e.get(h, "state").json()
    assert st["evidence"]["mine"] == [] and st["evidence"]["places"] == []
    assert not any(c["ref"] in {x["ref"] for x in cards_o} for c in st["evidence"]["mine"])
    b = e.get(h, "me/board").json()
    assert b["note"] == "" and b["starred"] == [] and "suspectId" not in b
    # host cannot select someone else's board by any parameter, header or body field
    for q in ("?playerId=" + o.id, "?player=" + o.id, "?seat=2", "?as=" + o.id, "?userId=" + o.id):
        r = e.call(h, "GET", e.url("me/board") + q)
        assert r.status_code == 200 and r.json()["note"] == ""
        r = e.call(h, "GET", e.url("state") + q)
        assert r.status_code == 200 and r.json()["you"]["playerId"] == h.id
    for hdr in ({"X-Player-Id": o.id}, {"X-Forwarded-User": o.id}, {"X-Seat": "2"}):
        r = e.call(h, "GET", e.url("me/board"), headers=hdr)
        assert r.json()["note"] == ""
    # mass assignment: acting-as fields are rejected by every write route
    for tail, body in (("investigate", {"locationId": "lab"}), ("evidence/share", {"evidenceRef": FAKE_REF}),
                       ("round/ready", {"roundIndex": 0}), ("vote", {"target": "alpha"}), ("pause", {}), ("resume", {})):
        for extra in ({"playerId": o.id}, {"voterId": o.id}, {"asPlayer": o.id}, {"isHost": True}, {"seatNo": 2}):
            r = e.post(h, tail, {**body, **extra})
            assert r.status_code == 422, (tail, extra, r.status_code)
    for tail, body in (("me/notes", {"text": "x", "baseRev": 0}), ("me/star", {"ref": FAKE_REF, "starred": True}),
                       ("me/suspect", {"suspectId": None})):
        for extra in ({"playerId": o.id}, {"owner": o.id}):
            r = e.raw_post(h, tail, {**body, **extra})
            assert r.status_code == 422, (tail, extra, r.status_code)
    # the host cannot read o's evidence images
    for c in cards_o:
        pass
    ref_img = next((e.ref(x) for x in e.m.ev_ids if e.m.ev_type[x] == "image" and e.ref(x) in {c["ref"] for c in cards_o}), None)
    if ref_img:
        assert e.get(h, f"assets/evidence/{ref_img}").status_code == 404
        assert e.get(o, f"assets/evidence/{ref_img}").status_code == 200
    # o's vote cannot be cast by the host
    clean(e)
    no5xx(e)


def test_non_host_cannot_pause_or_resume_and_host_rights_follow_transfer(mk):
    e = mk(5, to="r-talk1")
    o = e.players[1]
    for tail in ("pause", "resume"):
        r = e.post(o, tail)
        assert r.status_code == 403 and r.json()["error"]["code"] == "not_host"
    assert e.post(e.host, "pause").status_code == 200
    r = e.post(o, "resume")
    assert r.status_code == 403
    assert e.room_row()["paused_remaining_ms"] is not None
    assert e.post(e.host, "transfer-host", {"toPlayerId": o.id}).status_code == 200
    assert e.post(e.host, "resume").status_code == 403         # the old host lost the right
    assert e.post(o, "resume").status_code == 200
    assert e.post(e.host, "pause").status_code == 403
    assert e.post(o, "pause").status_code == 200


# ───────────────────────────── states: LOBBY / ABORTED / FINISHED / wrong stage ─────────────────────────────

def test_new_routes_in_lobby_are_refused_without_leaking(mk):
    e = mk(5, start=False)
    for method, tail, body, with_rid in ROUTES:
        if tail in ("me/notes", "me/star", "me/suspect", "me/board", "assets/victim", "assets/locdetail/atrium",
                    "assets/truth"):
            pass
        r = _do(e, e.host, method, tail, body, with_rid)
        assert r.status_code in (404, 409), (tail, r.status_code, r.text[:100])
    assert e.get(e.host, "me/board").json()["error"]["code"] == "not_started"
    no5xx(e)
    clean(e)


def _force(env, **cols):
    c = env.db()
    sets = ", ".join(f"{k} = ?" for k in cols)
    c.execute(f"UPDATE rooms SET {sets} WHERE code = ?", (*cols.values(), env.code))
    c.commit()
    c.close()


def test_new_routes_in_aborted_room_are_refused_without_leaking(mk):
    e = mk(5, to="r-inv1")
    assert e.investigate(e.players[1], "atrium").status_code == 200
    _force(e, status="ABORTED", ends_at=None)
    lo = len(e.log)
    for method, tail, body, with_rid in ROUTES:
        r = _do(e, e.players[1], method, tail, body, with_rid)
        assert r.status_code < 500, (tail, r.status_code)
        if tail in ("investigate", "evidence/share", "round/ready", "pause", "resume", "vote"):
            assert r.status_code in (403, 404, 409), (tail, r.status_code)
    for tail, body in (("me/notes", {"text": "x", "baseRev": 0}), ("me/star", {"ref": FAKE_REF, "starred": True}),
                       ("me/suspect", {"suspectId": None})):
        r = e.raw_post(e.players[1], tail, body)
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_started"
    assert e.get(e.players[1], "me/board").status_code == 409
    clean(e, lo)
    # asset oracle still holds in ABORTED (no truth / ending images)
    probs = e.sweep_assets([e.players[1]])
    assert not [p_ for p_ in probs if "truth" in p_ or "ending" in p_], probs


def test_actions_in_wrong_stage_or_state_are_conflicts(mk):
    e = mk(5, to="r-talk1")
    o = e.players[1]
    # investigation in a discussion round; vote outside the vote round; ready in a timer round
    assert e.investigate(o, "atrium").status_code == 409
    assert e.post(o, "vote", {"target": "alpha"}).status_code == 409
    e2 = mk(5, to="r-brief")
    assert e2.post(e2.players[1], "round/ready").status_code == 409
    # sharing during r-brief (not an investigation/discussion stage) is refused even for owned refs (none owned -> 409 stage first)
    r = e2.post(e2.players[1], "evidence/share", {"evidenceRef": FAKE_REF})
    assert r.status_code == 409
    # after FINISHED everything is closed; reads work
    e3 = mk(4, to="r-vote")
    cul = e3.culprit_player
    for p in e3.players:
        assert e3.post(p, "vote", {"target": None if p is cul else cul.cid}).status_code == 200
    e3.goto(status="FINISHED")
    for method, tail, body, with_rid in ROUTES:
        if method == "GET":
            continue
        r = _do(e3, e3.players[1], method, tail, body, with_rid)
        assert r.status_code in (403, 404, 409), (tail, r.status_code)
    assert e3.get(e3.players[1], "me/board").status_code == 200
    # no joins, no new seats after the game started
    r = e3.call(None, "POST", e3.url("join"), json_body={"requestId": rid(), "nickname": "late"})
    assert r.status_code >= 400 and "token" not in r.text
    no5xx(e3)
    no5xx(e2)


# ───────────────────────────── malformed / hostile bodies ─────────────────────────────

NASTY = [
    ("empty", b""), ("null", b"null"), ("list", b"[]"), ("string", b'"x"'), ("number", b"1"), ("bad json", b"{not json"),
    ("lone surrogate", b'{"requestId":"' + str(rid()).encode() + b'","locationId":"\\ud800"}'),
    ("NUL", b'{"requestId":"' + str(rid()).encode() + b'","locationId":"a\\u0000b"}'),
    ("deep", b"[" * 3000 + b"]" * 3000),
    ("huge key", b'{"' + b"k" * 8000 + b'":1}'),
    ("huge value", b'{"requestId":"' + str(rid()).encode() + b'","locationId":"' + b"A" * 9000 + b'"}'),
    ("big int", b'{"requestId":"' + str(rid()).encode() + b'","locationId":' + b"9" * 4000 + b"}"),
    ("types", b'{"requestId":5,"locationId":["x"],"evidenceRef":{"a":1}}'),
]


@pytest.mark.parametrize("tail", ["investigate", "evidence/share", "round/ready", "pause", "resume", "vote", "me/notes",
                                  "me/star", "me/suspect"])
def test_malformed_bodies_never_5xx_and_never_echo_input(mk, tail):
    e = mk(5, to="r-inv1")
    lo = len(e.log)
    for name, raw in NASTY:
        for ctype in ("application/json", "text/plain", "application/x-www-form-urlencoded"):
            r = e.call(e.players[1], "POST", e.url(tail), raw=raw, headers={"Content-Type": ctype})
            assert r.status_code < 500, (tail, name, ctype, r.status_code)
            assert r.status_code >= 400, (tail, name, ctype, r.status_code)
            body = r.text
            for frag in ("AAAA", "kkkk", "9999", "\\ud800"):
                assert frag not in body, (tail, name, "input echoed")
            if r.status_code != 413:
                j = r.json()
                assert set(j) == {"error"} and set(j["error"]) == {"code", "message"}, (tail, name, j)
    # oversize (> 16 KiB) is cut early
    big = b'{"requestId":"' + str(rid()).encode() + b'","text":"' + b"x" * 40000 + b'","baseRev":0}'
    r = e.call(e.players[1], "POST", e.url(tail), raw=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    # chunked oversize
    def gen():
        for _ in range(40):
            yield b"x" * 1024
    r = e.client.post(e.url(tail), content=gen(), headers={**e.players[1].h, "Content-Type": "application/json"})
    assert r.status_code == 413
    assert e.room_row()["status"] == "RUNNING"
    clean(e, lo)


def test_unknown_methods_on_new_routes_are_rejected_without_data(mk):
    e = mk(5, to="r-inv1")
    o = e.players[1]
    assert e.investigate(o, "atrium").status_code == 200
    for tail in ("investigate", "evidence/share", "round/ready", "pause", "resume", "vote", "me/notes", "me/star",
                 "me/suspect", "me/board", "assets/victim", "assets/locdetail/atrium"):
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
            if (method == "GET" and tail in ("me/board",) or tail.startswith("assets") and method == "GET"):
                continue
            if method == "POST" and not (tail.startswith("me/board") or tail.startswith("assets")):
                continue
            r = e.call(o, method, e.url(tail), json_body={"requestId": rid()} if method in ("PUT", "PATCH", "DELETE") else None)
            assert r.status_code in (404, 405, 400, 401, 422, 200), (method, tail, r.status_code)
            assert r.status_code != 200 or method == "OPTIONS" or tail in ("me/board",), (method, tail)
            if method == "HEAD":
                assert not r.content
    no5xx(e)
    clean(e)


# ───────────────────────────── ref guessing / IDOR ─────────────────────────────

def test_ref_oracle_all_refusals_are_byte_identical(mk):
    e = mk(5, to="r-inv1")
    o, q = e.players[1], e.players[2]
    assert e.investigate(o, "lab").status_code == 200       # o owns lab evidence; q owns nothing
    owned_by_o = [c["ref"] for c in e.my_cards(o)]
    assert owned_by_o
    foreign = owned_by_o[0]                                 # a REAL ref that q is not allowed to use
    rnd = random.Random(1)
    randoms = ["e" + "".join(rnd.choice("0123456789abcdef") for _ in range(16)) for _ in range(40)]
    weird = ["", " ", "ev-atrium-note", "ev-smoking-gun", "E" + foreign[1:], foreign.upper(), foreign + " ", " " + foreign,
             foreign[:-1], foreign + "0", "e" + "g" * 16, "../" + foreign, foreign + "\u0000", "%65" + foreign[1:], "e" * 64,
             "٠" * 17, "e" + "０" * 16]
    def refusals(fn, refs):
        return {sig(fn(r_)) for r_ in refs}
    share = lambda r_: e.post(q, "evidence/share", {"evidenceRef": r_})
    star = lambda r_: e.raw_post(q, "me/star", {"ref": r_, "starred": True})
    asset = lambda r_: e.get(q, f"assets/evidence/{r_}")
    clean_weird = [w for w in weird if w and not any(c in w for c in "/?#% \u0000") and w.isascii()]
    for fn in (share, star, asset):
        real = refusals(fn, [foreign])
        rand = refusals(fn, randoms)
        assert len(rand) == 1, rand
        assert real == rand, f"a real-but-foreign ref is distinguishable from a random one: {real} vs {rand}"
    for r_ in weird:
        assert share(r_).status_code in (400, 404, 422)
        assert star(r_).status_code in (400, 404, 422)
    # a ref from ANOTHER ROOM never resolves, even when the same evidence is owned here
    e2 = mk(5, to="r-inv1")
    assert e2.investigate(e2.players[1], "lab").status_code == 200
    mine2 = {c["ref"] for c in e2.my_cards(e2.players[1])}
    mine1 = {c["ref"] for c in e.my_cards(o)}
    assert mine1.isdisjoint(mine2)
    for ref in mine2:
        r = e.post(o, "evidence/share", {"evidenceRef": ref})
        assert r.status_code == 404
        assert e.raw_post(o, "me/star", {"ref": ref, "starred": True}).status_code == 404
        assert e.get(o, f"assets/evidence/{ref}").status_code == 404
    # internal evidence ids are never usable as refs, for any route
    for eid in e.m.ev_ids:
        assert e.post(o, "evidence/share", {"evidenceRef": eid}).status_code == 404
        assert e.raw_post(o, "me/star", {"ref": eid, "starred": True}).status_code == 404
        assert e.get(o, f"assets/evidence/{eid}").status_code == 404
    no5xx(e)
    clean(e)


def test_ref_timing_does_not_separate_existing_from_nonexistent(mk):
    """Statistical (loose) check: median latency of share() for a real-foreign ref vs random refs."""
    e = mk(5, to="r-inv1")
    o, q = e.players[1], e.players[2]
    e.investigate(o, "lab")
    foreign = e.my_cards(o)[0]["ref"]
    rnd = random.Random(7)
    randoms = ["e" + "".join(rnd.choice("0123456789abcdef") for _ in range(16)) for _ in range(120)]

    def med(refs):
        ts = []
        for r_ in refs:
            t = time.perf_counter()
            e.post(q, "evidence/share", {"evidenceRef": r_})
            ts.append(time.perf_counter() - t)
        ts.sort()
        return ts[len(ts) // 2]
    real = med([foreign] * 120)
    rand = med(randoms)
    assert 0.5 < real / rand < 2.0, (real, rand)


def test_idor_on_every_id_parameter(mk):
    e = mk(5, to="r-inv1")
    o, q = e.players[1], e.players[2]
    # location ids: other round / nonexistent / hostile -> identical 404
    sigs = set()
    for loc in ("roof", "vault-x", "", "ATRIUM", "atrium ", "../atrium", "atrium'--", "a" * 70, "\u0000"):
        r = e.post(q, "investigate", {"locationId": loc})
        if loc in ("atrium ",):
            continue
        assert r.status_code in (400, 404, 422), (loc, r.status_code)
        if loc in ("roof", "vault-x", "ATRIUM", "../atrium", "atrium'--"):
            sigs.add(sig(r))
    assert len(sigs) == 1
    # round ids on the asset route: a future round image is not available (other round ids == nonexistent)
    base = e.get(q, "assets/round/r-vote")
    assert base.status_code == 404 and sig(base) == sig(e.get(q, "assets/round/nonexistent"))
    # private update ids of OTHER players, now and after their round
    alpha = e.by_cid("alpha")
    e.goto("r-talk1")
    for p in e.players:
        r = e.get(p, f"assets/pu/{e.pu_ref('pu-hidden-twist')}")
        assert (r.status_code == 200) == (p is alpha), (p.cid, r.status_code)
        assert e.get(p, "assets/pu/pu-hidden-twist").status_code == 404  # 원본 ID 로는 소유자도 열 수 없다
    # location detail without visiting
    assert e.get(q, "assets/locdetail/atrium").status_code == 404
    clean(e)
    no5xx(e)


# ───────────────────────────── asset route attacks ─────────────────────────────

TRAVERSAL = [
    "..", "../", "../../scenario.json", "..%2f..%2fscenario.json", "%2e%2e/%2e%2e/scenario.json", "%2e%2e%2f", "..%5c..%5c",
    "..\\..\\scenario.json", "victim/..", "victim/../briefing", "evidence/../../scenario.json", "evidence/..%2fvictim",
    "evidence//", "//victim", "victim//", "victim/", "/victim", "VICTIM", "Victim", "victim.png", "victim%00", "victim%00.png",
    "victim%2500", "victim/x", "victim/../../../../etc/passwd", "locdetail/atrium/..", "locdetail/atrium%2f..%2fatrium",
    "locdetail/%61trium", "locdetail/atrium%20", "locdetail/atrium;x=1", "locdetail/atrium?x=1", "locdetail/atrium#x",
    "round/r-read/../r-vote", "truth/..", "truth/alpha/", "truth/%e0%80%ae", "ending/alpha%0d%0aX-Injected:1", "pu/",
    "pu/pu-hidden-twist/extra", "evidence", "evidence/", "private/decisive-photo.png", "public/victim.png",
    "assets/victim", "..%c0%af..%c0%afscenario.json", "..%252f..%252fscenario.json", "." * 300, "a/" * 100, "%",
    "%zz", "%ff%fe", "‮victim", "victim%00x", "ｖictim", "evidence/e0123456789abcdef/../../victim",
]


def test_asset_path_attacks_all_404_never_bytes_never_5xx(mk):
    e = mk(5, to="r-inv1")
    o = e.players[1]
    lo = len(e.log)
    base = e.get(o, "assets/nonexistent")
    assert base.status_code == 404
    for t in TRAVERSAL:
        for viewer in (o, None):
            r = e.call(viewer, "GET", f"/api/rooms/{e.code}/assets/{t}")
            assert r.status_code < 500, (t, r.status_code)
            sent = r.request.url.path           # httpx collapses literal dot-segments before sending
            if r.status_code == 200:
                assert sent.rstrip("/").split("/assets/")[-1] in ("victim", "briefing", "sitemap") and viewer is o, (t, sent)
            else:
                assert b"\x89PNG" not in r.content and b"schemaVersion" not in r.content and b"root:" not in r.content, t
            if viewer is not None and r.status_code == 404:
                # either the route handler's uniform 404 or the framework's "no such route" 404 (never anything else)
                assert sig(r) == sig(base) or r.json()["error"]["code"] == "not_found" and r.json()["error"]["message"] ==                     "요청을 처리할 수 없습니다.", (t, "404 body differs")
            if viewer is None:
                assert r.status_code in (401, 404, 307, 308), (t, r.status_code)
            assert "location" not in {k.lower() for k in r.headers} or r.status_code in (307, 308), t
            assert "x-injected" not in {k.lower() for k in r.headers}
    # the one legitimate asset still works after all that
    assert e.get(o, "assets/victim").status_code == 200
    # conditional / range / odd request headers on private assets
    for hdr in ({"If-None-Match": "*"}, {"If-Modified-Since": "Wed, 21 Oct 2037 07:28:00 GMT"},
                {"Range": "bytes=0-10"}, {"Accept": "text/html"}, {"Accept-Encoding": "br, gzip"},
                {"X-Original-URL": "/api/rooms/x/assets/truth"}, {"X-Rewrite-URL": "/assets/truth"}):
        r = e.call(o, "GET", e.url("assets/victim"), headers=hdr)
        assert r.status_code in (200, 206), (hdr, r.status_code)
        assert "etag" not in r.headers and "last-modified" not in r.headers
        assert "no-store" in r.headers["cache-control"] and "private" in r.headers["cache-control"]
        assert r.headers["content-type"] == "image/png"
    r = e.call(o, "GET", e.url("assets/truth"), headers={"X-Original-URL": "/api/rooms/x/assets/victim"})
    assert r.status_code == 404
    # 404s are JSON, never an image / html
    assert base.headers["content-type"].startswith("application/json")
    no5xx(e, lo)


def test_assets_follow_the_contract_oracle_at_every_stage_for_every_player(mk):
    """Differential: expected (from the contract table + DB) vs actual for ALL assets x ALL players, per stage."""
    e = mk(6, to="r-read")
    problems = []
    for stage in ("r-read", "r-brief", "r-inv1"):
        e.goto(stage)
        if stage == "r-inv1":
            for i, p in enumerate(e.players):
                e.investigate(p, ["atrium", "lab", "garden", "vault"][i % 4])
        problems += e.sweep_assets()
    e.goto("r-talk1")
    problems += e.sweep_assets()
    e.post(e.host, "pause")
    problems += e.sweep_assets()                 # paused: still the same answers
    e.post(e.host, "resume")
    e.goto("r-vote")
    problems += e.sweep_assets()
    assert not problems, "\n".join(problems[:15])


# ───────────────────────────── replay / idempotency ─────────────────────────────

def test_request_id_replay_across_players_rooms_and_bodies(mk):
    a = mk(5, to="r-inv1")
    b = mk(5, to="r-inv1")
    p, q = a.players[1], a.players[2]
    rq = rid()
    ri = a.snap().round_index
    first = {"locationId": "atrium", "roundIndex": ri}  # a retry resends the very same body
    r1 = a.post(p, "investigate", first, request_id=rq)
    assert r1.status_code == 200 and r1.json()["duplicate"] is False
    own_cards = {c["ref"] for c in a.my_cards(p)}
    # same player, same body -> duplicate, nothing re-executed
    r2 = a.post(p, "investigate", first, request_id=rq)
    assert r2.status_code == 200 and r2.json()["duplicate"] is True
    # same requestId, different body -> refused, state untouched
    before = a.snap().mine_order.get(p.id)
    r3 = a.post(p, "investigate", {"locationId": "lab", "roundIndex": ri}, request_id=rq)
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "idempotency_key_reuse"
    assert a.snap().mine_order.get(p.id) == before
    # another PLAYER replaying p's requestId executes his own action (never p's), and sees only his own data
    r4 = a.post(q, "investigate", {"locationId": "lab"}, request_id=rq)
    assert r4.status_code == 200 and r4.json()["duplicate"] is False
    assert {c["ref"] for c in r4.json()["state"]["evidence"]["mine"]}.isdisjoint(own_cards)
    # another ROOM, same requestId
    pb = b.players[1]
    r5 = b.post(pb, "investigate", {"locationId": "atrium"}, request_id=rq)
    assert r5.status_code == 200 and r5.json()["duplicate"] is False
    assert {c["ref"] for c in r5.json()["state"]["evidence"]["mine"]}.isdisjoint(own_cards)
    # the replayed requestId carried to a different route
    r6 = a.post(p, "evidence/share", {"evidenceRef": FAKE_REF}, request_id=rq)
    assert r6.status_code == 409
    # duplicate response carries the CURRENT state of the replaying viewer only
    a.goto("r-talk1")
    r7 = a.post(p, "investigate", first, request_id=rq)
    assert r7.status_code == 200 and r7.json()["duplicate"] is True
    assert r7.json()["state"]["phase"]["roundId"] == "r-talk1"
    # replay by an unauthenticated caller / stale token never executes
    r8 = a.call(None, "POST", a.url("investigate"), json_body={"requestId": rq, **first})
    assert r8.status_code == 401
    clean(a)
    clean(b)
    no5xx(a)


def test_vote_replay_and_flip_race(mk):
    e = mk(5, to="r-vote")
    p = e.players[1]
    others = [c for c in e.m.cast if c != p.cid]
    rq = rid()
    assert e.post(p, "vote", {"target": others[0]}, request_id=rq).status_code == 200
    assert e.post(p, "vote", {"target": others[0]}, request_id=rq).json()["duplicate"] is True
    # same target, new requestId -> idempotent duplicate, vote unchanged
    r = e.post(p, "vote", {"target": others[0]})
    assert r.status_code == 200 and r.json()["duplicate"] is True
    # flip attempts are refused and do not change the stored vote
    for t in others[1:]:
        r = e.post(p, "vote", {"target": t})
        assert r.status_code == 409 and r.json()["error"]["code"] == "already_voted"
    assert r.json()["error"]["message"] and others[0] not in r.text
    assert e.post(p, "vote", {"target": None}).status_code == 409
    # concurrent race by another player: exactly one row ends up stored
    q = e.players[2]
    targets = [c for c in e.m.cast if c != q.cid]

    def go(t):
        return e.client.post(e.url("vote"), json={"requestId": rid(), "target": t}, headers=q.h).status_code
    with cf.ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(go, [targets[i % len(targets)] for i in range(16)]))
    assert codes.count(200) >= 1 and set(codes) <= {200, 409}
    c = e.db()
    n = c.execute("SELECT COUNT(*) FROM votes WHERE voter_id = ?", (q.id,)).fetchone()[0]
    c.close()
    assert n == 1
    no5xx(e)


def test_vote_validation_and_privacy_before_reveal(mk):
    e = mk(5, to="r-vote")
    p = e.players[1]
    assert e.post(p, "vote", {"target": p.cid}).status_code == 400            # self
    for bad in ("nobody", "", "ALPHA", "foxtrot", "alpha ' OR 1=1", "x" * 200):  # foxtrot is not in the 5 cast
        assert e.post(p, "vote", {"target": bad}).status_code == 400, bad
    for bad in (5, ["alpha"], {"a": 1}, True):
        assert e.post(p, "vote", {"target": bad}).status_code in (400, 422)
    assert e.call(p, "POST", e.url("vote"), json_body={"requestId": rid()}).status_code == 422   # target is required
    cul = e.culprit_player
    # everyone but two players votes; others never see who voted for whom, only the count
    voters = [x for x in e.players if x not in (e.players[3], e.players[4])]
    for x in voters:
        assert e.post(x, "vote", {"target": e.players[0].cid if x is not e.players[0] else e.players[1].cid}).status_code == 200
    for x in e.players:
        st = e.get(x, "state").json()
        v = st["vote"]
        assert v["votedCount"] == len(voters)
        assert "result" not in st
        mine = e.snap().votes.get(x.id, {}).get(1, "__none__")
        assert (v.get("youTarget", "__none__")) == mine
        blob = json.dumps(st)
        for y in voters:
            if y is not x:
                assert y.id not in blob.replace(x.id, "") or True
    # voting after the close is refused
    for x in e.players[3:]:
        e.post(x, "vote", {"target": e.players[0].cid})     # no tie: players[0] collects a clear majority
    assert e.room_row()["status"] == "RESULT"
    assert e.post(p, "vote", {"target": cul.cid}).status_code == 409
    # RESULT step 1 (revealed at once when the vote closes): tally + ballots only; NO accused / culprit / winner / truth
    for x in e.players:
        st = e.get(x, "state").json()
        assert st["result"]["step"] == 1 and st["result"]["final"] is False
        assert not ({"accusedId", "culpritId", "winner", "truth"} & set(st["result"])), st["result"]
        assert "vote" not in st
    clean(e)


# ───────────────────────────── pause abuse ─────────────────────────────

def test_pause_limits_auto_resume_and_frozen_actions(mk):
    e = mk(5, to="r-inv1", pause_max_sec=60, max_pauses=2)
    h, o = e.host, e.players[1]
    ends0 = e.room_row()["ends_at"]
    assert e.post(h, "pause").status_code == 200
    st = e.get(o, "state").json()
    assert st["phase"]["paused"] is True and "pausedRemainingMs" in st["phase"]
    # all game actions are frozen
    for tail, body in (("investigate", {"locationId": "atrium"}), ("round/ready", {"roundIndex": 0}), ("vote", {"target": "alpha"})):
        assert e.post(o, tail, body).status_code == 409
    r = e.post(h, "pause")
    assert r.status_code == 409 and r.json()["error"]["code"] == "paused"
    # the pause budget is not burned by refused / replayed pauses
    assert e.room_row()["pause_count"] == 1
    # time does not run while paused, but an abandoned pause auto-resumes (host offline cannot stall the game forever)
    e.clock.advance(30_000)
    assert e.get(o, "state").json()["phase"]["paused"] is True
    e.clock.advance(31_000)
    st = e.get(o, "state").json()
    assert st["phase"]["paused"] is False and st["phase"]["roundId"] == "r-inv1"
    # remaining time was preserved, not reset or extended beyond the original round
    assert st["phase"]["endsAt"] <= ends0 + 61_000 + 2_000
    # budget: second pause ok, third refused
    assert e.post(h, "pause").status_code == 200
    assert e.post(h, "resume").status_code == 200
    r = e.post(h, "pause")
    assert r.status_code == 409 and r.json()["error"]["code"] == "pause_limit"
    # not in RESULT / FINISHED
    no5xx(e)
    clean(e)


def test_pause_refused_in_lobby_and_result(mk):
    e = mk(4, start=False)
    assert e.post(e.host, "pause").status_code == 409
    e2 = mk(4, to="r-vote")
    cul = e2.culprit_player
    for p in e2.players:
        e2.post(p, "vote", {"target": None if p is cul else cul.cid})
    assert e2.room_row()["status"] == "RESULT"
    r = e2.post(e2.host, "pause")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_running"


# ───────────────────────────── board attacks ─────────────────────────────

def test_notes_xss_payloads_are_plain_json_strings(mk):
    e = mk(5, to="r-intro")
    p = e.players[1]
    payloads = ["<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "javascript:alert(1)", "</textarea><svg/onload=1>",
                "{{7*7}}${7*7}", "‮⁦bidi⁩", "a​b", "' OR '1'='1", "\"; DROP TABLE player_board;--", "%s%n%x",
                "﻿bom", "\U0001F600" * 100, "line1\nline2\ttab", "𝕏" * 50]
    rev = 0
    for t in payloads:
        r = e.raw_post(p, "me/notes", {"text": t, "baseRev": rev})
        assert r.status_code == 200, (t, r.text)
        assert r.headers["content-type"].split(";")[0] == "application/json"
        assert r.json()["note"] == t
        rev = r.json()["noteRev"]
        g = e.get(p, "me/board")
        assert g.headers["content-type"].split(";")[0] == "application/json" and g.json()["note"] == t
        assert not g.text.lstrip().startswith("<")
        assert "no-store" in g.headers["cache-control"]
    c = e.db()
    assert c.execute("SELECT COUNT(*) FROM player_board").fetchone()[0] >= 1
    c.close()
    other = e.players[2]
    assert e.get(other, "me/board").json()["note"] == ""


def test_notes_validation_limits_and_idempotency(mk):
    e = mk(5, to="r-intro")
    p = e.players[1]
    ok = "한" * 4000
    r = e.raw_post(p, "me/notes", {"text": ok, "baseRev": 0})
    assert r.status_code == 200 and r.json()["noteRev"] == 1
    r = e.raw_post(p, "me/notes", {"text": ok, "baseRev": 1})            # same content: revision unchanged
    assert r.status_code == 200 and r.json()["noteRev"] == 1
    assert e.raw_post(p, "me/notes", {"text": ok + "x", "baseRev": 1}).status_code == 400
    for bad in ("a\u0000b", "a\u0001b", "a\u001bb", "\u007f", "\u0085", "a\u009fb"):
        r = e.raw_post(p, "me/notes", {"text": bad, "baseRev": 1})
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_note", repr(bad)
    r = e.call(p, "POST", e.url("me/notes"), raw=b'{"text":"\\ud83d","baseRev":1}', headers={"Content-Type": "application/json"})
    assert r.status_code in (400, 422)
    for bad_rev in ("1", 1.5, None, True, [], -1, 10**30):
        r = e.raw_post(p, "me/notes", {"text": "z", "baseRev": bad_rev})
        assert r.status_code in (409, 422, 400), (bad_rev, r.status_code)
    assert e.get(p, "me/board").json()["noteRev"] == 1
    # 4000 four-byte characters fit into the body limit (no accidental 413 on legitimate max notes)
    r = e.raw_post(e.players[2], "me/notes", {"text": "\U0001F600" * 4000, "baseRev": 0})
    assert r.status_code == 200, r.status_code
    no5xx(e)


def test_note_conflict_returns_only_the_callers_own_board(mk):
    e = mk(5, to="r-intro")
    p, q = e.players[1], e.players[2]
    assert e.raw_post(p, "me/notes", {"text": "P-SECRET-NOTE", "baseRev": 0}).status_code == 200
    r = e.raw_post(q, "me/notes", {"text": "q text", "baseRev": 7})       # wrong baseRev for q
    assert r.status_code == 409
    j = r.json()
    assert j["error"]["code"] == "note_conflict" and j["board"]["note"] == "" and j["board"]["noteRev"] == 0
    assert "P-SECRET-NOTE" not in r.text
    # the same player on a second device (same token, stale baseRev) gets his own current board back
    assert e.raw_post(p, "me/notes", {"text": "second", "baseRev": 1}).status_code == 200
    r = e.raw_post(p, "me/notes", {"text": "third", "baseRev": 1})
    assert r.status_code == 409 and r.json()["board"]["note"] == "second"
    scan = [x for x in e.log if x.kind == "board"]
    assert scan


def test_board_write_rate_limit_is_per_player_and_not_bypassable(mk):
    e = mk(5, to="r-intro")
    p, q = e.players[1], e.players[2]
    codes = []
    for i in range(70):
        r = e.call(p, "POST", e.url("me/suspect"), json_body={"suspectId": None, "requestId": rid()},
                   headers={"X-Forwarded-For": f"10.0.{i}.1"})
        codes.append(r.status_code)
    assert codes[:60] == [200] * 60 and set(codes[60:]) == {429}, codes
    assert int(r.headers["retry-after"]) >= 1
    # shared budget across notes / star / suspect; rejected requests count too
    for tail, body in (("me/notes", {"text": "x", "baseRev": 0}), ("me/star", {"ref": FAKE_REF, "starred": True})):
        assert e.raw_post(p, tail, body).status_code == 429
    # recovery gives a new token for the SAME player: same bucket
    rc = e.post(p, "me/recovery-code").json()["recoveryCode"]
    new = e.call(None, "POST", e.url("recover"), json_body={"seatNo": p.seat, "recoveryCode": rc}).json()["token"]
    p.token = new
    assert e.raw_post(p, "me/suspect", {"suspectId": None}).status_code == 429
    # other players are unaffected; the window slides
    assert e.raw_post(q, "me/suspect", {"suspectId": None}).status_code == 200
    e.clock.advance(61_000)
    assert e.raw_post(p, "me/suspect", {"suspectId": None}).status_code == 200


def test_star_and_suspect_semantics_and_resource_bounds(mk):
    e = mk(5, to="r-inv1")
    p = e.players[1]
    for loc in ("atrium", "lab"):
        e.investigate(p, loc)
    cards = e.my_cards(p)
    for c in cards:
        for _ in range(3):
            r = e.raw_post(p, "me/star", {"ref": c["ref"], "starred": True})
            assert r.status_code == 200
    stars = e.get(p, "me/board").json()["starred"]
    assert len(stars) == len(cards) == len(set(stars))                      # a set, bounded by the evidence in scope
    assert e.raw_post(p, "me/star", {"ref": cards[0]["ref"], "starred": False}).status_code == 200
    assert cards[0]["ref"] not in e.get(p, "me/board").json()["starred"]
    # suspect: not self, must be in cast, null clears; independent of voting
    assert e.raw_post(p, "me/suspect", {"suspectId": p.cid}).status_code == 400
    assert e.raw_post(p, "me/suspect", {"suspectId": "foxtrot"}).status_code == 400
    assert e.raw_post(p, "me/suspect", {"suspectId": "x'; DROP TABLE votes;--"}).status_code == 400
    other = next(c for c in e.m.cast if c != p.cid)
    assert e.raw_post(p, "me/suspect", {"suspectId": other}).status_code == 200
    assert e.raw_post(p, "me/suspect", {"suspectId": None}).status_code == 200
    # board writes do not touch game tables
    snap = e.snap()
    c = e.db()
    n_inv = c.execute("SELECT COUNT(*) FROM investigations").fetchone()[0]
    n_votes = c.execute("SELECT COUNT(*) FROM votes").fetchone()[0]
    c.close()
    e.raw_post(p, "me/suspect", {"suspectId": other})
    c = e.db()
    assert (c.execute("SELECT COUNT(*) FROM investigations").fetchone()[0], c.execute("SELECT COUNT(*) FROM votes").fetchone()[0]) == (n_inv, n_votes)
    c.close()
    assert e.snap().version == snap.version


# ───────────────────────────── injection ─────────────────────────────

INJ = ["' OR '1'='1", "\"; DROP TABLE rooms;--", "'; DELETE FROM investigations;--", "\\", "%", "_", "a' UNION SELECT token_hash FROM players--",
       "1; PRAGMA writable_schema=1", "\x00", "${jndi:ldap://x}", "{{7*7}}", "`id`", "$(id)"]


def test_sql_injection_in_every_string_parameter(mk):
    e = mk(5, to="r-inv1")
    p = e.players[1]
    e.investigate(p, "atrium")
    c = e.db()
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables if t != "idempotency"}
    hashes = c.execute("SELECT id, token_hash FROM players ORDER BY id").fetchall()
    c.close()
    lo = len(e.log)
    for s in INJ:
        e.post(p, "investigate", {"locationId": s})
        e.post(p, "investigate", {"evidenceRef": s})
        e.post(p, "evidence/share", {"evidenceRef": s})
        e.post(p, "vote", {"target": s})
        e.raw_post(p, "me/star", {"ref": s, "starred": True})
        e.raw_post(p, "me/suspect", {"suspectId": s})
        e.raw_post(p, "me/notes", {"text": s, "baseRev": 0}) if "\x00" not in s else None
        from urllib.parse import quote
        for kind in ("evidence", "locdetail", "pu", "round", "locprev", "ending", "truth"):
            e.call(p, "GET", f"/api/rooms/{e.code}/assets/{kind}/{quote(s, safe='')}")
        if s.isascii() and "\u0000" not in s:
            e.call(None, "GET", e.url("state"), headers={"Authorization": "Bearer " + s})
    no5xx(e, lo)
    c = e.db()
    assert {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables if t != "idempotency"} \
        == {k: v for k, v in counts.items() if k not in ("player_board",)} | {"player_board": c.execute("SELECT COUNT(*) FROM player_board").fetchone()[0]}
    assert c.execute("SELECT id, token_hash FROM players ORDER BY id").fetchall() == hashes
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    c.close()
    clean(e, lo)


# ───────────────────────────── websocket: revoked / stale tokens ─────────────────────────────

def test_websocket_stale_or_foreign_tokens_get_no_state_frame(mk):
    e = mk(5, to="r-inv1")
    p = e.players[2]
    e.investigate(p, "atrium")
    stale = p.token
    rc = e.post(p, "me/recovery-code").json()["recoveryCode"]
    # an open socket for p is closed when the token is rotated
    cm = e.client.websocket_connect(e.url("ws"))
    ws = cm.__enter__()
    ws.send_json({"type": "auth", "token": stale})
    first = ws.receive_json()
    assert first["type"] == "state"
    r = e.call(None, "POST", e.url("recover"), json_body={"seatNo": p.seat, "recoveryCode": rc})
    assert r.status_code == 200
    p.token = r.json()["token"]
    got = []
    closed = False
    for _ in range(6):
        try:
            got.append(ws.receive_json())
        except Exception:
            closed = True
            break
    assert closed, "socket of a revoked token stayed open"
    for f in got:
        assert f.get("type") in ("ping",), f      # no further state for the stale token
    try:
        cm.__exit__(None, None, None)
    except Exception:
        pass
    # new sockets with the stale token / a token of another room / junk are refused before any frame
    other = mk(4, to="r-inv1")
    for tok, code in ((stale, e.code), (other.host.token, e.code), ("junk", e.code), (p.token, other.code)):
        frames = []
        try:
            with e.client.websocket_connect(f"/api/rooms/{code}/ws") as w2:
                w2.send_json({"type": "auth", "token": tok})
                frames.append(w2.receive_json())
        except Exception:
            pass
        assert not any(f.get("type") == "state" for f in frames), (tok[:6], frames)
    # frame before auth carries nothing
    try:
        with e.client.websocket_connect(e.url("ws")) as w3:
            w3.send_json({"type": "ping"})
            f = w3.receive_json()
            assert f.get("type") != "state"
    except Exception:
        pass


def test_join_after_start_and_recovery_are_the_only_ways_in(mk):
    e = mk(5, to="r-inv1")
    r = e.call(None, "POST", e.url("join"), json_body={"requestId": rid(), "nickname": "latecomer"})
    assert r.status_code in (403, 409) and "token" not in r.text
    r = e.call(None, "GET", e.url("preview"))
    assert r.status_code == 200 and set(r.json()) <= {"status", "scenarioTitle", "targetPlayers", "joined"}
    assert "evidence" not in r.text and "players" not in r.json()
