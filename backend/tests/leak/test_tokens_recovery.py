"""Token / recovery / idempotency / throttle / CORS attacks."""
import base64
import hashlib
import hmac
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.security import recovery, tokens

from .harness import SERVER_SECRET, P, rid


def _issue(g, p):
    r = g.post(p, "me/recovery-code")
    assert r.status_code == 200, r.text
    return r.json()["recoveryCode"]


def _recover(rc, g, seat, code, headers=None):
    return rc.call(None, "POST", g.url("recover"), json_body={"seatNo": seat, "recoveryCode": code}, headers=headers or {})


# ───────────── a requestId alone never authenticates ─────────────

def test_request_id_alone_cannot_authenticate_or_be_turned_into_token(rc, client):
    r_id = rid()
    r = client.post("/api/rooms", json={"requestId": r_id, "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "방장"})
    j = r.json()
    code, pid, real = j["roomCode"], j["playerId"], j["token"]
    secret_real = real.split(".", 1)[1]
    guesses = set()
    for s in (r_id, r_id.replace("-", ""), hashlib.sha256(r_id.encode()).hexdigest(),
              base64.urlsafe_b64encode(hashlib.sha256(r_id.encode()).digest()).rstrip(b"=").decode(),
              base64.urlsafe_b64encode(hmac.new(b"", f"tok|{r_id}|{pid}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode(),
              tokens.derive_token(b"test", r_id, pid)[0].split(".")[1],
              tokens.derive_token(b"secret", r_id, pid)[0].split(".")[1],
              tokens.derive_token(b"changeme", r_id, pid)[0].split(".")[1],
              (r_id * 3).replace("-", "")[:43], pid * 3):
        guesses.add(s)
    guesses.discard(secret_real)
    for s in guesses:
        for t in (f"{pid}.{s}", f"{pid}.{s}"[:100], s):
            rr = client.get(f"/api/rooms/{code}/state", headers={"Authorization": f"Bearer {t}"})
            assert rr.status_code == 401, t
    # the unauthenticated attacker also cannot learn pid from anything public (preview carries no ids)
    pv = client.get(f"/api/rooms/{code}/preview").text
    assert pid not in pv


def test_cross_room_and_cross_player_request_id_reuse_cannot_read_cached_results(rc, mk, client):
    a, b = mk(5, fill=False), mk(5, fill=False)
    shared = rid()
    # join with the same requestId + nickname in two different rooms: two different identities, tokens, nothing cached shared
    ra = rc.post(None, a.url("join"), {"requestId": shared, "nickname": "same"})
    rb = rc.post(None, b.url("join"), {"requestId": shared, "nickname": "same"})
    assert ra.status_code == rb.status_code == 201
    assert ra.json()["token"] != rb.json()["token"] and ra.json()["playerId"] != rb.json()["playerId"]
    assert client.get(b.url("state"), headers={"Authorization": f"Bearer {ra.json()['token']}"}).status_code == 401
    # same requestId + different body in same room -> conflict, no token disclosure
    rr = rc.post(None, a.url("join"), {"requestId": shared, "nickname": "other"})
    assert rr.status_code == 409 and "token" not in rr.text
    # player-scoped actions: p2 reusing p1's requestId executes as p2 (own state), never p1's cached result
    p1 = a.players[0]
    p2 = a.join("second")
    rq = rid()
    r1 = a.post(p1, "ready", {"ready": True}, request_id=rq)
    r2 = a.post(p2, "ready", {"ready": True}, request_id=rq)
    assert r1.status_code == r2.status_code == 200 and r2.json()["duplicate"] is False
    assert r2.json()["state"]["you"]["playerId"] == p2.id
    # replaying p1's request id with p1's token returns p1's view only
    r3 = a.post(p1, "ready", {"ready": True}, request_id=rq)
    assert r3.json()["duplicate"] is True and r3.json()["state"]["you"]["playerId"] == p1.id
    # without a valid token a replay is 401
    assert rc.call(None, "POST", a.url("ready"), json_body={"requestId": rq, "ready": True}).status_code == 401
    # recovery-code replay never re-reveals the code
    rq2 = rid()
    first = a.post(p1, "me/recovery-code", request_id=rq2).json()
    again = a.post(p1, "me/recovery-code", request_id=rq2).json()
    assert "recoveryCode" in first and "recoveryCode" not in again and again["duplicate"] is True


def test_create_room_replay_returns_same_token_only_for_same_request_body(rc, client):
    """Documents the by-design replay path: whoever holds (requestId + exact body) gets the token back.
    Different body -> 409 without token."""
    r_id = rid()
    body = {"requestId": r_id, "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "방장"}
    first = client.post("/api/rooms", json=body)
    again = client.post("/api/rooms", json=body)
    assert first.json()["token"] == again.json()["token"] and again.status_code == 200
    diff = client.post("/api/rooms", json={**body, "nickname": "다른"})
    assert diff.status_code == 409 and "token" not in diff.text and "roomCode" not in diff.text


# ───────────── recovery ─────────────

def test_recovery_code_stored_only_as_hmac_and_single_use(rc, mk, db_path, clock):
    g = mk(5, start=True)
    p = g.players[1]
    code = _issue(g, p)
    norm = recovery.normalize(code)
    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT room_id, recovery_code_hash, recovery_expires_at FROM players WHERE id = ?", (p.id,)).fetchone()
    room_id, stored, exp = row
    assert stored == recovery.hash_code(SERVER_SECRET, room_id, p.id, norm)
    for weak in (hashlib.sha256(norm.encode()).hexdigest(), hashlib.sha256(code.encode()).hexdigest(), norm, code):
        assert stored != weak
    # a different SERVER_SECRET gives a different digest (it is keyed)
    assert stored != recovery.hash_code(b"other", room_id, p.id, norm)
    assert norm not in stored and exp == clock.now_ms() + 6 * 3600 * 1000
    conn.close()
    old = p.token
    r = _recover(rc, g, p.seat, code.lower().replace("-", " "))          # normalisation
    assert r.status_code == 200
    new = r.json()["token"]
    assert new != old and r.json()["playerId"] == p.id
    # old token is dead everywhere, new one works
    assert rc.get(P(p.id, old, p.seat, p.nick), g.url("state")).status_code == 401
    assert rc.get(P(p.id, old, p.seat, p.nick), g.url("me/role")).status_code == 401
    assert rc.get(P(p.id, new, p.seat, p.nick), g.url("state")).status_code == 200
    # Phase 3 §5.3: within 120 s the same code replays the SAME token (lost-response retry); afterwards it fails identically
    replay = _recover(rc, g, p.seat, code)
    assert replay.status_code == 200 and replay.json()["token"] == new
    clock.advance(121_000)
    again = _recover(rc, g, p.seat, code)
    assert again.status_code == 400 and again.json()["error"]["code"] == "invalid_recovery"
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT recovery_code_hash, recovery_expires_at FROM players WHERE id=?", (p.id,)).fetchone() == (None, None)
    conn.close()


def test_recovery_code_expiry_and_reissue_invalidates_previous(rc, mk, clock):
    g = mk(5, start=True)
    p = g.players[2]
    c1 = _issue(g, p)
    c2 = _issue(g, p)
    assert c1 != c2
    assert _recover(rc, g, p.seat, c1).status_code == 400
    clock.advance(6 * 3600 * 1000 + 1)
    assert _recover(rc, g, p.seat, c2).status_code == 400
    c3 = _issue(g, p)
    assert _recover(rc, g, p.seat, c3).status_code == 200


def test_recovery_failures_are_uniform_and_do_not_depend_on_seat_or_room(rc, mk, clock):
    g = mk(5, start=True)
    h = g.host
    code = _issue(g, g.players[1])
    used = _issue(g, g.players[2])
    assert _recover(rc, g, g.players[2].seat, used).status_code == 200
    expired = _issue(g, g.players[3])
    clock.advance(7 * 3600 * 1000)
    cases = [
        (g.code, g.players[1].seat, "AAAA-AAAA"),          # wrong code, valid seat
        (g.code, 6, "AAAA-AAAA"),                           # empty seat
        (g.code, g.players[2].seat, used),                  # used code
        (g.code, g.players[3].seat, expired),               # expired
        (g.code, g.players[1].seat, code),                  # right code but expired by now
        (g.code, g.players[1].seat, "x"),                   # malformed
        ("QQQQQQ", 1, "AAAA-AAAA"),                         # no such room
        (g.code, 0, "AAAA-AAAA"),
    ]
    sigs = set()
    for room, seat, c in cases:
        r = rc.call(None, "POST", f"/api/rooms/{room}/recover", json_body={"seatNo": seat, "recoveryCode": c})
        assert r.status_code == 400, (room, seat, c, r.status_code)
        sigs.add((r.text, tuple(sorted((k, v) for k, v in r.headers.items() if k in ("content-type", "content-length")))))
    assert len(sigs) == 1, sigs


def test_host_and_others_cannot_issue_or_read_someone_elses_code(rc, mk, db_path):
    g = mk(5, start=True)
    victim = g.players[2]
    code = _issue(g, victim)
    conn = sqlite3.connect(db_path)
    before = conn.execute("SELECT recovery_code_hash FROM players WHERE id=?", (victim.id,)).fetchone()[0]
    _issue(g, g.host)                                        # host issues for self
    _issue(g, g.players[1])
    after = conn.execute("SELECT recovery_code_hash FROM players WHERE id=?", (victim.id,)).fetchone()[0]
    assert before == after
    for p in g.players:     # no GET of codes, no per-player routes
        for tail in (f"players/{victim.id}/recovery-code", "me/recovery-code", f"recovery-code/{victim.seat}"):
            assert g.get(p, tail).status_code in (404, 405)
    # state never carries a recovery field
    for p in g.players:
        assert "recover" not in json.dumps(g.get(p, "state").json()).lower()
    assert _recover(rc, g, victim.seat, code).status_code == 200
    conn.close()


def test_recovery_by_host_seat_keeps_seat_authority_only(rc, mk):
    g = mk(5, start=True)
    code = _issue(g, g.players[1])
    r = _recover(rc, g, g.players[1].seat, code).json()
    s = rc.get(P(r["playerId"], r["token"], 2, "x"), g.url("state")).json()
    assert s["you"]["playerId"] == g.players[1].id and s["you"]["isHost"] is False


# ───────────── throttle / X-Forwarded-For ─────────────

def _hammer(rc, g, n, seat=2, xff=None, rotate=False):
    last = None
    for i in range(n):
        h = {}
        if xff:
            h["X-Forwarded-For"] = f"10.9.{i // 250}.{i % 250}" if rotate else xff
        last = _recover(rc, g, seat, "AAAA-AAAA", headers=h)
    return last


def test_throttle_cannot_lock_victim_on_other_ip(make_app, rc):
    app = make_app(trusted_proxy=True)
    with TestClient(app) as c:
        from .harness import Rec_Client
        rcc = Rec_Client(c)
        from .conftest import new_game
        g = new_game(rcc, 5, start=True)
        victim = g.players[1]
        code = _issue(g, victim)
        last = _hammer(rcc, g, 60, seat=victim.seat, xff="203.0.113.7")
        assert last.status_code == 429 and int(last.headers["retry-after"]) >= 1
        # attacker is throttled even with the *correct* code, from the same IP ...
        assert _recover(rcc, g, victim.seat, code, headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 429
        # ... but the legitimate owner on another IP is unaffected, and nothing was locked
        ok = _recover(rcc, g, victim.seat, code, headers={"X-Forwarded-For": "198.51.100.9"})
        assert ok.status_code == 200
        # per-seat lock never applies to other seats / other IPs
        other_code = _issue(g, g.players[2])
        assert _recover(rcc, g, g.players[2].seat, other_code, headers={"X-Forwarded-For": "198.51.100.10"}).status_code == 200
        # attacker IP is also blocked from lookups (join of nonexistent rooms etc.) but nobody else is
        assert rcc.get(None, f"/api/rooms/{g.code}/preview", headers={"X-Forwarded-For": "198.51.100.11"}).status_code == 200


def test_xff_ignored_unless_trusted_proxy(rc, mk):
    g = mk(5, start=True)
    victim = g.players[1]
    code = _issue(g, victim)
    last = _hammer(rc, g, 60, seat=victim.seat, xff="1.1.1.1")                  # TRUSTED_PROXY=0 (default)
    assert last.status_code == 429
    # spoofing a different XFF per request does not give a fresh budget
    for i in range(5):
        r = _recover(rc, g, victim.seat, "AAAA-AAAA", headers={"X-Forwarded-For": f"9.9.9.{i}"})
        assert r.status_code == 429, "X-Forwarded-For was honoured although TRUSTED_PROXY=0"
    # and spoofing the *victim's* address cannot make the victim throttled: the key is the socket peer only
    assert _recover(rc, g, victim.seat, code, headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 429  # same peer as attacker


def _fresh_trusted(make_app):
    from .harness import Rec_Client
    from .conftest import new_game
    app = make_app(trusted_proxy=True)
    c = TestClient(app)
    c.__enter__()
    rcc = Rec_Client(c)
    return c, rcc, new_game(rcc, 5, start=True)


def test_trusted_proxy_uses_rightmost_xff_hop(make_app):
    """A proxy APPENDS the real client address. Spoofed leading values must not change the throttle key."""
    c, rcc, g = _fresh_trusted(make_app)
    try:
        real = "203.0.113.7"
        for i in range(40):                       # attacker rotates the forged leading values; proxy appends the real peer
            _recover(rcc, g, 2, "AAAA-AAAA", headers={"X-Forwarded-For": f"10.{i}.0.1, 172.16.{i}.9, {real}"})
        r = _recover(rcc, g, 2, "AAAA-AAAA", headers={"X-Forwarded-For": f"1.2.3.4, {real}"})
        assert r.status_code == 429
        # a different real client (different rightmost hop) is unaffected even if it forges the attacker's address first
        r = _recover(rcc, g, 2, "AAAA-AAAA", headers={"X-Forwarded-For": f"{real}, 198.51.100.9"})
        assert r.status_code == 400
    finally:
        c.__exit__(None, None, None)


def test_xff_rotation_without_trusted_proxy_is_ignored(make_app):
    """TRUSTED_PROXY=0 (default): the header is ignored entirely, so rotating it gives no fresh budget."""
    from .harness import Rec_Client
    from .conftest import new_game
    with TestClient(make_app()) as c:
        rcc = Rec_Client(c)
        g = new_game(rcc, 5, start=True)
        last = _hammer(rcc, g, 120, seat=2, xff="x", rotate=True)
        assert last.status_code == 429


def test_residual_xff_risk_note(make_settings):
    """RESIDUAL RISK (documented, not testable in-process): with TRUSTED_PROXY=1 the rightmost value is trusted blindly.
    If the deployment's proxy neither appends nor overwrites X-Forwarded-For (or the app is reachable directly),
    the client controls the throttle key and every per-IP limit (recover, lookup, create) can be bypassed.
    Run TRUSTED_PROXY=1 only behind a proxy that always appends, and never expose the app port directly."""
    assert make_settings().trusted_proxy is False  # the unsafe mode must stay opt-in


# ───────────── CORS ─────────────

def test_cors_only_configured_origins_no_credentials(make_app):
    app = make_app(cors_origins=["http://allowed.example"])
    with TestClient(app) as c:
        pre = {"Origin": "http://allowed.example", "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "authorization,content-type"}
        r = c.options("/api/rooms", headers=pre)
        assert r.headers.get("access-control-allow-origin") == "http://allowed.example"
        assert "access-control-allow-credentials" not in r.headers
        assert r.headers.get("access-control-allow-origin") != "*"
        for evil in ("http://evil.example", "null", "http://allowed.example.evil.com", "https://allowed.example",
                     "http://allowed.example:8080", "http://ALLOWED.example.attacker.io"):
            r = c.options("/api/rooms", headers={**pre, "Origin": evil})
            assert "access-control-allow-origin" not in r.headers, evil
            g = c.get("/api/health", headers={"Origin": evil})
            assert "access-control-allow-origin" not in g.headers, evil
        r = c.get("/api/health", headers={"Origin": "http://allowed.example"})
        assert r.headers.get("access-control-allow-origin") == "http://allowed.example"
        assert "access-control-allow-credentials" not in r.headers
        meths = c.options("/api/rooms", headers=pre).headers.get("access-control-allow-methods", "")
        assert "DELETE" not in meths and "PUT" not in meths and "*" not in meths


def test_cors_default_is_public_base_url_only(client):
    r = client.get("/api/health", headers={"Origin": "http://test.local"})
    assert r.headers.get("access-control-allow-origin") == "http://test.local"
    assert "access-control-allow-origin" not in client.get("/api/health", headers={"Origin": "http://localhost:5173"}).headers


def test_cors_env_parsing_never_yields_wildcard_by_default():
    from app.settings import Settings
    s = Settings.from_env({"SERVER_SECRET": "x" * 32})
    assert s.cors_origins == [s.public_base_url] and "*" not in s.cors_origins


# ───────────── WebSocket auth / revocation ─────────────

import concurrent.futures as cf


def _recv(ws, timeout=5.0):
    with cf.ThreadPoolExecutor(1) as ex:
        fut = ex.submit(ws.receive)
        try:
            return fut.result(timeout=timeout)
        except cf.TimeoutError:
            raise AssertionError("no WS message within timeout")


def _ws_close_code(client, code, first, origin=None):
    from starlette.websockets import WebSocketDisconnect
    hdrs = {"Origin": origin} if origin else {}
    with client.websocket_connect(f"/api/rooms/{code}/ws", headers=hdrs) as ws:
        if first is not None:
            if isinstance(first, bytes):
                ws.send_bytes(first)
            else:
                ws.send_text(first)
        m = _recv(ws)
        assert m["type"] == "websocket.close", m
        return m["code"]


def test_ws_rejects_bad_auth_uniformly(client, mk):
    a, b = mk(5), mk(4)
    good = json.dumps({"type": "auth", "token": a.host.token})
    cases = {
        "garbage": "not json", "wrong type": json.dumps({"type": "hello", "token": a.host.token}),
        "no token": json.dumps({"type": "auth"}), "int token": json.dumps({"type": "auth", "token": 5}),
        "other room": json.dumps({"type": "auth", "token": b.host.token}),
        "list": "[1,2]", "bytes": b'{"type":"auth"}', "huge": json.dumps({"type": "auth", "token": "A" * 20000}),
        "query token only": None,
    }
    codes = {k: _ws_close_code(client, a.code, v) for k, v in cases.items() if v is not None}
    assert set(codes.values()) == {4401}, codes
    # nonexistent room indistinguishable from bad token
    assert _ws_close_code(client, "QQQQQQ", good) == 4401
    # token in the query string is never accepted
    from starlette.websockets import WebSocketDisconnect
    with client.websocket_connect(f"/api/rooms/{a.code}/ws?token={a.host.token}") as ws:
        ws.send_text("{}")
        assert _recv(ws)["code"] == 4401


def test_ws_old_token_closed_after_recovery_and_gets_no_frames(client, rc, mk):
    g = mk(5, start=True)
    p = g.players[1]
    code = _issue(g, p)
    with client.websocket_connect(f"/api/rooms/{g.code}/ws") as ws:
        ws.send_json({"type": "auth", "token": p.token})
        first = _recv(ws)
        assert first["type"] == "websocket.send" and json.loads(first["text"])["type"] == "state"
        assert _recover(rc, g, p.seat, code).status_code == 200
        got_close = None
        for _ in range(10):
            m = _recv(ws)
            if m["type"] == "websocket.close":
                got_close = m["code"]
                break
            # any frame arriving after revocation would still be this player's own state; must stop quickly
        assert got_close == 4001
    # reconnecting with the revoked token fails
    assert _ws_close_code(client, g.code, json.dumps({"type": "auth", "token": p.token})) == 4401


def test_ws_origin_is_not_checked_but_auth_is_header_free(client, mk):
    """NOTE: the WS accepts any Origin. Because auth is a first-message token (no cookies / ambient credentials),
    cross-site WebSocket hijacking cannot authenticate; this test pins that an evil-origin socket without the token gets nothing."""
    g = mk(5, start=True)
    assert _ws_close_code(client, g.code, json.dumps({"type": "auth", "token": "x" * 40}), origin="http://evil.example") == 4401
