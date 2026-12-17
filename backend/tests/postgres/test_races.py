"""합성 4인 방에서 같은 경합과 권한 전환을 두 저장소에 적용한다."""
from contextlib import closing

import pytest

from tests.e2e.harness import Env, G, recv_state, rid, run_threads, wait_for
from tests.e2e.test_ws_reconnect import Socks
from tests.hotspot.test_hotspot import HOT_ROOT


@pytest.fixture(params=["sqlite", "postgresql"])
def race_env(request, tmp_path):
    options = {}
    if request.param == "postgresql":
        options["database_url"] = request.getfixturevalue("pg_url")
    # Env는 Settings를 직접 구성하고 SQLite 파일을 테스트별 임시 폴더에 둔다.
    with closing(Env(tmp_path, HOT_ROOT, **options)) as env:
        if request.param == "postgresql":
            with closing(env.connect()) as db:
                assert db.execute("SELECT current_database()").fetchone()[0]
        yield env


def test_join_over_capacity(race_env):
    client = race_env.client
    created = client.post("/api/rooms", json={
        "requestId": rid(), "scenarioId": "syn-hotspot", "players": 4, "nickname": "방장",
    })
    assert created.status_code == 201
    code = created.json()["roomCode"]

    def join(i):
        return client.post(f"/api/rooms/{code}/join", json={"requestId": rid(), "nickname": f"참가자{i}"})

    replies, errors = run_threads(6, join)
    assert not errors
    assert sorted(r.status_code for r in replies) == [201] * 3 + [409] * 3
    assert all(r.json()["error"]["code"] == "room_full" for r in replies if r.status_code == 409)
    admitted = [created.json()] + [r.json() for r in replies if r.status_code == 201]
    assert sorted(p["seatNo"] for p in admitted) == [1, 2, 3, 4]
    assert len({p["playerId"] for p in admitted}) == 4
    with closing(race_env.connect()) as db:
        rows = db.execute(
            "SELECT p.id, p.seat_no FROM players p JOIN rooms r ON r.id = p.room_id WHERE r.code = ?",
            (code,),
        ).fetchall()
    assert sorted((r["id"], r["seat_no"]) for r in rows) == sorted((p["playerId"], p["seatNo"]) for p in admitted)


def test_hotspot_budget_per_player(race_env):
    g = G.create(race_env, "syn-hotspot", 4)
    index = g.walk_to("r-inv1")["phase"]["roundIndex"]
    players = g.players[:2]

    def detail(player):
        locations = g.state(player)["investigation"]["locations"]
        return next(x["detail"] for x in locations if x["id"] == "atrium")

    for p in players:
        assert g.inv(p, location="atrium").status_code == 200
    refs = [o["ref"] for o in detail(players[0])["objects"]]
    assert len(refs) == 5

    def inspect(i):
        return g.rawpost(players[i % 2], "investigate", {"hotspotRef": refs[i // 2], "roundIndex": index})

    replies, errors = run_threads(2 * len(refs), inspect)
    assert not errors
    for i, p in enumerate(players):
        attempts = replies[i::2]
        assert sorted(r.status_code for r in attempts) == [200] * 3 + [409] * 2
        assert all(r.json()["error"]["code"] == "no_object_charges" for r in attempts if r.status_code == 409)
        checked = {ref for ref, r in zip(refs, attempts) if r.status_code == 200}
        after = detail(p)
        assert after["objectsLeft"] == 0
        assert {o["ref"] for o in after["objects"] if o["checked"]} == checked
        assert g.count("hotspot_checks", "AND player_id = ?", p.id) == 3
    assert g.count("hotspot_checks") == 6


def test_only_one_competing_host_transfer_succeeds(race_env):
    g = G.create(race_env, "syn-hotspot", 4)
    host, *targets = g.players
    version = g.row()["version"]
    replies, errors = run_threads(len(targets), lambda i: g.rawpost(
        host, "transfer-host", {"toPlayerId": targets[i].id}))
    assert not errors
    assert sorted(r.status_code for r in replies) == [200, 403, 403]
    assert all(r.json()["error"]["code"] == "not_host" for r in replies if r.status_code == 403)
    new_host = next(p for p, r in zip(targets, replies) if r.status_code == 200)
    assert g.row()["version"] == version + 1
    assert g.host.id == new_host.id
    assert [p.id for p in g.players if g.state(p)["you"]["isHost"]] == [new_host.id]


def test_host_disconnect_grace_and_permissions(race_env):
    g = G.create(race_env, "syn-hotspot", 4)
    g.walk_to("r-inv1")
    host, _, first, last = g.players
    hub = race_env.hub
    with closing(Socks(g)) as guests:
        guests.open_all([last, first])
        for p in (last, first):
            recv_state(guests.ws[p.id])
        with closing(Socks(g)) as owner:
            owner.open_all([host])
            recv_state(owner.ws[host.id])
            assert wait_for(lambda: g.room_id not in hub._host_pending)
        assert wait_for(lambda: g.room_id in hub._host_pending)
        deadline = hub._host_pending[g.room_id][1] + race_env.settings.host_grace_sec * 1000
        assert hub.evaluate_host_grace(g.room_id, deadline - 1) is None
        assert g.host.id == host.id
        assert hub.evaluate_host_grace(g.room_id, deadline) == first.id
        assert g.host.id == first.id
        assert g.post(host, "pause").status_code == 403
        assert g.post(first, "pause").status_code == 200
        assert g.post(first, "resume").status_code == 200
