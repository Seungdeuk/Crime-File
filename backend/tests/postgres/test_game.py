"""격리된 PostgreSQL에서 실제 게임 API와 WS를 검증한다. 합성 4인 자료 전용."""
from contextlib import closing

import pytest

from app.settings import ManualClock, Settings
from tests.e2e.harness import SECRET, SYN_ROOT, Env, G, recv_state, rid, run_threads, wait_for
from tests.e2e.test_restart import snap
from tests.e2e.test_ws_reconnect import Socks, norm_nc


@pytest.fixture
def game(pg_url, tmp_path):
    clock = ManualClock()
    settings = Settings(
        database_url=pg_url, db_path=":memory:", scenario_roots=[SYN_ROOT], server_secret=SECRET,
        clock=clock, ticker_enabled=False, public_base_url="https://game.example.test",
    )
    instances = []
    try:
        env = Env(tmp_path, SYN_ROOT, settings=settings, clock=clock, registry=instances)
        # 설정 누락으로 다른 DB에 연결하면 테스트를 통과할 수 없다.
        with closing(env.connect()) as db:
            assert db.execute("SELECT current_database()").fetchone()[0]
        assert env.client.get("/api/health").status_code == 200
        yield G.create(env, "syn-location", 4)
    finally:
        for env in reversed(instances):
            env.close()


def _replay_all(g, path, bodies):
    """각 좌석의 같은 요청을 두 번씩 동시에 보낸 뒤 모든 응답을 누출 검사한다."""
    ids = [rid() for _ in g.players]
    n = len(ids)
    assert len(bodies) == n

    def send(i):
        seat = i % n
        return g.rawpost(g.players[seat], path, bodies[seat], request_id=ids[seat])

    replies, errors = run_threads(2 * n, send)
    assert not errors
    for i, player in enumerate(g.players):
        pair = replies[i::n]
        for response in pair:
            assert response.status_code == 200
            g.leaks.check(player, path, response.text, response.headers["content-type"])
        assert sorted(r.json()["duplicate"] for r in pair) == [False, True]


def test_game_ws_privacy_reconnect_and_application_restart(game):
    g = game
    guest = g.players[1]
    assert len(set(g.char_of.values())) == 4
    for p in g.players:
        assert g.role(p)["character"]["id"] == g.char_of[p.id]
    assert g.get(None, "me/role").status_code == 401
    g.walk_to("r-inv1")
    with closing(Socks(g)) as sockets:
        sockets.open_all()
        assert wait_for(lambda: len(g.env.hub.presence(g.room_id)) == 4)
        version = g.row()["version"]
        index = g.phase()["roundIndex"]
        _replay_all(g, "investigate", [
            {"locationId": place, "roundIndex": index} for place in ("garden", "atrium", "vault", "lab")
        ])
        assert g.row()["version"] == version + 4
        assert g.count("location_visits") == 4
        sockets.compare()
        private = g.state(guest)["evidence"]
        photo = next(c for c in private["mine"] if c["content"].get("image"))
        urls = [photo["content"]["image"]["url"], private["places"][0]["detailImage"]["url"]]
        for url in urls:
            ok = g.client.get(url, headers=guest.h)
            assert ok.status_code == 200 and ok.content.startswith(b"\x89PNG")
            assert "no-store" in ok.headers["cache-control"]
            assert g.client.get(url).status_code == 401
            for other in g.players:
                if other.id != guest.id:
                    assert g.client.get(url, headers=other.h).status_code == 404
        assert g.share(g.host, photo["ref"]).status_code == 404
        assert g.post(guest, "me/notes", {"text": "SENTINEL_NOTE_PG", "baseRev": 0}).status_code == 200
        assert g.post(guest, "me/star", {"ref": photo["ref"], "starred": True}).status_code == 200
        assert not g.board(g.host)["note"] and not g.board(g.host)["starred"]
        assert g.share(guest, photo["ref"]).status_code == 200
        sockets.compare()
        assert g.client.get(urls[0], headers=g.host.h).status_code == 200
        assert g.client.get(urls[1], headers=g.host.h).status_code == 404

    before = [snap(g, p) for p in g.players]
    g.clock.advance(3_600_000)
    g.rebind(g.env.restart())
    assert before == [snap(g, p) for p in g.players]
    assert g.row()["ends_at"] == g.clock.now_ms() + g.env.settings.restart_grace_sec * 1000
    with closing(Socks(g)) as sockets:
        sockets.open_all()
        for p in g.players:
            assert norm_nc(recv_state(sockets.ws[p.id])) == norm_nc(g.state(p))
        g.step()
        sockets.compare()


def test_competing_requests_timing_and_vote(game):
    g = game
    first = g.walk_to("r-inv1")
    index = first["phase"]["roundIndex"]
    places = ("atrium", "lab", "garden", "vault")
    replies, errors = run_threads(len(places), lambda i: g.rawpost(
        g.players[0], "investigate", {"locationId": places[i], "roundIndex": index}))
    assert not errors
    assert sorted(r.status_code for r in replies) == [200, 200, 409, 409]
    assert all(r.json()["error"]["code"] == "no_charges" for r in replies if r.status_code == 409)
    assert g.count("location_visits") == 2
    assert g.state(g.host)["investigation"]["chargesLeft"] == 0

    previous = g.row()["phase_seq"]
    g.clock.advance(first["phase"]["endsAt"] - g.clock.now_ms())
    states, errors = run_threads(4, lambda i: g.rawget(g.players[i], "state"))
    assert not errors
    assert all(r.status_code == 200 and r.json()["phase"]["roundId"] == "r-talk1" for r in states)
    assert g.row()["phase_seq"] == previous + 1
    stale = g.post(g.players[1], "investigate", {"locationId": "lab", "roundIndex": index})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_round"
    assert g.count("location_visits") == 2

    g.walk_to("r-vote")
    previous = g.row()["phase_seq"]
    # 3대 1의 확정 투표로 재투표 경로와 분리한다.
    _replay_all(g, "vote", [{"target": g.char_of[g.players[seat].id]} for seat in (1, 0, 0, 0)])
    assert g.count("votes") == 4
    assert g.count("events", "AND type = 'vote_closed'") == 1
    assert g.row()["phase_seq"] == previous + 1
    assert g.row()["status"] == "RESULT"
    assert g.walk_to_finished()["result"]["final"] is True
    assert all(g.state(p)["room"]["status"] == "FINISHED" for p in g.players)
    seqs = g.q("SELECT seq FROM events WHERE room_id = ? ORDER BY seq", g.room_id)
    assert [row["seq"] for row in seqs] == list(range(1, len(seqs) + 1))
