"""Authorization matrix, mass assignment, error-body hygiene, 404-vs-401 uniformity."""
import json

import pytest

from .harness import P, rid

# method, tail, body, kind   (kind: any / host)
ROUTES = [
    ("GET", "state", None, "any"),
    ("GET", "me/role", None, "any"),
    ("POST", "ready", {"ready": True}, "any"),
    ("POST", "leave", {}, "any"),
    ("POST", "start", {}, "host"),
    ("POST", "transfer-host", {"toPlayerId": "x"}, "host"),
    ("POST", "me/recovery-code", {}, "any"),
    ("GET", "assets/evidence/ev-key-log", None, "any"),
    ("GET", "assets/evidence/ev-photo-shelf", None, "any"),
]


def _call(rc, g, method, tail, body, headers, code=None):
    url = f"/api/rooms/{code or g.code}/{tail}"
    b = None if body is None else {**body, "requestId": rid()}
    return rc.call(None, method, url, headers=headers, json_body=b)


def _sig(r):
    j = None
    try:
        j = r.json()
    except ValueError:
        pass
    return (r.status_code, json.dumps(j, sort_keys=True), r.headers.get("www-authenticate"),
            r.headers.get("content-type"), r.headers.get("cache-control"))


@pytest.fixture
def two(rc, mk):
    a = mk(5, start=True)
    b = mk(4, start=True)
    return a, b


def test_auth_failures_are_uniform_for_every_route(rc, two):
    a, b = two
    ghost = "ZZZZZZ"
    valid_other_room = b.host.token
    parts = a.host.token.split(".", 1)
    bad_headers = {
        "no token": {},
        "empty bearer": {"Authorization": "Bearer "},
        "bearer only": {"Authorization": "Bearer"},
        "basic": {"Authorization": "Basic " + a.host.token},
        "garbage": {"Authorization": "Bearer not-a-token"},
        "no dot": {"Authorization": "Bearer " + parts[0] + parts[1]},
        "wrong secret": {"Authorization": "Bearer " + parts[0] + "." + parts[1][::-1]},
        "truncated": {"Authorization": "Bearer " + a.host.token[:-3]},
        "other room token": {"Authorization": "Bearer " + valid_other_room},
        "huge": {"Authorization": "Bearer " + "A" * 5000},
        "sql": {"Authorization": "Bearer ' OR 1=1 --." + "A" * 40},
        "two tokens": {"Authorization": f"Bearer {a.host.token} {a.host.token}"},
    }
    for method, tail, body, _ in ROUTES:
        sigs = {}
        for name, h in bad_headers.items():
            r = _call(rc, a, method, tail, body, h)
            assert r.status_code == 401, (method, tail, name, r.status_code, r.text)
            sigs[name] = _sig(r)
        # nonexistent room + a structurally valid token must be indistinguishable
        ghost_sig = _sig(_call(rc, a, method, tail, body, a.host.h, code=ghost))
        assert ghost_sig[0] == 401
        sigs["ghost room"] = ghost_sig
        assert len(set(sigs.values())) == 1, (method, tail, sigs)


def test_room_token_is_scoped_to_its_own_room(rc, two):
    a, b = two
    for method, tail, body, _ in ROUTES:
        r = _call(rc, b, method, tail, body, a.host.h)          # token of room A against room B
        assert r.status_code == 401


def test_non_host_cannot_use_host_routes_and_nothing_changes(rc, mk):
    g = mk(5)
    p = g.players[1]
    for p2 in g.players:
        g.post(p2, "ready", {"ready": True})
    r = g.post(p, "start")
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_host"
    r = g.post(p, "transfer-host", {"toPlayerId": p.id})
    assert r.status_code == 403
    r = g.post(p, "transfer-host", {"toPlayerId": g.host.id})
    assert r.status_code == 403
    s = g.get(g.host, "state").json()
    assert s["room"]["status"] == "LOBBY" and s["you"]["isHost"] is True
    assert [q["isHost"] for q in s["players"]].count(True) == 1


def test_host_has_no_extra_read_access(rc, mk, reg):
    g = mk(5, start=True)
    host_role = g.get(g.host, "me/role").json()
    assert host_role["character"]["id"] == g.host.cid
    for p in g.players[1:]:
        other = g.get(p, "me/role").json()
        assert other["character"]["id"] == p.cid != g.host.cid
    # the host's state differs from a non-host's state only by the viewer-specific `you` block
    sh = g.get(g.host, "state").json()
    sp = g.get(g.players[1], "state").json()
    for s in (sh, sp):
        s.pop("serverTime", None)
    assert sh["players"] == sp["players"] and sh["room"] == sp["room"] and sh.get("phase") == sp.get("phase")
    # no route exposes someone else's data by id
    for p in g.players[1:]:
        for tail in (f"players/{p.id}/role", f"players/{p.id}", f"me/role?playerId={p.id}", f"role/{p.id}",
                     f"players/{p.id}/state"):
            r = g.get(g.host, tail)
            assert r.status_code in (404, 405) or tail.startswith("me/role"), (tail, r.status_code)
            if tail.startswith("me/role"):
                assert r.json()["character"]["id"] == g.host.cid


def test_other_player_token_only_ever_returns_own_data(rc, mk):
    g = mk(5, start=True)
    for p in g.players:
        assert g.get(p, "state").json()["you"]["playerId"] == p.id
        assert g.get(p, "me/role").json()["character"]["id"] == p.cid
        r = g.post(p, "ready", {"ready": True}, request_id=rid())
        assert r.status_code == 409          # lobby only
        assert r.json()["error"]["code"] == "not_in_lobby"


MASS = [
    ("POST", "/api/rooms", {"scenarioId": "ep00-lost-trophy", "players": 5, "nickname": "n", "isHost": True}),
    ("POST", "/api/rooms", {"scenarioId": "ep00-lost-trophy", "players": 5, "nickname": "n", "token": "x"}),
    ("POST", "/api/rooms/{c}/join", {"nickname": "m", "isHost": True}),
    ("POST", "/api/rooms/{c}/join", {"nickname": "m", "seatNo": 1, "ready": True, "characterId": "runnerup"}),
    ("POST", "/api/rooms/{c}/join", {"nickname": "m", "playerId": "{h}"}),
    ("POST", "/api/rooms/{c}/ready", {"ready": True, "playerId": "{h}"}),
    ("POST", "/api/rooms/{c}/ready", {"ready": True, "isHost": True}),
    ("POST", "/api/rooms/{c}/start", {"force": True}),
    ("POST", "/api/rooms/{c}/leave", {"kicked": False}),
    ("POST", "/api/rooms/{c}/transfer-host", {"toPlayerId": "{h}", "force": True}),
    ("POST", "/api/rooms/{c}/me/recovery-code", {"seatNo": 1}),
    ("POST", "/api/rooms/{c}/recover", {"seatNo": 1, "recoveryCode": "AAAA-AAAA", "token": "t"}),
]


def test_unknown_json_fields_are_rejected_everywhere(rc, mk):
    g = mk(5)
    other = g.players[1]
    for method, url, body in MASS:
        url = url.format(c=g.code)
        body = json.loads(json.dumps(body).replace("{h}", g.host.id))
        body = {**body, "requestId": rid()} if "recover\"" not in url and not url.endswith("/recover") else body
        r = rc.call(other, method, url, json_body=body)
        assert r.status_code in (422, 401), (url, body, r.status_code, r.text)
    # state unchanged: still a plain lobby, one host, nobody ready, no extra seats
    s = g.get(other, "state").json()
    assert s["room"]["status"] == "LOBBY" and not any(q["ready"] for q in s["players"])
    assert [q["isHost"] for q in s["players"]].count(True) == 1 and len(s["players"]) == 5


@pytest.mark.parametrize("body", [
    {"ready": "true"}, {"ready": 1}, {"ready": None}, {"ready": [True]}, {},
])
def test_type_confusion_rejected(rc, mk, body):
    g = mk(5)
    r = g.post(g.players[1], "ready", body)
    assert r.status_code == 422


def test_type_confusion_on_create_and_recover(rc):
    base = {"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 5, "nickname": "n"}
    for patch in ({"players": True}, {"players": "5"}, {"players": 5.0}, {"players": 5.5}, {"nickname": 5},
                  {"nickname": None}, {"scenarioId": ["ep00-lost-trophy"]}, {"requestId": "not-a-uuid"},
                  {"requestId": 12345}, {"requestId": "../../etc/passwd"}):
        r = rc.post(None, "/api/rooms", {**base, **patch})
        assert r.status_code in (400, 422), (patch, r.status_code)
    for body in ({"seatNo": True, "recoveryCode": "AAAA-AAAA"}, {"seatNo": "1", "recoveryCode": "AAAA-AAAA"},
                 {"seatNo": 1, "recoveryCode": 5}, {"seatNo": 1}, {"recoveryCode": "AAAA-AAAA"}):
        assert rc.post(None, "/api/rooms/ABCDEF/recover", body).status_code == 422
    # non-object / junk JSON
    for raw in (b"[]", b"null", b"\"x\"", b"{", b"\xff\xfe", b"{\"requestId\": NaN}", b""):
        r = rc.call(None, "POST", "/api/rooms", raw=raw, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, (raw, r.status_code)


def test_validation_and_error_bodies_never_echo_input(rc, mk, reg):
    g = mk(5)
    p = g.players[1]
    probe = "SENTINEL_echo_probe_ZZZ"
    secret_like = p.token
    cases = [
        rc.post(p, g.url("ready"), {"requestId": rid(), "ready": probe, probe: probe}),
        rc.post(p, g.url("transfer-host"), {"requestId": rid(), "toPlayerId": probe}),
        rc.post(None, "/api/rooms", {"requestId": probe, "scenarioId": probe, "players": probe, "nickname": probe}),
        rc.post(None, g.url("join"), {"requestId": rid(), "nickname": "\x00" + probe}),
        rc.post(None, g.url("recover"), {"seatNo": probe, "recoveryCode": probe}),
        rc.post(None, g.url("recover"), {"seatNo": 1, "recoveryCode": probe}),
        rc.get(None, g.url("state"), headers={"Authorization": f"Bearer {probe}"}),
        rc.get(p, f"/api/rooms/{probe}/state"),
        rc.get(p, f"/api/rooms/{probe}/preview"),
        rc.post(None, f"/api/rooms/{probe}/join", {"requestId": rid(), "nickname": probe}),
        rc.get(p, g.url(f"assets/evidence/{probe}")),
        rc.call(p, "PUT", g.url("state")),
        rc.call(p, "DELETE", g.url("ready")),
        rc.get(None, f"/api/{probe}"),
    ]
    for r in cases:
        blob = r.text + json.dumps(dict(r.headers))
        assert probe not in blob, (r.request.url, blob)
        assert p.token not in blob and p.token.split(".")[1] not in blob
        assert "set-cookie" not in {k.lower() for k in r.headers}
        assert "Traceback" not in blob and "sqlite" not in blob.lower() and "File \"" not in blob
        if r.status_code >= 400:
            j = r.json()
            assert set(j) == {"error"} and set(j["error"]) == {"code", "message"}
    assert secret_like  # silence linters


def test_error_status_codes_do_not_reveal_more_than_contract(rc, mk):
    """Room existence is observable only through preview/join (contract) — never via authed routes or recover."""
    g = mk(5)
    anon = None
    # recover: nonexistent room, bad seat, wrong code, malformed -> identical
    sigs = set()
    for code, body in (("ZZZZZZ", {"seatNo": 1, "recoveryCode": "AAAA-AAAA"}),
                       (g.code, {"seatNo": 1, "recoveryCode": "AAAA-AAAA"}),
                       (g.code, {"seatNo": 6, "recoveryCode": "AAAA-AAAA"}),
                       (g.code, {"seatNo": -4, "recoveryCode": "AAAA-AAAA"}),
                       (g.code, {"seatNo": 1, "recoveryCode": "bad"}),
                       (g.code, {"seatNo": 10**12, "recoveryCode": "AAAA-AAAA"}),
                       (g.code.lower(), {"seatNo": 2, "recoveryCode": "BBBB-BBBB"})):
        r = rc.post(anon, f"/api/rooms/{code}/recover", body)
        sigs.add((r.status_code, json.dumps(r.json(), sort_keys=True), "retry-after" in r.headers))
    assert len(sigs) == 1, sigs
    (status, body, retry), = sigs
    assert status == 400 and "invalid_recovery" in body and not retry
