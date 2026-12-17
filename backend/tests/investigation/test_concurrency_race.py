"""동시 요청·멱등성·라운드 전환 경쟁."""
import threading
from contextlib import closing

from fastapi.testclient import TestClient

from .helpers import rid


def fanout(app, fn, n):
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
    [t.join(90) for t in ts]
    assert not errs, errs
    return results


def post_inv(c, g, p, body, request_id=None):
    b = {"roundIndex": g.current_round(), **body}
    b["requestId"] = request_id or rid()
    return c.post(f"/api/rooms/{g.code}/investigate", json=b, headers=p.h)


def test_concurrent_distinct_locations_never_exceed_charges(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    locs = ["atrium", "lab", "garden", "vault"] * 3
    res = fanout(g.app, lambda c, i: post_inv(c, g, p, {"locationId": locs[i]}), len(locs))
    codes = sorted(r.status_code for r in res)
    assert set(codes) <= {200, 409}, [r.text for r in res]
    assert len(g.q("SELECT 1 FROM location_visits WHERE player_id = ?", p.id)) == 2
    assert all(r.json()["error"]["code"] == "no_charges" for r in res if r.status_code == 409)
    visited = {v["location_id"] for v in g.q("SELECT location_id FROM location_visits WHERE player_id = ?", p.id)}
    owned_locs = {r["location_id"] for r in g.q("SELECT location_id FROM investigations WHERE player_id = ?", p.id)}
    assert owned_locs == visited
    # 성공한 요청 수 = 서로 다른 두 장소를 고른 요청들 (같은 장소 재요청은 무료로 성공)
    assert {locs[i] for i, r in enumerate(res) if r.status_code == 200} == visited
    assert g.state(p)["investigation"]["chargesLeft"] == 0


def test_concurrent_same_location_different_request_ids_one_charge(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    res = fanout(g.app, lambda c, i: post_inv(c, g, p, {"locationId": "atrium"}), 10)
    assert all(r.status_code == 200 for r in res), [r.text for r in res]
    assert len(g.q("SELECT 1 FROM location_visits WHERE player_id = ?", p.id)) == 1
    assert len(g.my_rows(p)) == 4
    assert g.state(p)["investigation"]["chargesLeft"] == 1


def test_concurrent_same_request_id_runs_once(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    rq = rid()
    res = fanout(g.app, lambda c, i: post_inv(c, g, p, {"locationId": "lab"}, rq), 12)
    assert all(r.status_code == 200 for r in res), [r.text for r in res]
    assert [r.json()["duplicate"] for r in res].count(False) == 1
    assert len(g.q("SELECT 1 FROM location_visits WHERE player_id = ?", p.id)) == 1
    assert len(g.q("SELECT 1 FROM idempotency WHERE scope = ? AND request_id = ?", p.id, rq)) == 1


def test_concurrent_evidence_mode_never_exceeds_charges(ep):
    g = ep
    g.goto("r-inv2")
    p = g.players[0]
    ids = [e["id"] for e in g.variant["evidence"] if "r-inv2" in e["availableRounds"]]
    assert len(ids) >= 5
    res = fanout(g.app, lambda c, i: post_inv(c, g, p, {"evidenceRef": g.ref(ids[i % len(ids)])}), 15)
    assert set(r.status_code for r in res) <= {200, 409}
    assert len(g.my_rows(p)) == 2
    assert g.state(p)["investigation"]["chargesLeft"] == 0


def test_concurrent_players_are_independent(syn):
    g = syn
    g.goto("r-inv1")
    res = fanout(g.app, lambda c, i: post_inv(c, g, g.players[i % 5], {"locationId": ["atrium", "lab"][i // 5]}), 10)
    assert all(r.status_code == 200 for r in res), [r.text for r in res]
    for p in g.players:
        assert len(g.q("SELECT 1 FROM location_visits WHERE player_id = ?", p.id)) == 2
        assert g.state(p)["investigation"]["chargesLeft"] == 0


def test_duplicate_request_id_is_idempotent(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    rq = rid()
    r1 = g.inv(p, "atrium", request_id=rq)
    v = g.q("SELECT version FROM rooms WHERE id = ?", g.room_id)[0]["version"]
    r2 = g.inv(p, "atrium", request_id=rq)
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["duplicate"] is False and r2.json()["duplicate"] is True
    assert g.q("SELECT version FROM rooms WHERE id = ?", g.room_id)[0]["version"] == v
    assert g.state(p)["investigation"]["chargesLeft"] == 1


def test_same_request_id_different_body_409_without_effect(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    rq = rid()
    assert g.inv(p, "atrium", request_id=rq).status_code == 200
    r = g.inv(p, "lab", request_id=rq)
    assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_key_reuse"
    assert len(g.q("SELECT 1 FROM location_visits WHERE player_id = ?", p.id)) == 1


def test_failed_request_is_not_recorded_so_retry_can_succeed(syn):
    g = syn
    p = g.players[0]
    rq = rid()
    assert g.inv(p, "atrium", request_id=rq).status_code == 409  # 아직 조사 단계가 아님
    assert g.q("SELECT 1 FROM idempotency WHERE scope = ? AND request_id = ?", p.id, rq) == []
    g.goto("r-inv1")
    r = g.inv(p, "atrium", request_id=rq)
    assert r.status_code == 200 and r.json()["duplicate"] is False


def test_round_transition_rejects_without_charge(syn):
    g = syn
    p = g.players[0]
    g.goto("r-inv1")
    with_end = g.clock.now_ms() + 1000
    with closing(g.ctx.connect()) as c:
        c.execute("UPDATE rooms SET ends_at = ? WHERE id = ?", (with_end, g.room_id))
    assert g.inv(p, "garden").status_code == 200  # 아직 시간 안
    g.clock.advance(1500)  # 라운드 시간이 지났다 → ensure_current 가 먼저 전이시킨다
    r = g.inv(p, "atrium")  # 화면에 있던(지난) 라운드의 요청
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_round"
    r = g.post(p, "investigate", {"locationId": "atrium", "roundIndex": g.round_index("r-talk1")})  # 새 라운드(토론)를 보낸 요청
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_investigation_stage"
    assert [v["location_id"] for v in g.q("SELECT location_id FROM location_visits WHERE player_id = ?", p.id)] == ["garden"]
    st = g.state(p)
    assert st["phase"]["roundId"] == "r-talk1" and "investigation" not in st
    # 전이된 뒤 다음 조사 라운드에서는 새 횟수로 정상 동작하고 이전 라운드 횟수에 영향이 없다
    g.goto("r-inv2")
    assert g.inv(p, "atrium").status_code == 200
    assert g.state(p)["investigation"]["chargesLeft"] == 1


def test_late_request_for_old_round_never_deducts_new_round(syn):
    g = syn
    p = g.players[0]
    g.goto("r-inv1")
    with closing(g.ctx.connect()) as c:
        c.execute("UPDATE rooms SET ends_at = ? WHERE id = ?", (g.clock.now_ms() + 100, g.room_id))
    g.clock.advance(500)
    before = g.q("SELECT COUNT(*) AS n FROM location_visits")[0]["n"]
    for loc in ("vault", "atrium"):
        assert g.inv(p, loc).status_code == 409
    assert g.q("SELECT COUNT(*) AS n FROM location_visits")[0]["n"] == before == 0
    assert g.my_rows(p) == []


def test_share_during_transition_follows_new_stage(syn):
    g = syn
    p = g.players[0]
    g.goto("r-inv1")
    g.inv(p, "atrium")
    ref = g.state(p)["evidence"]["mine"][0]["ref"]
    with closing(g.ctx.connect()) as c:
        c.execute("UPDATE rooms SET ends_at = ? WHERE id = ?", (g.clock.now_ms() + 100, g.room_id))
    g.clock.advance(500)  # 조사 -> 토론 으로 전이되어도 공유는 허용되는 단계
    assert g.share(p, ref).status_code == 200
    assert g.q("SELECT round_id FROM shared_evidence")[0]["round_id"] == "r-talk1"
