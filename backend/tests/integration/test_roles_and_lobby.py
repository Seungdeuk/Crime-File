"""항목 1~3: 4/5/6인 방 역할 배정 불변식, 입장/시작 제한, 재시작·새로고침 후 역할 고정."""
import pytest

from .helpers import create_room, full_room, rid, started_room, variant_json, SCENARIO

PRIVATE_KEYS = {"isCulprit", "culpritBrief", "secrets", "knownFacts", "solution", "tags", "pointsTo", "hash",
                "token", "tokenHash", "token_hash", "recoveryCode", "whereabouts", "goal", "actingNotes"}


def walk_keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from walk_keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk_keys(v)


def role_map(room):
    """player -> (characterId, role card)"""
    out = {}
    for p in room.players:
        r = room.role(p)
        assert r.status_code == 200, r.text
        out[p.id] = r.json()
    return out


def check_invariants(room, size):
    v = variant_json(size)
    cards = role_map(room)
    ids = [c["character"]["id"] for c in cards.values()]
    assert sorted(ids) == sorted(v["cast"]), "every cast character used exactly once"
    culprits = [pid for pid, c in cards.items() if "culpritBrief" in c]
    assert len(culprits) == 1
    assert cards[culprits[0]]["character"]["id"] == v["solution"]["culpritId"]
    for pid, c in cards.items():
        assert "isCulprit" not in c
        if pid != culprits[0]:
            assert "culpritBrief" not in c
    return {p.id: cards[p.id]["character"]["id"] for p in room.players}


@pytest.mark.parametrize("size", [4, 5, 6])
def test_roles_after_start(mk, size):
    room = mk.full(size)
    # before start: role card unavailable, no character in state
    assert room.role(room.host).status_code == 409
    st = room.state(room.host)
    assert st["room"]["status"] == "LOBBY" and st["you"].get("characterId") is None
    assert all(p.get("characterId") is None for p in st["players"])
    room.ready_all()
    room.start()
    mapping = check_invariants(room, size)
    st = room.state(room.host)
    assert st["room"]["status"] == "RUNNING"
    for p in st["players"]:
        assert p["characterId"] == mapping[p["playerId"]]
    assert "phase" in st and st["phase"]["roundIndex"] == 0


@pytest.mark.parametrize("size", [4, 5, 6])
def test_roles_repeat_30_randomization(client, size):
    seen = set()
    for _ in range(30):
        room = started_room(client, size)
        mapping = check_invariants(room, size)
        seen.add(tuple(mapping[p.id] for p in room.players))
    # 30 runs of a random permutation must not all be identical
    assert len(seen) > 1, "role assignment never varies across 30 rooms"


def test_over_capacity_and_started_join(mk):
    room = mk.full(4)
    r = room.try_join("초과")
    assert r.status_code == 409 and r.json()["error"]["code"] == "room_full"
    room.ready_all()
    room.start()
    r = room.try_join("늦음")
    assert r.status_code == 409 and r.json()["error"]["code"] == "room_started"


def test_join_started_not_full_blocked(mk):
    # a started room can never be partially filled, but ABORTED/closed rooms reject joins too
    room = mk.create(4)
    room.post(room.host, "leave")
    r = room.try_join("x")
    assert r.status_code == 409


def test_duplicate_nickname_case_insensitive(mk):
    room = mk.create(5, "Alice")
    for nick in ("alice", "ALICE", " aLiCe ", "Alice"):
        r = room.try_join(nick)
        assert r.status_code == 409 and r.json()["error"]["code"] == "nickname_taken", nick
    room.join("Bob")
    assert room.try_join("bOB").json()["error"]["code"] == "nickname_taken"


def test_invalid_create_params(client):
    def mkroom(**kw):
        b = {"requestId": rid(), "scenarioId": SCENARIO, "players": 5, "nickname": "방장"}
        b.update(kw)
        return client.post("/api/rooms", json=b)
    assert mkroom(scenarioId="nope").status_code == 404
    for n in (3, 7, 0, -1, 100):
        r = mkroom(players=n)
        assert r.status_code == 400 and r.json()["error"]["code"] == "unsupported_players", n
    assert mkroom(players="5").status_code == 422
    assert mkroom(players=5.0).status_code in (400, 422)
    assert mkroom(players=True).status_code in (400, 422)
    assert mkroom(nickname="").status_code == 400
    assert mkroom(nickname="가" * 13).status_code == 400
    assert mkroom(nickname="a\nb").status_code == 400
    assert mkroom(requestId="not-a-uuid").status_code == 422
    assert mkroom(extra=1).status_code == 422
    r = client.post("/api/rooms", json={"scenarioId": SCENARIO, "players": 5, "nickname": "x"})
    assert r.status_code == 422
    # nothing was created by failures
    assert client.get("/api/rooms/ZZZZZZ/preview").status_code == 404


def test_error_format(client):
    r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": "nope", "players": 5, "nickname": "a"})
    j = r.json()
    assert set(j) == {"error"} and set(j["error"]) == {"code", "message"}


def test_start_preconditions(mk):
    room = mk.create(4)
    # not full, not ready
    r = room.post(room.host, "start")
    assert r.status_code == 409 and r.json()["error"]["code"] == "room_not_full"
    for i in range(3):
        room.join(f"n{i}")
    r = room.post(room.host, "start")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_all_ready"
    for p in room.players[:3]:
        room.post(p, "ready", {"ready": True})
    assert room.post(room.host, "start").json()["error"]["code"] == "not_all_ready"
    # non-host with everyone ready
    room.post(room.players[3], "ready", {"ready": True})
    r = room.post(room.players[1], "start")
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_host"
    st = room.state(room.host)
    assert st["room"]["status"] == "LOBBY" and st["canStart"] is True
    assert room.state(room.players[1]).get("canStart") is None
    # un-ready blocks again
    room.post(room.players[2], "ready", {"ready": False})
    assert room.post(room.host, "start").status_code == 409
    assert room.state(room.host)["canStart"] is False


def test_ready_only_in_lobby(mk):
    room = mk.started(4)
    r = room.post(room.host, "ready", {"ready": False})
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_in_lobby"


def test_start_twice_does_not_reassign(mk):
    room = mk.full(5)
    room.ready_all()
    rq = rid()
    r1 = room.post(room.host, "start", request_id=rq)
    assert r1.status_code == 200
    before = {p.id: room.role(p).json() for p in room.players}
    st_before = room.state(room.host)
    # idempotent replay
    r2 = room.post(room.host, "start", request_id=rq)
    assert r2.status_code == 200 and r2.json().get("duplicate") is True
    assert r2.json()["state"]["version"] == st_before["version"]
    # different requestId
    r3 = room.post(room.host, "start")
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "not_in_lobby"
    after = {p.id: room.role(p).json() for p in room.players}
    assert before == after
    assert room.state(room.host)["version"] == st_before["version"]


def test_roles_stable_after_refresh_and_recovery(mk):
    room = mk.started(6)
    before = {p.id: room.role(p).json() for p in room.players}
    for _ in range(3):
        for p in room.players:
            assert room.role(p).json() == before[p.id]
            room.state(p)
    # token recovery keeps the same role
    p = room.players[3]
    code = room.recovery_code(p)
    r = room.recover(p.seat, code)
    assert r.status_code == 200
    from .helpers import P
    p2 = P(r.json()["playerId"], r.json()["token"], p.seat, p.nick)
    assert p2.id == p.id
    assert room.role(p2).json() == before[p.id]
    assert room.state(p2)["you"]["characterId"] == before[p.id]["character"]["id"]


def test_state_players_have_no_private_fields(mk):
    room = mk.started(5)
    for viewer in room.players:
        st = room.state(viewer)
        bad = set(walk_keys(st)) & PRIVATE_KEYS
        assert not bad, bad
        for pl in st["players"]:
            assert set(pl) <= {"playerId", "seatNo", "nickname", "isHost", "ready", "connected", "characterId",
                               "publicName", "job", "age", "publicBio", "publicRelations"}
    lobby = mk.full(4)
    for viewer in lobby.players:
        assert not (set(walk_keys(lobby.state(viewer))) & PRIVATE_KEYS)


def test_preview_no_nicknames(mk):
    room = mk.create(4, "SECRETNICK")
    j = room.client.get(f"/api/rooms/{room.code}/preview").json()
    assert set(j) == {"status", "scenarioTitle", "targetPlayers", "joined"}
    assert "SECRETNICK" not in str(j) and j["joined"] == 1
