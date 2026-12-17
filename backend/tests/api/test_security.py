import json
from contextlib import closing

import pytest

from tests.api.conftest import create_room, full_room, rid

FORBIDDEN_KEYS = {"solution", "pointsTo", "isCulprit", "tags", "scenarioHash", "scenario_hash", "asset", "content"}


def _walk_keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk_keys(v)


def test_recovery_flow(client):
    room = full_room(client, 4)
    p = room.players[1]
    code = room.post(p, "me/recovery-code").json()["recoveryCode"]
    ok = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": p.seat, "recoveryCode": code.lower().replace("-", " ")})
    assert ok.status_code == 200
    new = ok.json()
    assert new["playerId"] == p.id and new["token"] != p.token
    assert room.get(p, "state").status_code == 401  # 이전 토큰 무효
    assert client.get(f"/api/rooms/{room.code}/state", headers={"Authorization": f"Bearer {new['token']}"}).status_code == 200
    # 응답 유실 대비: 120초 재전송 창 안의 같은 코드는 같은 토큰을 돌려준다 (창이 지난 뒤의 400 은 tests/platform 에서 검증)
    again = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": p.seat, "recoveryCode": code})
    assert again.status_code == 200 and again.json()["token"] == new["token"]
    other = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": p.seat, "recoveryCode": "AAAA-BBBB"})
    assert other.status_code == 400 and other.json()["error"]["code"] == "invalid_recovery"


def test_recovery_uniform_failures_and_throttle(client):
    room = full_room(client, 4)
    bodies = set()
    for room_code, seat in ((room.code, 2), (room.code, 4), ("ZZZZZZ", 1)):
        r = client.post(f"/api/rooms/{room_code}/recover", json={"seatNo": seat, "recoveryCode": "AAAA-AAAA"})
        assert r.status_code == 400
        bodies.add(r.text)
    assert len(bodies) == 1
    saw_429 = None
    for _ in range(12):
        r = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": 2, "recoveryCode": "AAAA-AAAA"})
        if r.status_code == 429:
            saw_429 = r
            break
    assert saw_429 is not None and int(saw_429.headers["Retry-After"]) > 0
    # 다른 좌석은 영향 없음 (좌석/방 전체 잠금 없음)
    other = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": 3, "recoveryCode": "AAAA-AAAA"})
    assert other.status_code == 400
    # 정상 사용자(다른 IP)는 영향받지 않는다
    p = room.players[2]
    code = room.post(p, "me/recovery-code").json()["recoveryCode"]
    ok = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": p.seat, "recoveryCode": code},
                     headers={"x-forwarded-for": "9.9.9.9"})
    assert ok.status_code in (200, 429)  # X-Forwarded-For 는 TRUSTED_PROXY 가 꺼져 있으면 무시됨


def test_trusted_proxy_uses_forwarded_ip(make_app):
    from fastapi.testclient import TestClient
    app = make_app(trusted_proxy=True)
    with TestClient(app) as c:
        room = full_room(c, 4)
        for _ in range(12):
            r = c.post(f"/api/rooms/{room.code}/recover", json={"seatNo": 2, "recoveryCode": "AAAA-AAAA"},
                       headers={"x-forwarded-for": "1.1.1.1"})
        assert r.status_code == 429
        p = room.players[2]
        code = room.post(p, "me/recovery-code").json()["recoveryCode"]
        ok = c.post(f"/api/rooms/{room.code}/recover", json={"seatNo": p.seat, "recoveryCode": code},
                    headers={"x-forwarded-for": "2.2.2.2"})
        assert ok.status_code == 200


def test_evidence_image_access(client, ctx):
    from app.services.refs import evidence_ref
    room = full_room(client, 5)
    room.ready_all()
    room.start()
    a, b = room.players[0], room.players[1]
    with closing(ctx.connect()) as conn:
        rid_ = conn.execute("SELECT id FROM rooms WHERE code = ?", (room.code,)).fetchone()["id"]
    ref = evidence_ref(ctx, rid_, "ev-photo-shelf")
    url = lambda key: f"/api/rooms/{room.code}/assets/evidence/{key}"  # noqa: E731
    assert client.get(url(ref), headers=a.h).status_code == 404
    with closing(ctx.connect()) as conn:
        conn.execute("INSERT INTO investigations (room_id, player_id, evidence_id, location_id, round_id, created_at) VALUES (?,?,?,?,?,?)",
                     (rid_, a.id, "ev-photo-shelf", "loc", "r-inv2", 1))
    r = client.get(url(ref), headers=a.h)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "private, no-store"
    assert r.content[:4] == b"\x89PNG"
    assert client.get(url(ref), headers=b.h).status_code == 404
    with closing(ctx.connect()) as conn:
        conn.execute("INSERT INTO shared_evidence (room_id, evidence_id, shared_by_player_id, round_id, created_at) VALUES (?,?,?,?,?)",
                     (rid_, "ev-photo-shelf", a.id, "r-inv2", 2))
    assert client.get(url(ref), headers=b.h).status_code == 200
    # 이미지가 아닌 증거 / 없는 증거 / 내부 ID / 경로 조작 / 인증 없음 / 다른 방
    assert client.get(url(evidence_ref(ctx, rid_, "ev-key-log")), headers=a.h).status_code == 404
    assert client.get(url("ev-photo-shelf"), headers=a.h).status_code == 404
    assert client.get(url("..%2F..%2Fscenario"), headers=a.h).status_code == 404
    assert client.get(url("nope"), headers=a.h).status_code == 404
    assert client.get(url(ref)).status_code == 401
    other = create_room(client, 4)
    assert client.get(f"/api/rooms/{other.code}/assets/evidence/{ref}", headers=a.h).status_code == 401


def test_can_view_asset_default_false(client, ctx):
    from app.services.asset_access import can_view_asset
    room = create_room(client, 4)
    with closing(ctx.connect()) as conn:
        rid_ = conn.execute("SELECT id FROM rooms WHERE code = ?", (room.code,)).fetchone()["id"]
        assert not can_view_asset(conn, ctx, room.host.id, rid_, "portrait:owner")
        assert not can_view_asset(conn, ctx, room.host.id, rid_, "evidence:ev-photo-shelf")
        assert not can_view_asset(conn, ctx, room.host.id, rid_, "")


@pytest.mark.parametrize("size", [4, 5, 6])
def test_no_leaks_in_any_response(client, scen, size):
    reg = scen[1]
    room = full_room(client, size)
    responses: dict[str, list[str]] = {p.id: [] for p in room.players}
    shared: list[str] = []

    def rec(p, resp):
        responses[p.id].append(resp.text)
        try:
            assert not (set(_walk_keys(resp.json())) & FORBIDDEN_KEYS), resp.text
            assert not any("hash" in k.lower() for k in _walk_keys(resp.json()) if k not in ("token",)), resp.text
        except ValueError:
            pass

    shared += [client.get("/api/scenarios").text, client.get("/api/config").text, client.get("/api/health").text,
               client.get(f"/api/rooms/{room.code}/preview").text]
    for p in room.players:
        rec(p, room.get(p, "state"))
        rec(p, room.post(p, "ready", {"ready": True}))
        rec(p, room.get(p, "state"))
    for p in room.players:
        rec(p, room.get(p, "me/role"))  # 시작 전 오류 응답
    rec(room.host, room.post(room.host, "start"))
    chars = {}
    for p in room.players:
        r = room.get(p, "me/role")
        rec(p, r)
        chars[p.id] = r.json()["character"]["id"]
        rec(p, room.get(p, "state"))
        rec(p, room.post(p, "me/recovery-code"))
    rec(room.host, room.post(room.host, "start"))  # 오류 응답
    everything_shared = "".join(shared)
    for text in shared:
        assert "SENTINEL" not in text
    roles = reg["roles"][str(size)]
    for p in room.players:
        blob = "".join(responses[p.id])
        for s in reg["global"]:
            assert s not in blob, s
        for cid, fields in roles.items():
            for field, sentinels in fields.items():
                for s in sentinels:
                    if cid == chars[p.id] and field in ("secrets", "knownFacts", "culpritBrief"):
                        assert s in blob, s  # 양성 대조: 본인 것은 보인다
                    elif cid != chars[p.id]:
                        assert s not in blob, s
    assert "SENTINEL" not in everything_shared
