import json
import re

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import create_room, full_room, rid

CODE_RE = re.compile(r"^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$")


def test_health_config_scenarios(make_app):
    client = TestClient(make_app(show_dev_episodes=True))
    assert client.get("/api/health").json() == {"ok": True}
    assert client.get("/api/config").json() == {"publicBaseUrl": "http://test.local"}
    r = client.get("/api/scenarios")
    assert r.status_code == 200
    items = r.json()
    assert [i["id"] for i in items] == ["ep00-lost-trophy"]
    assert set(items[0]) == {"id", "episode", "title", "publicSynopsis", "genres", "difficulty",
                             "estimatedMinutes", "supportedPlayers", "props", "rules", "hasPoster", "version", "availability"}


def test_unknown_route_uses_error_format(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("size", [4, 5, 6])
def test_create_room(client, size):
    r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": size, "nickname": "방장"})
    assert r.status_code == 201
    j = r.json()
    assert CODE_RE.match(j["roomCode"]) and j["seatNo"] == 1 and "duplicate" not in j
    assert j["joinUrl"] == f"http://test.local/r/{j['roomCode']}"
    h = {"Authorization": f"Bearer {j['token']}"}
    pv = client.get(f"/api/rooms/{j['roomCode']}/preview").json()
    assert pv == {"status": "LOBBY", "scenarioTitle": pv["scenarioTitle"], "targetPlayers": size, "joined": 1}
    st = client.get(f"/api/rooms/{j['roomCode']}/state", headers=h).json()
    assert st["room"]["targetPlayers"] == size and st["you"]["isHost"] is True and st["canStart"] is False
    assert "characterId" not in st["you"] and "phase" not in st


def test_create_validation(client):
    base = {"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 5, "nickname": "a"}
    assert client.post("/api/rooms", json={**base, "players": 3}).status_code == 400
    assert client.post("/api/rooms", json={**base, "players": 7}).status_code == 400
    assert client.post("/api/rooms", json={**base, "players": "5"}).status_code == 422
    assert client.post("/api/rooms", json={**base, "scenarioId": "zzz"}).status_code == 404
    assert client.post("/api/rooms", json={**base, "extra": 1}).status_code == 422
    assert client.post("/api/rooms", json={k: v for k, v in base.items() if k != "requestId"}).status_code == 422
    assert client.post("/api/rooms", json={**base, "requestId": "not-a-uuid"}).status_code == 422
    for bad in ("", "   ", "x" * 13, "a\x00b", "a\nb"):
        r = client.post("/api/rooms", json={**base, "nickname": bad})
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_nickname", bad


def test_capacity_and_nickname(client):
    room = create_room(client, 4, "방장")
    r = client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": "BOB"})
    assert r.status_code == 201
    dup = client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": "bob"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "nickname_taken"
    bad = client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": " "})
    assert bad.json()["error"]["code"] == "invalid_nickname"
    room.join("c")
    room.join("d")
    full = client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": "e"})
    assert full.status_code == 409 and full.json()["error"]["code"] == "room_full"
    assert client.get(f"/api/rooms/{room.code}/preview").json()["joined"] == 4


def test_join_unknown_room_and_preview(client):
    assert client.get("/api/rooms/ZZZZZZ/preview").status_code == 404
    r = client.post("/api/rooms/ZZZZZZ/join", json={"requestId": rid(), "nickname": "a"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "room_not_found"


def test_preview_has_no_nicknames(client):
    room = create_room(client, 4, "비밀닉")
    assert "비밀닉" not in client.get(f"/api/rooms/{room.code}/preview").text


def test_start_gates(client):
    room = create_room(client, 4)
    for n in ("b", "c"):
        room.join(n)
    room.ready_all()
    r = room.post(room.host, "start")
    assert r.status_code == 409 and r.json()["error"]["code"] == "room_not_full"
    d = room.join("d")
    r = room.post(room.host, "start")
    assert r.json()["error"]["code"] == "not_all_ready"
    room.post(d, "ready", {"ready": True})
    r = room.post(room.players[1], "start")
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_host"
    st = room.get(room.host, "state").json()
    assert st["canStart"] is True
    assert "canStart" not in room.get(d, "state").json()
    ok = room.post(room.host, "start")
    assert ok.status_code == 200 and ok.json()["duplicate"] is False
    assert ok.json()["state"]["room"]["status"] == "RUNNING"
    # 시작 후 ready / join 불가
    assert room.post(d, "ready", {"ready": False}).json()["error"]["code"] == "not_in_lobby"
    j = client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": "late"})
    assert j.status_code == 409 and j.json()["error"]["code"] == "room_started"


@pytest.mark.parametrize("size", [4, 5, 6])
def test_roles_unique_one_culprit_match_cast(client, ctx, size):
    room = full_room(client, size)
    room.ready_all()
    room.start()
    rv = ctx.catalog.by_id("ep00-lost-trophy").variants[size]
    culprits = {c.id for c in rv.characters if c.role.isCulprit}
    chars, briefs = [], []
    for p in room.players:
        r = room.get(p, "me/role")
        assert r.status_code == 200
        card = r.json()
        assert "isCulprit" not in card
        chars.append(card["character"]["id"])
        if "culpritBrief" in card:
            briefs.append(card["character"]["id"])
        st = room.get(p, "state").json()
        assert st["you"]["characterId"] == card["character"]["id"]
    assert sorted(chars) == sorted(rv.cast) and len(set(chars)) == size
    assert len(culprits) == 1 and briefs == list(culprits)
    st = room.get(room.host, "state").json()
    assert st["phase"]["roundIndex"] == 0 and st["phase"]["roundId"] == "r-read"
    assert st["phase"]["endsAt"] == st["serverTime"] + rv.rounds[0].durationSec * 1000
    assert len(st["players"]) == size and all("characterId" in p and "publicName" in p for p in st["players"])


def test_role_before_start_and_isolation(client):
    r1 = full_room(client, 4)
    r2 = full_room(client, 4)
    assert r1.get(r1.host, "me/role").status_code == 409
    for room in (r1, r2):
        room.ready_all()
        room.start()
    own = r1.get(r1.players[1], "me/role")
    assert own.status_code == 200
    # 다른 플레이어의 역할을 가리키는 경로는 없다
    other = r1.players[2]
    assert client.get(f"/api/rooms/{r1.code}/players/{other.id}/role", headers=r1.host.h).status_code == 404
    # 다른 방 토큰
    outsider = r2.host
    bodies = set()
    for url in ("state", "me/role"):
        resp = client.get(f"/api/rooms/{r1.code}/{url}", headers=outsider.h)
        assert resp.status_code == 401
        bodies.add(resp.text)
    resp = client.post(f"/api/rooms/{r1.code}/ready", json={"requestId": rid(), "ready": True}, headers=outsider.h)
    assert resp.status_code == 401
    resp2 = client.post(f"/api/rooms/{r1.code}/start", json={"requestId": rid()}, headers=outsider.h)
    assert resp2.status_code == 401
    # 없는 방 / 잘못된 토큰 / 토큰 없음과 구분 불가
    bodies.add(client.get("/api/rooms/ZZZZZZ/state", headers=outsider.h).text)
    bodies.add(client.get(f"/api/rooms/{r1.code}/state", headers={"Authorization": "Bearer garbage"}).text)
    bodies.add(client.get(f"/api/rooms/{r1.code}/state").text)
    bodies.add(client.get(f"/api/rooms/{r1.code}/state", headers={"Authorization": f"Bearer {r1.host.id}.{'a' * 43}"}).text)
    assert len(bodies) == 1
    assert client.get(f"/api/rooms/{r1.code}/state", headers=r1.host.h).status_code == 200


def test_state_version_increments(client):
    room = create_room(client, 4)
    v = lambda: room.get(room.host, "state").json()["version"]  # noqa: E731
    v0 = v()
    room.join("b")
    v1 = v()
    room.post(room.host, "ready", {"ready": True})
    v2 = v()
    assert v0 < v1 < v2
    room.join("c")
    d = room.join("d")
    for p in room.players[1:]:
        room.post(p, "ready", {"ready": True})
    before = v()
    room.start()
    assert v() > before


def test_leave_and_transfer_host(client):
    room = create_room(client, 4, "host")
    b, c = room.join("b"), room.join("c")
    # 비방장은 이양 불가
    assert room.post(b, "transfer-host", {"toPlayerId": c.id}).status_code == 403
    assert room.post(room.host, "transfer-host", {"toPlayerId": "nobody"}).json()["error"]["code"] == "invalid_target"
    assert room.post(room.host, "transfer-host", {"toPlayerId": room.host.id}).status_code == 400
    ok = room.post(room.host, "transfer-host", {"toPlayerId": c.id})
    assert ok.status_code == 200
    assert room.get(c, "state").json()["you"]["isHost"] is True
    assert room.get(room.host, "state").json()["you"]["isHost"] is False
    # 비방장 퇴장 -> 좌석 해제, 토큰 무효, 재입장 시 같은 자리
    seat_b = b.seat
    assert room.post(b, "leave").status_code == 200
    assert room.get(b, "state").status_code == 401
    assert client.get(f"/api/rooms/{room.code}/preview").json()["joined"] == 2
    again = room.join("b2")
    assert again.seat == seat_b
    # 방장 퇴장 -> 가장 먼저 입장한 사람에게 이양
    assert room.post(c, "leave").status_code == 200
    st = room.get(room.host, "state").json()
    assert st["you"]["isHost"] is True  # 원래 방장이 가장 먼저 입장
    # 마지막 사람이 나가면 방 폐쇄
    assert room.post(again, "leave").status_code == 200
    assert room.post(room.host, "leave").status_code == 200
    assert client.get(f"/api/rooms/{room.code}/preview").json()["status"] == "ABORTED"
    r = client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": "z"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "room_closed"


def test_leave_after_start_keeps_seat(client):
    room = full_room(client, 4)
    room.ready_all()
    room.start()
    p = room.players[2]
    assert room.post(p, "leave").status_code == 200
    st = room.get(p, "state")
    assert st.status_code == 200 and len(st.json()["players"]) == 4


def test_host_leave_transfers_to_earliest(client):
    room = create_room(client, 4, "host")
    b, c = room.join("b"), room.join("c")
    assert room.post(room.host, "leave").status_code == 200
    assert room.get(b, "state").json()["you"]["isHost"] is True
    assert room.get(c, "state").json()["you"]["isHost"] is False


def test_auto_transfer_host(client, ctx):
    from contextlib import closing
    from app.services.rooms import auto_transfer_host
    room = create_room(client, 4, "host")
    b, c = room.join("b"), room.join("c")
    with closing(ctx.connect()) as conn:
        rid_ = conn.execute("SELECT id FROM rooms WHERE code = ?", (room.code,)).fetchone()["id"]
        new = auto_transfer_host(conn, rid_, ctx.clock.now_ms(), ctx=ctx, connected={c.id})
    assert new == c.id
    assert room.get(c, "state").json()["you"]["isHost"] is True


def test_scenario_changed_and_missing(client, ctx):
    from contextlib import closing
    room = full_room(client, 4)
    room.ready_all()
    with closing(ctx.connect()) as conn:
        conn.execute("UPDATE rooms SET scenario_hash = 'stale' WHERE code = ?", (room.code,))
    r = room.post(room.host, "start")
    assert r.status_code == 409 and r.json()["error"]["code"] == "scenario_changed"
    assert room.get(room.host, "state").json()["room"]["status"] == "LOBBY"
    with closing(ctx.connect()) as conn:
        conn.execute("UPDATE rooms SET scenario_id = 'gone' WHERE code = ?", (room.code,))
    r = room.post(room.host, "start")
    assert r.status_code == 409
    assert room.get(room.host, "state").json()["room"]["status"] == "ABORTED"


def test_restart_aborts_rooms_without_scenario(make_app, tmp_path, client):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.settings import Settings
    from tests.api.conftest import SERVER_SECRET
    room = full_room(client, 4)
    empty = tmp_path / "empty"
    empty.mkdir()
    app2 = create_app(Settings(server_secret=SERVER_SECRET, db_path=str(tmp_path / "t.db"), scenario_roots=[empty]))
    with TestClient(app2) as c2:
        st = c2.get(f"/api/rooms/{room.code}/state", headers=room.host.h).json()
        assert st["room"]["status"] == "ABORTED"
