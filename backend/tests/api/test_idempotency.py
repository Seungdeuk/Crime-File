from contextlib import closing

from tests.api.conftest import create_room, full_room, rid


def test_create_replay(client, ctx):
    body = {"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "방장"}
    a = client.post("/api/rooms", json=body)
    b = client.post("/api/rooms", json=body)
    assert a.status_code == 201 and b.status_code == 200
    ja, jb = a.json(), b.json()
    assert jb.pop("duplicate") is True
    assert ja == jb
    with closing(ctx.connect()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 1
    # 같은 requestId, 다른 본문
    c = client.post("/api/rooms", json={**body, "players": 5})
    assert c.status_code == 409 and c.json()["error"]["code"] == "idempotency_key_reuse"
    d = client.post("/api/rooms", json={**body, "nickname": "다른"})
    assert d.status_code == 409
    with closing(ctx.connect()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 1
    # 반환된 토큰은 실제로 동작
    assert client.get(f"/api/rooms/{jb['roomCode']}/state", headers={"Authorization": f"Bearer {jb['token']}"}).status_code == 200


def test_join_replay(client):
    room = create_room(client, 4)
    body = {"requestId": rid(), "nickname": "b"}
    a = client.post(f"/api/rooms/{room.code}/join", json=body)
    b = client.post(f"/api/rooms/{room.code}/join", json=body)
    assert a.status_code == 201 and b.status_code == 200
    jb = b.json()
    assert jb.pop("duplicate") is True and jb == a.json()
    assert client.get(f"/api/rooms/{room.code}/preview").json()["joined"] == 2
    c = client.post(f"/api/rooms/{room.code}/join", json={**body, "nickname": "zz"})
    assert c.status_code == 409 and c.json()["error"]["code"] == "idempotency_key_reuse"
    # 같은 requestId 를 다른 방 입장에 써도 서로 영향이 없다
    other = create_room(client, 4)
    assert client.post(f"/api/rooms/{other.code}/join", json=body).status_code == 201


def test_ready_replay_not_reexecuted(client):
    room = create_room(client, 4)
    r1 = rid()
    assert room.post(room.host, "ready", {"ready": True}, r1).json()["duplicate"] is False
    assert room.post(room.host, "ready", {"ready": False}).status_code == 200
    v = room.get(room.host, "state").json()
    again = room.post(room.host, "ready", {"ready": True}, r1)
    assert again.status_code == 200 and again.json()["duplicate"] is True
    st = room.get(room.host, "state").json()
    assert st["you"]["ready"] is False and st["version"] == v["version"]
    assert again.json()["state"]["you"]["ready"] is False
    bad = room.post(room.host, "ready", {"ready": False}, r1)
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "idempotency_key_reuse"


def test_start_replay(client):
    room = full_room(client, 4)
    room.ready_all()
    r1 = rid()
    assert room.post(room.host, "start", None, r1).status_code == 200
    roles = [room.get(p, "me/role").json()["character"]["id"] for p in room.players]
    v = room.get(room.host, "state").json()["version"]
    again = room.post(room.host, "start", None, r1)
    assert again.status_code == 200 and again.json()["duplicate"] is True
    assert room.get(room.host, "state").json()["version"] == v
    assert roles == [room.get(p, "me/role").json()["character"]["id"] for p in room.players]
    # 새 requestId 로 다시 시작하면 거부
    assert room.post(room.host, "start").json()["error"]["code"] == "not_in_lobby"


def test_failed_requests_not_recorded(client):
    room = create_room(client, 4)
    r1 = rid()
    assert room.post(room.host, "start", None, r1).status_code == 409  # 정원 부족
    for n in ("b", "c", "d"):
        room.join(n)
    room.ready_all()
    ok = room.post(room.host, "start", None, r1)  # 같은 키 재시도: 실패는 기록되지 않았으므로 실행됨
    assert ok.status_code == 200 and ok.json()["duplicate"] is False


def test_transfer_and_leave_replay(client):
    room = create_room(client, 4)
    b = room.join("b")
    r1 = rid()
    assert room.post(room.host, "transfer-host", {"toPlayerId": b.id}, r1).status_code == 200
    again = room.post(room.host, "transfer-host", {"toPlayerId": b.id}, r1)
    assert again.status_code == 200 and again.json()["duplicate"] is True
    clash = room.post(room.host, "transfer-host", {"toPlayerId": room.host.id}, r1)
    assert clash.status_code == 409


def test_recovery_code_replay_does_not_reissue(client):
    room = create_room(client, 4)
    r1 = rid()
    a = room.post(room.host, "me/recovery-code", None, r1).json()
    assert len(a["recoveryCode"]) == 9 and a["expiresAt"] > 0
    b = room.post(room.host, "me/recovery-code", None, r1).json()
    assert b["duplicate"] is True and "recoveryCode" not in b
    # 원래 코드는 여전히 유효
    r = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": 1, "recoveryCode": a["recoveryCode"]})
    assert r.status_code == 200


def test_request_id_required_and_unknown_fields(client):
    room = create_room(client, 4)
    r = client.post(f"/api/rooms/{room.code}/ready", json={"ready": True}, headers=room.host.h)
    assert r.status_code == 422
    r = client.post(f"/api/rooms/{room.code}/ready", json={"requestId": rid(), "ready": True, "x": 1}, headers=room.host.h)
    assert r.status_code == 422
    r = client.post(f"/api/rooms/{room.code}/ready", json={"requestId": rid(), "ready": "yes"}, headers=room.host.h)
    assert r.status_code == 422
