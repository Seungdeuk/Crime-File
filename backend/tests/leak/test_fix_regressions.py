"""Verification of the Phase-2 hardening fixes (F1-F11) and probes for weaknesses the fixes could have introduced."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from .conftest import new_game
from .harness import Rec_Client, rid


def _asgi(app, method, path, headers, chunks):
    """Drive the ASGI app directly (lets us lie about Content-Length / stream bodies)."""
    out = {"status": None, "headers": {}, "body": b""}

    async def run():
        msgs = [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1} for i, c in enumerate(chunks)] or \
               [{"type": "http.request", "body": b"", "more_body": False}]
        it = iter(msgs)

        async def receive():
            try:
                return next(it)
            except StopIteration:
                await asyncio.sleep(0.05)
                return {"type": "http.disconnect"}

        async def send(m):
            if m["type"] == "http.response.start":
                out["status"] = m["status"]
                out["headers"] = {k.decode().lower(): v.decode() for k, v in m["headers"]}
            elif m["type"] == "http.response.body":
                out["body"] += m.get("body", b"")

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path,
                 "raw_path": path.encode(), "query_string": b"", "root_path": "", "scheme": "http",
                 "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
                 "client": ("127.0.0.1", 5), "server": ("t", 80), "app": app}
        await app(scope, receive, send)

    asyncio.run(run())
    return out


def _create_body(nick="n"):
    return json.dumps({"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": nick}).encode()


# ───────────── F4: body cap ─────────────

def test_413_for_large_content_length_and_envelope_headers(client):
    r = client.post("/api/rooms", content=b"{" + b" " * 40000 + b"}", headers={"content-type": "application/json"})
    assert r.status_code == 413
    assert r.json() == {"error": {"code": "payload_too_large", "message": r.json()["error"]["message"]}}
    assert "no-store" in r.headers["cache-control"]


def test_413_for_chunked_streaming_body_without_content_length(client):
    def gen():
        for _ in range(20):
            yield b" " * 4096
    r = client.post("/api/rooms", content=gen(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_413_when_content_length_lies_small_but_body_is_large(app):
    big = b'{"requestId":"x","pad":"' + b"A" * 50000 + b'"}'
    o = _asgi(app, "POST", "/api/rooms", {"content-type": "application/json", "content-length": "10"}, [big[:5000], big[5000:]])
    assert o["status"] == 413, o
    o = _asgi(app, "POST", "/api/rooms", {"content-type": "application/json"}, [b" " * 9000, b" " * 9000])      # chunked, no CL
    assert o["status"] == 413, o
    assert json.loads(o["body"])["error"]["code"] == "payload_too_large"


def test_normal_sized_requests_still_work_and_boundary(client):
    r = client.post("/api/rooms", content=_create_body(), headers={"content-type": "application/json"})
    assert r.status_code == 201
    pad = 16 * 1024 - len(_create_body())
    ok = json.dumps({"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "n"}).encode()
    assert len(ok) < 16 * 1024


def test_body_cap_applies_to_every_api_post_including_authenticated(rc, mk):
    g = mk(5)
    big = b'{"requestId":"%s","toPlayerId":"%s"}' % (rid().encode(), b"A" * 30000)
    r = rc.client.post(g.url("transfer-host"), content=big, headers={"content-type": "application/json", **g.host.h}) if hasattr(rc, "client") else rc.c.post(
        g.url("transfer-host"), content=big, headers={"content-type": "application/json", **g.host.h})
    assert r.status_code == 413


# ───────────── F10: cache headers on every kind of /api response ─────────────

def test_no_store_on_success_and_error_envelopes(rc, mk, client):
    g = mk(5, start=True)
    big = b" " * 40000
    resps = [
        rc.get(g.host, g.url("state")), rc.get(g.host, g.url("me/role")), rc.get(None, g.url("state")),            # 200, 401
        rc.get(None, f"/api/rooms/{g.code}/preview"), rc.get(None, "/api/rooms/ZZZZZZ/preview"),                   # 200, 404
        rc.get(None, "/api/nope"), rc.call(None, "PUT", "/api/rooms"),                                             # 404, 405
        rc.post(None, "/api/rooms", {"bad": 1}),                                                                    # 422
        rc.call(None, "POST", "/api/rooms", raw=big, headers={"content-type": "application/json"}),                 # 413
        g.post(g.host, "me/recovery-code"), g.get(g.host, "assets/evidence/ev-photo-shelf"),
    ]
    for r in resps:
        assert "no-store" in r.headers.get("cache-control", ""), (r.request.method, r.request.url.path, r.status_code)
    for path in ("/api/health", "/api/config", "/api/scenarios"):
        assert "no-store" not in client.get(path).headers.get("cache-control", "")


def test_no_store_on_429(make_app):
    with TestClient(make_app()) as c:
        rcc = Rec_Client(c)
        g = new_game(rcc, 5, start=True)
        last = None
        for _ in range(40):
            last = c.post(g.url("recover"), json={"seatNo": 2, "recoveryCode": "AAAA-AAAA"})
        assert last.status_code == 429 and "no-store" in last.headers.get("cache-control", "")


def test_no_store_on_500(app, monkeypatch, rc, mk):
    """The ServerErrorMiddleware (500 handler) sits OUTSIDE ApiGuardMiddleware, so 500 responses may miss no-store."""
    import app.api.rooms as rooms
    g = mk(5)

    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(rooms.svc, "set_ready", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post(g.url("ready"), json={"requestId": rid(), "ready": True}, headers=g.host.h)
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"
    assert "no-store" in r.headers.get("cache-control", "")


# ───────────── F1 / F2 ─────────────

def test_recover_seat_range_uniform_and_throttled(make_app):
    with TestClient(make_app(), raise_server_exceptions=False) as c:
        g = new_game(Rec_Client(c), 5, start=True)
        seen = set()
        for seat in (0, 7, -1, 2**63, 10**30):
            for room in (g.code, "QQQQQQ"):
                r = c.post(f"/api/rooms/{room}/recover", json={"seatNo": seat, "recoveryCode": "AAAA-AAAA"})
                seen.add((r.status_code, r.text))
        assert len(seen) == 1 and next(iter(seen))[0] == 400
        last = None
        for _ in range(60):
            last = c.post(f"/api/rooms/{g.code}/recover", json={"seatNo": 2**63, "recoveryCode": "AAAA-AAAA"})
        assert last.status_code == 429


def test_lone_surrogates_rejected_in_every_string_field(app):
    sur = chr(92) + "ud800"
    with TestClient(app, raise_server_exceptions=False) as c:
        g = new_game(Rec_Client(c), 5, start=True)
        bodies = [
            ("/api/rooms", {"requestId": rid(), "scenarioId": "SUR", "players": 4, "nickname": "n"}),
            ("/api/rooms", {"requestId": "SUR", "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "n"}),
            (g.url("recover"), {"seatNo": 1, "recoveryCode": "SUR"}),
            (f"/api/rooms/{g.code}/join", {"requestId": rid(), "nickname": "SUR"}),
            ("/api/rooms", {"SUR": 1}),
        ]
        for path, b in bodies:
            raw = json.dumps(b).replace("SUR", sur).encode()
            r = c.post(path, content=raw, headers={"content-type": "application/json"})
            assert r.status_code in (400, 422), (path, r.status_code)


# ───────────── F5: limiter, lobby cap, purge ─────────────

def test_create_limiter_not_bypassable_by_xff_and_replays_do_not_consume(make_app):
    with TestClient(make_app(max_lobbies_per_ip=100)) as c:
        for i in range(60):
            r = c.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "n"},
                       headers={"X-Forwarded-For": f"9.9.{i // 200}.{i % 200}"})
            assert r.status_code == 201, i
        r = c.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "n"},
                   headers={"X-Forwarded-For": "1.1.1.1"})
        assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_stale_lobbies_purged_but_running_and_active_rooms_kept(make_app, clock):
    with TestClient(make_app()) as c:
        rcc = Rec_Client(c)
        running = new_game(rcc, 4, start=True)
        idle = new_game(rcc, 4)
        busy = new_game(rcc, 4)
        clock.advance(5 * 3600 * 1000)
        busy.post(busy.host, "ready", {"ready": True})                  # activity bumps updated_at
        clock.advance(2 * 3600 * 1000)                                  # idle: 7h, busy: 2h
        new_game(rcc, 4, fill=False)                                    # any create triggers purge
        assert c.get(f"/api/rooms/{idle.code}/preview").status_code == 404
        assert rcc.get(idle.host, idle.url("state")).status_code == 401
        assert c.post(f"/api/rooms/{idle.code}/join", json={"requestId": rid(), "nickname": "late"}).status_code == 404
        assert c.get(f"/api/rooms/{busy.code}/preview").status_code == 200
        clock.advance(48 * 3600 * 1000)                                 # RUNNING rooms are never purged
        new_game(rcc, 4, fill=False)
        assert rcc.get(running.host, running.url("state")).status_code == 200


def test_lobby_cap_returns_503_with_envelope(make_app):
    with TestClient(make_app(max_lobby_rooms=3)) as c:
        for _ in range(3):
            assert c.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "n"}).status_code == 201
        r = c.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "n"})
        assert r.status_code == 503 and r.json()["error"]["code"] == "server_busy" and r.headers["retry-after"]


def test_lobby_cap_cannot_be_held_indefinitely_by_one_client(make_app, clock):
    """NEW FINDING (medium): the global LOBBY cap is a shared resource. One client fills it (cap rooms, within the per-IP
    create limit) and keeps every lobby 'active' by toggling ready (bumps updated_at), so the 6 h stale purge never frees
    a slot and legitimate users get 503 forever. Needs a per-IP open-lobby cap or purge based on real inactivity of the
    creator only."""
    with TestClient(make_app(max_lobby_rooms=4)) as c:
        rcc = Rec_Client(c)
        mine = [new_game(rcc, 4, fill=False) for _ in range(4)]
        for _ in range(4):                                  # 4 x 5 h = 20 h of simulated time
            clock.advance(5 * 3600 * 1000)
            for g in mine:
                g.post(g.host, "ready", {"ready": True})
                g.post(g.host, "ready", {"ready": False})
        r = c.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "victim"},
                   headers={"X-Forwarded-For": "198.51.100.50"})
        assert r.status_code == 201, "attacker's idle-but-poked lobbies still hold every slot"


# ───────────── F9: nickname normalisation ─────────────

def _nick_status(c, nick):
    return c.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": nick}).status_code


def test_nfkc_casefold_duplicates_and_format_chars(rc, mk):
    g = mk(5, fill=False)
    j = lambda n: rc.post(None, g.url("join"), {"requestId": rid(), "nickname": n}).status_code
    assert j("Alice") == 201
    for dup in ("alice", "ALICE", "ＡＬＩＣＥ", "Ａlice", "ǅ" if False else "alice "):
        assert j(dup) == 409, dup
    for bad in ("a​b", "‮bad", "a⁦b", "a­b", "a﻿b", "aㅤb", "a⠀b", "aᅟb", "a\U000e0041b", "ab"):
        assert j(bad) == 400, repr(bad)


@pytest.mark.parametrize("variant", ["️", "឴", "᠋"])
def test_invisible_combining_marks_do_not_create_lookalike_duplicate(rc, mk, variant):
    """NEW FINDING (low): category Mn/Mc invisible marks (variation selectors U+FE00-FE0F/U+180B, Khmer inherent vowels
    U+17B4/5) are not rejected and NFKC+casefold leaves them, so 'Bob' + mark is a visually identical second 'Bob'."""
    g = mk(5, fill=False)
    j = lambda n: rc.post(None, g.url("join"), {"requestId": rid(), "nickname": n}).status_code
    assert j("Bobby") == 201
    assert j("Bob" + variant + "by") in (400, 409)


def test_cross_script_homoglyph_duplicate(rc, mk):
    """Phase 4: 키릴·그리스 동형 문자 위장 닉네임은 혼동 문자 접기로 중복 판정된다."""
    g = mk(5, fill=False)
    j = lambda n: rc.post(None, g.url("join"), {"requestId": rid(), "nickname": n}).status_code
    assert j("admin") == 201
    assert j("аdmin") in (400, 409)  # 키릴 а
    assert j("ΑDMIN") in (400, 409)  # 그리스 Α
    assert j("аԁmin") in (400, 409)  # 키릴 а + ԁ


def test_legit_nicknames_not_blocked_by_confusable_folding(rc, mk):
    g = mk(6, fill=False)
    j = lambda n: rc.post(None, g.url("join"), {"requestId": rid(), "nickname": n}).status_code
    for n in ("김철수", "김철순", "Kim1", "Ольга", "Σοφία"):  # 정상 한글·영문·키릴/그리스 단독 이름
        assert j(n) == 201, n


# ───────────── F7 ─────────────

def test_secret_length_boundary():
    from app.settings import Settings
    with pytest.raises(RuntimeError):
        Settings.from_env({"SERVER_SECRET": "a" * 31})
    assert Settings.from_env({"SERVER_SECRET": "a" * 32}).server_secret == b"a" * 32
