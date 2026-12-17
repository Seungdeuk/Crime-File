from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import create_room, full_room, rid

CREATE = {"scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "a"}


@pytest.mark.parametrize("seat", [2**63, 10**30, -(2**63) - 1, 0, 7])
def test_recover_out_of_range_seat_uniform(client, seat):
    room = full_room(client, 4)
    ex = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": seat, "recoveryCode": "AAAA-AAAA"})
    no = client.post("/api/rooms/QQQQQQ/recover", json={"seatNo": seat, "recoveryCode": "AAAA-AAAA"})
    assert no.status_code == 400 and (ex.status_code, ex.text) == (no.status_code, no.text)


def test_recover_out_of_range_is_throttled(client):
    room = full_room(client, 4)
    codes = {client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": 10**30, "recoveryCode": "AAAA-AAAA"}).status_code
             for _ in range(15)}
    assert 429 in codes and codes <= {400, 429}


def test_lone_surrogates_rejected(client):
    body = ('{"requestId":"%s","scenarioId":"ep00-lost-trophy","players":4,"nickname":"BSud800"}' % rid()).replace("BS", chr(92))
    r = client.post("/api/rooms", content=body.encode(), headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    room = create_room(client, 4)
    b2 = ('{"requestId":"%s","toPlayerId":"BSud800"}' % rid()).replace("BS", chr(92))
    r = client.post(f"/api/rooms/{room.code}/transfer-host", content=b2.encode(),
                    headers={"content-type": "application/json", **room.host.h})
    assert r.status_code == 422


def test_xff_rightmost_when_trusted(make_app):
    app = make_app(trusted_proxy=True)
    with TestClient(app) as c:
        room = full_room(c, 4)
        last = None
        for i in range(12):  # 앞쪽 값을 바꿔도 마지막(프록시가 덧붙인) 값이 같으면 같은 IP
            last = c.post(f"/api/rooms/{room.code}/recover", json={"seatNo": 2, "recoveryCode": "AAAA-AAAA"},
                          headers={"x-forwarded-for": f"6.6.6.{i}, 1.2.3.4"})
        assert last.status_code == 429
        ok = c.post(f"/api/rooms/{room.code}/recover", json={"seatNo": 3, "recoveryCode": "AAAA-AAAA"},
                    headers={"x-forwarded-for": "6.6.6.6, 5.5.5.5"})
        assert ok.status_code == 400


def test_body_size_cap(client):
    big = {"requestId": rid(), **CREATE, "nickname": "A" * (64 * 1024)}
    r = client.post("/api/rooms", json=big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"
    # 청크 전송(Content-Length 없음)도 한도에서 중단
    def gen():
        for _ in range(64):
            yield b"x" * 1024
    r = client.post("/api/rooms", content=gen(), headers={"content-type": "application/json"})
    assert r.status_code == 413
    # 정상 크기는 통과
    assert client.post("/api/rooms", json={"requestId": rid(), **CREATE}).status_code == 201


def test_create_rate_limit_with_clock(make_app, clock):
    app = make_app(create_limit=3)
    with TestClient(app) as c:
        for _ in range(3):
            assert c.post("/api/rooms", json={"requestId": rid(), **CREATE}).status_code == 201
        r = c.post("/api/rooms", json={"requestId": rid(), **CREATE})
        assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
        clock.advance(10 * 60 * 1000 + 1)
        assert c.post("/api/rooms", json={"requestId": rid(), **CREATE}).status_code == 201


def test_stale_room_purge_and_lobby_cap(make_app, clock):
    app = make_app(max_lobby_rooms=2)
    ctx = app.state.ctx
    with TestClient(app) as c:
        lobby = create_room(c, 4)
        started = full_room(c, 4)
        started.ready_all()
        started.start()
        r = c.post("/api/rooms", json={"requestId": rid(), **CREATE})
        assert r.status_code == 201  # LOBBY 2개째 (시작된 방은 제외)
        r = c.post("/api/rooms", json={"requestId": rid(), **CREATE})
        assert r.status_code == 503 and r.json()["error"]["code"] == "server_busy"
        clock.advance(7 * 3600 * 1000)  # 로비 방 6시간 무활동 -> 정리, 진행 중 방은 유지
        assert c.post("/api/rooms", json={"requestId": rid(), **CREATE}).status_code == 201
        with closing(ctx.connect()) as conn:
            codes = {r["code"] for r in conn.execute("SELECT code FROM rooms")}
        assert lobby.code not in codes and started.code in codes
        clock.advance(25 * 3600 * 1000)
        with closing(ctx.connect()) as conn:
            conn.execute("UPDATE rooms SET status='FINISHED' WHERE code = ?", (started.code,))
        c.post("/api/rooms", json={"requestId": rid(), **CREATE})
        with closing(ctx.connect()) as conn:
            assert conn.execute("SELECT COUNT(*) FROM rooms WHERE code = ?", (started.code,)).fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM players WHERE room_id NOT IN (SELECT id FROM rooms)").fetchone()[0] == 0


@pytest.mark.parametrize("nick", ["a\u200bb", "\u202ebad", "a\u2066b", "a\ufeffb", "a\u2060b", "a\u200fb", "\u3164", "a\ud7ffb\ue000"])
def test_nickname_invisible_rejected(client, nick):
    r = client.post("/api/rooms", json={"requestId": rid(), **CREATE, "nickname": nick})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_nickname"


def test_nickname_compat_duplicate(client):
    room = create_room(client, 4, "Ａlice")  # 전각 A
    r = client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": "alice"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "nickname_taken"
    assert client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": "한글닉"}).status_code == 201


def test_no_store_headers(client):
    room = full_room(client, 4)
    room.ready_all()
    room.start()
    resps = [room.get(room.host, "me/role"), room.get(room.host, "state"), room.post(room.host, "me/recovery-code"),
             client.post("/api/rooms", json={"requestId": rid(), **CREATE}),
             client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": 1, "recoveryCode": "AAAA-AAAA"}),
             client.get(f"/api/rooms/{room.code}/state"), client.get(f"/api/rooms/{room.code}/preview")]
    for r in resps:
        assert r.headers["cache-control"] == "no-store" and r.headers["pragma"] == "no-cache", r.url
    for path in ("/api/health", "/api/config", "/api/scenarios"):
        assert "no-store" not in client.get(path).headers.get("cache-control", "")
