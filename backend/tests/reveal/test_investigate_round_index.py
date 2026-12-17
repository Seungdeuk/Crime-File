"""조사 요청의 roundIndex: 지연 요청 차단, 멱등, 타이머·전원 동의와의 동시성."""
import threading
from contextlib import closing

from fastapi.testclient import TestClient

from tests.investigation.helpers import EP00, EP00_ROOT, make_env, new_game

from .support import env, game, rid


def inv(g, p, round_index, request_id=None, **target):
    if round_index is None:  # 도우미가 채우지 않도록 직접 보낸다
        return g.client.post(f"/api/rooms/{g.code}/investigate", json={"requestId": request_id or rid(), **target}, headers=p.h)
    return g.post(p, "investigate", {"roundIndex": round_index, **target}, request_id)


def rows(g, p):
    return len(g.q("SELECT 1 FROM location_visits WHERE player_id = ?", p.id)), len(g.my_rows(p))


def test_round_index_is_required_and_strict(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto("r-inv1")
        p = g.players[0]
        for bad in (None, "3", 3.0, -1, True):
            r = inv(g, p, bad, locationId="lab")
            assert r.status_code == 422, (bad, r.status_code, r.text)
        assert rows(g, p) == (0, 0)


def test_stale_round_never_charges_next_round(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        p = g.players[0]
        old = g.round_index("r-inv1")
        for target in ("r-inv2", "r-talk1", "r-vote"):  # 조사→조사 직행 포함
            g.goto(target)
            r = inv(g, p, old, locationId="lab")
            assert r.status_code == 409 and r.json()["error"]["code"] == "stale_round", (target, r.text)
        g.goto("r-inv2")
        assert inv(g, p, old, locationId="atrium").status_code == 409
        assert rows(g, p) == (0, 0)
        assert g.state(p)["investigation"]["chargesLeft"] == 2
        # 미래 라운드 번호도 거절
        assert inv(g, p, g.round_index("r-inv2") + 1, locationId="lab").status_code == 409


def test_replay_after_round_moved_is_duplicate(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto("r-inv1")
        p, req = g.players[0], rid()
        old = g.round_index("r-inv1")
        assert inv(g, p, old, req, locationId="lab").json()["duplicate"] is False
        before = rows(g, p)
        g.goto("r-inv2")
        r = inv(g, p, old, req, locationId="lab")
        assert r.status_code == 200 and r.json()["duplicate"] is True and rows(g, p) == before
        # 같은 requestId 를 다른 roundIndex 로 재사용하면 충돌
        assert inv(g, p, g.round_index("r-inv2"), req, locationId="lab").status_code == 409


def test_timer_expiry_and_requests_race(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto("r-inv1")
        old = g.round_index("r-inv1")
        clock.advance(3_600_001)  # 마감 시각이 지난 상태에서 한꺼번에 도착
        results = []

        def go(p, loc):
            results.append(inv(g, p, old, locationId=loc))

        ts = [threading.Thread(target=go, args=(p, loc)) for p in g.players for loc in ("lab", "atrium")]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert all(r.status_code == 409 for r in results), [r.status_code for r in results]
        assert not g.q("SELECT 1 FROM location_visits WHERE room_id = ?", g.room_id)


def test_all_ready_consent_and_investigate_race(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto("r-inv2")  # all_ready 조사 라운드
        old = g.round_index("r-inv2")
        for p in g.players[:-1]:
            assert g.post(p, "round/ready", {"roundIndex": old}).status_code == 200
        out = []
        last = g.players[-1]
        ts = [threading.Thread(target=lambda: out.append(("ready", g.post(last, "round/ready", {"roundIndex": old}))))]
        ts += [threading.Thread(target=lambda p=p: out.append(("inv", inv(g, p, old, locationId="lab")))) for p in g.players]
        [t.start() for t in ts]
        [t.join() for t in ts]
        for kind, r in out:
            assert r.status_code in (200, 409), (kind, r.text)
        # 성공한 조사는 모두 r-inv2 에 기록되고 다음 라운드 기록은 없다
        assert {x["round_id"] for x in g.q("SELECT round_id FROM location_visits WHERE room_id = ?", g.room_id)} <= {"r-inv2"}
        ok = sum(1 for k, r in out if k == "inv" and r.status_code == 200)
        assert len(g.q("SELECT 1 FROM location_visits WHERE room_id = ?", g.room_id)) == ok


def test_evidence_mode_requires_round_index_too(tmp_path):
    app, clock = make_env(tmp_path, EP00_ROOT, "ep")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "ep00-lost-trophy", EP00, 4)
        rnd = next(r for r in g.scen["rounds"] if r["type"] == "investigation")
        g.goto(rnd["id"])
        p = g.players[0]
        card = g.state(p)["investigation"]["locations"][0]["cards"][0]
        old = g.round_index(rnd["id"])
        assert inv(g, p, None, evidenceRef=card["ref"]).status_code == 422
        assert inv(g, p, old + 1, evidenceRef=card["ref"]).status_code == 409
        assert not g.my_rows(p)
        assert inv(g, p, old, evidenceRef=card["ref"]).status_code == 200
        assert len(g.my_rows(p)) == 1
