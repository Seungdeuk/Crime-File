"""항목 7~8: 동시성 하의 멱등성(실제 스레드 + 파일 SQLite), 충돌, 버전 단조성."""
import threading

from fastapi.testclient import TestClient

from .helpers import P, SCENARIO, create_room, full_room, rid

N = 20


def fanout(app, fn, n=N):
    """fn(client, i) 를 n 개 스레드에서 동시에 실행 (배리어로 동시 출발). 스레드마다 별도 TestClient."""
    barrier = threading.Barrier(n)
    results = [None] * n
    errs = []

    def run(i):
        try:
            with TestClient(app) as c:
                barrier.wait(timeout=30)
                results[i] = fn(c, i)
        except BaseException as e:  # noqa
            errs.append(repr(e))

    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not errs, errs
    return results


def count(db, sql, *a):
    return db.execute(sql, a).fetchone()[0]


def test_concurrent_create_same_request_id(app, db):
    rq = rid()
    body = {"requestId": rq, "scenarioId": SCENARIO, "players": 5, "nickname": "방장"}
    res = fanout(app, lambda c, i: c.post("/api/rooms", json=body))
    codes = sorted(r.status_code for r in res)
    assert set(codes) <= {200, 201}, [r.text for r in res if r.status_code not in (200, 201)]
    assert codes.count(201) == 1
    assert len({r.json()["roomCode"] for r in res}) == 1
    assert len({r.json()["token"] for r in res}) == 1
    assert count(db, "SELECT COUNT(*) FROM rooms") == 1
    assert count(db, "SELECT COUNT(*) FROM players") == 1
    assert [r.json().get("duplicate") for r in res].count(True) == N - 1


def test_concurrent_join_same_request_id(app, client, db):
    room = create_room(client, 5)
    rq = rid()
    body = {"requestId": rq, "nickname": "동시"}
    res = fanout(app, lambda c, i: c.post(f"/api/rooms/{room.code}/join", json=body))
    assert sorted(r.status_code for r in res).count(201) == 1
    assert all(r.status_code in (200, 201) for r in res)
    assert len({r.json()["playerId"] for r in res}) == 1 and len({r.json()["token"] for r in res}) == 1
    assert count(db, "SELECT COUNT(*) FROM players") == 2


def test_concurrent_join_distinct_requests_respect_capacity(app, client, db):
    room = create_room(client, 4)
    res = fanout(app, lambda c, i: c.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": f"n{i}"}))
    ok = [r for r in res if r.status_code == 201]
    assert len(ok) == 3
    assert all(r.json()["error"]["code"] == "room_full" for r in res if r.status_code != 201)
    seats = sorted(r.json()["seatNo"] for r in ok)
    assert seats == [2, 3, 4]
    assert count(db, "SELECT COUNT(*) FROM players") == 4


def test_concurrent_same_nickname_only_one(app, client, db):
    room = create_room(client, 6)
    res = fanout(app, lambda c, i: c.post(f"/api/rooms/{room.code}/join",
                                          json={"requestId": rid(), "nickname": "Same" if i % 2 else "SAME"}))
    assert [r.status_code for r in res].count(201) == 1
    assert count(db, "SELECT COUNT(*) FROM players") == 2


def test_concurrent_ready_same_request_id(app, client, db):
    room = full_room(client, 4)
    p = room.players[1]
    rq = rid()
    v0 = room.state(p)["version"]
    res = fanout(app, lambda c, i: c.post(f"/api/rooms/{room.code}/ready", json={"requestId": rq, "ready": True}, headers=p.h))
    assert all(r.status_code == 200 for r in res)
    assert [bool(r.json().get("duplicate")) for r in res].count(False) == 1
    assert room.state(p)["version"] == v0 + 1
    assert count(db, "SELECT COUNT(*) FROM idempotency_keys WHERE scope = ?", p.id) == 1 \
        if _has_table(db, "idempotency_keys") else True


def _has_table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone() is not None


def test_concurrent_start_same_request_id(app, client, db):
    room = full_room(client, 6)
    room.ready_all()
    rq = rid()
    v0 = room.state(room.host)["version"]
    res = fanout(app, lambda c, i: c.post(f"/api/rooms/{room.code}/start", json={"requestId": rq}, headers=room.host.h))
    assert all(r.status_code == 200 for r in res), [r.text for r in res]
    assert [bool(r.json().get("duplicate")) for r in res].count(False) == 1
    assert room.state(room.host)["version"] == v0 + 1
    assert count(db, "SELECT COUNT(*) FROM players WHERE character_id IS NOT NULL") == 6
    assert count(db, "SELECT COUNT(DISTINCT character_id) FROM players") == 6
    assert count(db, "SELECT COUNT(*) FROM events WHERE type = 'started'") == 1
    # duplicates return CURRENT state (running), not a stale lobby
    assert all(r.json()["state"]["room"]["status"] == "RUNNING" for r in res)


def test_concurrent_start_different_request_ids(app, client, db):
    room = full_room(client, 5)
    room.ready_all()
    res = fanout(app, lambda c, i: c.post(f"/api/rooms/{room.code}/start", json={"requestId": rid()}, headers=room.host.h))
    assert [r.status_code for r in res].count(200) == 1
    assert all(r.status_code in (200, 409) for r in res)
    assert count(db, "SELECT COUNT(*) FROM events WHERE type = 'started'") == 1


def test_concurrent_recovery_code_redeem_once(app, client, db):
    room = full_room(client, 4)
    p = room.players[1]
    code = room.recovery_code(p)
    res = fanout(app, lambda c, i: c.post(f"/api/rooms/{room.code}/recover",
                                          json={"seatNo": p.seat, "recoveryCode": code},
                                          headers={"X-Forwarded-For": f"10.2.0.{i}"}))
    # Phase 3 §5.3: 같은 코드의 동시/재전송은 120초 안에는 모두 같은 새 토큰을 받는다(토큰 버전은 한 번만 증가). 코드는 한 번만 소모된다.
    assert [r.status_code for r in res].count(200) == len(res)
    toks = {r.json()["token"] for r in res if r.status_code == 200}
    assert len(toks) == 1
    toks = list(toks)
    assert room.get(P(p.id, toks[0], p.seat, p.nick), "state").status_code == 200
    assert room.get(p, "state").status_code == 401


def test_same_request_id_different_body_409(mk):
    room = mk.full(4)
    p = room.players[1]
    rq = rid()
    assert room.post(p, "ready", {"ready": True}, request_id=rq).status_code == 200
    r = room.post(p, "ready", {"ready": False}, request_id=rq)
    assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_key_reuse"
    assert room.state(p)["you"]["ready"] is True
    # join: same requestId, different nickname
    jr = rid()
    room2 = mk.create(5)
    assert room2.try_join("aaa", jr).status_code == 201
    r = room2.try_join("bbb", jr)
    assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_key_reuse"
    # create: same requestId, different players
    c = room.client
    cr = rid()
    b = {"requestId": cr, "scenarioId": SCENARIO, "players": 4, "nickname": "x"}
    assert c.post("/api/rooms", json=b).status_code == 201
    assert c.post("/api/rooms", json={**b, "players": 5}).status_code == 409
    assert c.post("/api/rooms", json=b).status_code == 200


def test_duplicate_returns_current_state_not_stale(mk):
    room = mk.full(4)
    p = room.players[1]
    rq = rid()
    first = room.post(p, "ready", {"ready": True}, request_id=rq)
    v1 = first.json()["state"]["version"]
    room.join if False else None
    # other players act, state moves on
    room.post(room.players[2], "ready", {"ready": True})
    room.post(room.players[3], "ready", {"ready": True})
    dup = room.post(p, "ready", {"ready": True}, request_id=rq)
    assert dup.status_code == 200 and dup.json()["duplicate"] is True
    cur = room.state(p)
    assert dup.json()["state"]["version"] == cur["version"] > v1
    assert [x["ready"] for x in dup.json()["state"]["players"]] == [x["ready"] for x in cur["players"]]


def test_failed_requests_not_recorded_retry_safe(mk):
    room = mk.full(4)
    rq = rid()
    r = room.post(room.host, "start", request_id=rq)  # not ready -> 409
    assert r.status_code == 409
    room.ready_all()
    r = room.post(room.host, "start", request_id=rq)  # same requestId now succeeds, executes once
    assert r.status_code == 200 and not r.json().get("duplicate")
    assert room.state(room.host)["room"]["status"] == "RUNNING"


def test_network_retry_then_reconnect(mk):
    """Client loses the response, retries with the same requestId, then reconnects via a fresh GET /state."""
    room = mk.create(4)
    jr = rid()
    r1 = room.try_join("재시도", jr)
    assert r1.status_code == 201
    r2 = room.try_join("재시도", jr)           # retry after 'lost' response
    assert r2.status_code == 200 and r2.json()["duplicate"] is True
    assert r2.json()["token"] == r1.json()["token"] and r2.json()["playerId"] == r1.json()["playerId"]
    p = P(r1.json()["playerId"], r1.json()["token"], r1.json()["seatNo"], "재시도")
    room.players.append(p)
    assert len(room.state(p)["players"]) == 2
    # retry of join after the room filled/started still returns the same seat
    for i in range(2):
        room.join(f"f{i}")
    room.ready_all()
    sr = rid()
    assert room.post(room.host, "start", request_id=sr).status_code == 200
    r3 = room.try_join("재시도", jr)
    assert r3.status_code == 200 and r3.json()["token"] == p.token
    r4 = room.post(room.host, "start", request_id=sr)
    assert r4.status_code == 200 and r4.json()["duplicate"] and r4.json()["state"]["room"]["status"] == "RUNNING"
    assert room.role(p).status_code == 200


def test_create_retry_returns_same_room(client):
    rq = rid()
    b = {"requestId": rq, "scenarioId": SCENARIO, "players": 6, "nickname": "방장"}
    a = client.post("/api/rooms", json=b)
    d = client.post("/api/rooms", json=b)
    assert a.status_code == 201 and d.status_code == 200
    ja, jd = a.json(), d.json()
    for k in ("roomCode", "playerId", "token", "seatNo", "joinUrl"):
        assert ja[k] == jd[k]
    assert jd["duplicate"] is True


# ───────── 항목 8: 버전 ─────────


def test_version_strictly_increases_and_matches_state(mk):
    room = mk.create(4)
    versions = [room.state(room.host)["version"]]

    def snap():
        vs = [room.state(p)["version"] for p in room.players]
        assert len(set(vs)) == 1, vs  # every player sees the same version
        versions.append(vs[0])

    for i in range(3):
        room.join(f"v{i}")
        snap()
    for p in room.players:
        r = room.post(p, "ready", {"ready": True})
        assert r.json()["state"]["version"] == room.state(p)["version"]
        snap()
    room.post(room.players[1], "ready", {"ready": False}); snap()
    room.post(room.players[1], "ready", {"ready": True}); snap()
    room.post(room.host, "transfer-host", {"toPlayerId": room.players[1].id}); snap()
    r = room.post(room.players[1], "start")
    assert r.status_code == 200
    assert r.json()["state"]["version"] == room.state(room.host)["version"]
    snap()
    room.post(room.players[2], "leave"); snap()
    assert all(b > a for a, b in zip(versions, versions[1:])), versions
    # reads and rejected actions do not bump
    v = room.state(room.host)["version"]
    room.state(room.host); room.role(room.host)
    room.post(room.host, "ready", {"ready": True})  # not_in_lobby
    room.try_join("zzz")
    assert room.state(room.host)["version"] == v


def test_polling_monotonic_under_concurrent_actions(app, client):
    room = full_room(client, 6)
    stop = threading.Event()
    seen = []

    def poll():
        with TestClient(app) as c:
            while not stop.is_set():
                seen.append(c.get(f"/api/rooms/{room.code}/state", headers=room.host.h).json()["version"])

    t = threading.Thread(target=poll)
    t.start()
    fanout(app, lambda c, i: c.post(f"/api/rooms/{room.code}/ready", json={"requestId": rid(), "ready": True},
                                    headers=room.players[i % 6].h), n=12)
    stop.set(); t.join(30)
    assert seen and all(b >= a for a, b in zip(seen, seen[1:])), seen
    final = room.state(room.host)
    assert final["version"] >= max(seen)
