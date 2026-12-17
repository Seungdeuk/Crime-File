"""수락 3 — 동시성. 실제 SQLite 파일(db_path)과 실제 스레드로 HTTP 요청을 동시에 보낸다. 시계는 ManualClock.

불변식: 조사 횟수 초과 없음, UNIQUE 위반 없음(500 없음), rooms.version 단조 증가, 전이는 한 번.
"""
import threading

import pytest

from . import flows
from .harness import G, run_threads

LOCS1 = ["atrium", "lab", "garden", "vault"]


def assert_db_sane(g: G):
    g.env.integrity()
    assert g.q("SELECT 1 FROM investigations GROUP BY player_id, evidence_id HAVING COUNT(*) > 1") == []
    assert g.q("SELECT 1 FROM location_visits GROUP BY player_id, round_id, location_id HAVING COUNT(*) > 1") == []
    assert g.q("SELECT 1 FROM votes GROUP BY room_id, vote_round, voter_id HAVING COUNT(*) > 1") == []
    assert g.q("SELECT 1 FROM shared_evidence GROUP BY room_id, evidence_id HAVING COUNT(*) > 1") == []
    seqs = [r["seq"] for r in g.q("SELECT seq FROM events WHERE room_id = ? ORDER BY seq", g.room_id)]
    assert seqs == list(range(1, len(seqs) + 1))


class Observer:
    """동시 작업 중 GET /state 를 계속 읽어 version 이 단조 증가하는지 본다."""

    def __init__(self, g: G, p):
        self.g, self.p, self.versions, self.stop, self.errs = g, p, [], threading.Event(), []
        self.t = threading.Thread(target=self.run)

    def run(self):
        while not self.stop.is_set():
            r = self.g.rawget(self.p, "state")
            if r.status_code != 200:
                self.errs.append(r.status_code)
            else:
                self.versions.append(r.json()["version"])

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *a):
        self.stop.set()
        self.t.join(30)
        assert not self.errs, self.errs
        assert self.versions == sorted(self.versions), "rooms.version went backwards"


def started_inv1(env, size=5):
    g = G.create(env, "syn-location", size)
    g.walk_to("r-inv1")
    return g


def test_same_player_parallel_investigate_never_exceeds_charges(syn_env):
    g = started_inv1(syn_env, 5)
    v0 = g.row()["version"]
    jobs = [(p, loc) for p in g.players for loc in LOCS1]

    with Observer(g, g.players[0]) as ob:
        out, errs = run_threads(len(jobs), lambda i: g.rawpost(jobs[i][0], "investigate", {"locationId": jobs[i][1]}))
    assert not errs, errs
    codes = [r.status_code for r in out]
    assert set(codes) <= {200, 409}, codes
    for p in g.players:
        mine = [r for (pp, _), r in zip(jobs, out) if pp.id == p.id]
        assert sorted(r.status_code for r in mine) == [200, 200, 409, 409]
        assert all(r.json()["error"]["code"] == "no_charges" for r in mine if r.status_code == 409)
        assert g.count("location_visits", "AND player_id = ?", p.id) == 2
        locs = {r["location_id"] for r in g.q("SELECT location_id FROM location_visits WHERE player_id = ?", p.id)}
        rows = g.q("SELECT evidence_id FROM investigations WHERE player_id = ?", p.id)
        assert len(rows) == sum(len(flows.ev_ids_for(g, l, "r-inv1")) for l in locs)
        st = g.state(p)
        assert st["investigation"]["chargesLeft"] == 0
    assert g.row()["version"] - v0 == 10  # 성공한 선택 10건 = 버전 +10 (유실·중복 증가 없음)
    assert_db_sane(g)


def test_same_player_same_location_different_request_ids(syn_env):
    g = started_inv1(syn_env, 5)
    p = g.players[1]
    v0 = g.row()["version"]
    out, errs = run_threads(8, lambda i: g.rawpost(p, "investigate", {"locationId": "atrium"}))
    assert not errs, errs
    assert [r.status_code for r in out] == [200] * 8
    assert g.count("location_visits", "AND player_id = ?", p.id) == 1
    assert len(g.q("SELECT 1 FROM investigations WHERE player_id = ?", p.id)) == 4
    assert g.row()["version"] - v0 == 1  # 첫 선택만 상태를 바꾼다
    assert g.state(p)["investigation"]["chargesLeft"] == 1
    assert_db_sane(g)


def test_same_player_same_request_id_is_processed_once(syn_env):
    g = started_inv1(syn_env, 5)
    p = g.players[2]
    v0 = g.row()["version"]
    from .harness import rid
    same = rid()
    out, errs = run_threads(8, lambda i: g.rawpost(p, "investigate", {"locationId": "lab"}, request_id=same))
    assert not errs, errs
    assert [r.status_code for r in out] == [200] * 8
    dups = sorted(r.json()["duplicate"] for r in out)
    assert dups == [False] + [True] * 7
    assert all("state" in r.json() for r in out)
    assert g.count("location_visits", "AND player_id = ?", p.id) == 1
    assert g.row()["version"] - v0 == 1
    assert_db_sane(g)


def test_same_request_id_with_different_body_is_rejected(syn_env):
    g = started_inv1(syn_env, 4)
    p = g.players[0]
    from .harness import rid
    same = rid()
    assert g.rawpost(p, "investigate", {"locationId": "atrium"}, request_id=same).status_code == 200
    r = g.rawpost(p, "investigate", {"locationId": "lab"}, request_id=same)
    assert r.status_code in (409, 422), (r.status_code, r.text)
    assert g.count("location_visits", "AND player_id = ?", p.id) == 1


def test_concurrent_votes_close_exactly_once(syn_env):
    g = G.create(syn_env, "syn-location", 6)
    g.walk_to("r-vote")
    cul = g.culprit_id
    non = [g.char_of[p.id] for p in g.non_culprits()]
    plan = {g.char_of[p.id]: cul for p in g.players}
    plan[cul] = non[0]
    seq0 = g.row()["phase_seq"]
    with Observer(g, g.players[0]) as ob:
        out, errs = run_threads(6, lambda i: g.rawpost(g.players[i], "vote", {"target": plan[g.char_of[g.players[i].id]]}))
    assert not errs, errs
    assert [r.status_code for r in out] == [200] * 6
    row = g.row()
    assert row["status"] == "RESULT" and row["reveal_step"] == 1 and row["winner"] == "suspects"
    assert row["phase_seq"] == seq0 + 1
    assert g.count("votes") == 6
    assert g.count("events", "AND type = 'vote_closed'") == 1
    assert_db_sane(g)


def test_concurrent_votes_same_player_and_conflicting_targets(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-vote")
    a, b = g.players[0], g.players[1]
    ca, cb = g.char_of[a.id], g.char_of[b.id]
    targets = [c for c in g.variant["cast"] if c not in (ca, cb)][:2]
    # 같은 대상 6번 (서로 다른 requestId)
    out, errs = run_threads(6, lambda i: g.rawpost(a, "vote", {"target": targets[0]}))
    assert not errs and [r.status_code for r in out] == [200] * 6
    assert sorted(r.json()["duplicate"] for r in out) == [False] + [True] * 5
    # 다른 대상을 번갈아 (한 명만 이긴다)
    out, errs = run_threads(8, lambda i: g.rawpost(b, "vote", {"target": targets[i % 2]}))
    assert not errs
    rows = g.q("SELECT target_character_id FROM votes WHERE voter_id = ?", b.id)
    assert len(rows) == 1
    winner = rows[0]["target_character_id"]
    for i, r in enumerate(out):
        if targets[i % 2] == winner:
            assert r.status_code == 200, r.text
        else:
            assert r.status_code == 409 and r.json()["error"]["code"] == "already_voted"
    assert g.count("votes") == 2
    assert_db_sane(g)


def test_concurrent_ready_presses_advance_exactly_one_step(syn_env):
    g = G.create(syn_env, "syn-location", 6)
    g.connect_all()
    seq0 = g.row()["phase_seq"]
    jobs = [p for p in g.players for _ in range(2)]
    with Observer(g, g.players[0]):
        out, errs = run_threads(len(jobs), lambda i: g.rawpost(jobs[i], "round/ready"))
    assert not errs, errs
    assert set(r.status_code for r in out) <= {200, 409}
    for r in out:
        if r.status_code == 409:
            assert r.json()["error"]["code"] == "not_ready_stage"
    assert any(r.status_code == 200 for r in out)
    row = g.row()
    assert row["round_index"] == 1  # r-brief (timer) — 한 칸만 전진
    assert g.count("events", "AND type = 'advanced'") == 1
    assert row["phase_seq"] == seq0 + 1
    assert_db_sane(g)


def test_many_state_gets_at_deadline_transition_once(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    ends = g.row()["ends_at"]
    g.clock._now = ends
    seq0, v0 = g.row()["phase_seq"], g.row()["version"]
    out, errs = run_threads(24, lambda i: g.rawget(g.players[i % 5], "state"))
    assert not errs, errs
    assert [r.status_code for r in out] == [200] * 24
    assert {r.json()["phase"]["roundId"] for r in out} == {"r-brief"}
    row = g.row()
    assert row["round_index"] == 1 and row["phase_seq"] == seq0 + 1 and row["version"] == v0 + 1
    assert g.count("events", "AND type = 'advanced'") == 1
    # 같은 시각에 tick 과 GET 이 섞여도 한 번 뿐 (새 단계의 종료 시각은 미래)
    g.clock._now = row["ends_at"]
    from app.services import game

    def f(i):
        if i % 2:
            return game.tick_all(g.ctx)
        return g.rawget(g.players[0], "state").status_code

    out, errs = run_threads(12, f)
    assert not errs, errs
    assert g.row()["round_index"] == 2 and g.count("events", "AND type = 'advanced'") == 2
    assert_db_sane(g)


def test_investigate_racing_with_round_transition(syn_env):
    g = started_inv1(syn_env, 5)
    ends = g.row()["ends_at"]
    p = g.players[0]
    g.clock._now = ends - 1
    assert g.rawpost(p, "investigate", {"locationId": "atrium"}).status_code == 200  # 마감 1ms 전은 성공
    g.clock._now = ends  # 마감 시각 정각 = 이미 라운드 전환 대상
    jobs = [(q, loc) for q in g.players[1:] for loc in ("atrium", "lab")]

    def f(i):
        if i < len(jobs):
            return g.rawpost(jobs[i][0], "investigate", {"locationId": jobs[i][1]})
        return g.rawget(g.players[0], "state")

    with Observer(g, p):
        out, errs = run_threads(len(jobs) + 6, f)
    assert not errs, errs
    inv_out = out[:len(jobs)]
    # sent for the previous round: stale_round (a request that read the new round number is refused by the stage check)
    assert all(r.status_code == 409 and r.json()["error"]["code"] in ("stale_round", "not_investigation_stage")
               for r in inv_out), [r.text for r in inv_out]
    assert all(r.status_code == 200 for r in out[len(jobs):])
    for q in g.players[1:]:
        assert g.count("location_visits", "AND player_id = ?", q.id) == 0
        assert g.count("investigations", "AND player_id = ?", q.id) == 0
    assert g.row()["round_index"] == 4  # r-talk1 — 정확히 한 칸만 전진
    assert g.state(p)["phase"]["roundId"] == "r-talk1"
    late = g.rawpost(g.players[1], "investigate", {"locationId": "atrium", "roundIndex": 3})
    assert late.status_code == 409 and late.json()["error"]["code"] == "stale_round"
    now = g.rawpost(g.players[1], "investigate", {"locationId": "atrium", "roundIndex": 4})
    assert now.status_code == 409 and now.json()["error"]["code"] == "not_investigation_stage"
    assert g.count("investigations", "AND player_id = ?", g.players[1].id) == 0
    assert g.count("location_visits", "AND player_id = ?", p.id) == 1  # 마감 전 선택은 유지
    assert_db_sane(g)


def test_investigate_evidence_mode_parallel(ep_env):
    g = G.create(ep_env, "ep00-lost-trophy", 5)
    g.walk_to("r-inv1")
    ch = flows.round_charges(g, "r-inv1")
    s = g.state(g.players[0])
    refs = [c["ref"] for l in s["investigation"]["locations"] for c in l["cards"]]
    assert len(refs) >= 3
    p = g.players[0]
    out, errs = run_threads(len(refs), lambda i: g.rawpost(p, "investigate", {"evidenceRef": refs[i]}))
    assert not errs
    assert sorted(r.status_code for r in out) == sorted([200] * ch + [409] * (len(refs) - ch))
    assert g.count("investigations", "AND player_id = ? AND round_id = 'r-inv1'", p.id) == ch
    # 같은 카드 6번 (다른 requestId): 새 카드 1장만 차감
    q = g.players[1]
    out, errs = run_threads(6, lambda i: g.rawpost(q, "investigate", {"evidenceRef": refs[0]}))
    assert not errs and [r.status_code for r in out] == [200] * 6
    assert g.count("investigations", "AND player_id = ?", q.id) == 1
    assert g.state(q)["investigation"]["chargesLeft"] == ch - 1
    assert_db_sane(g)


def test_parallel_share_same_evidence_once(syn_env):
    g = started_inv1(syn_env, 5)
    p = g.players[0]
    assert g.rawpost(p, "investigate", {"locationId": "atrium"}).status_code == 200
    ref = g.state(p)["evidence"]["mine"][0]["ref"]
    v0 = g.row()["version"]
    out, errs = run_threads(8, lambda i: g.rawpost(p, "evidence/share", {"evidenceRef": ref}))
    assert not errs and [r.status_code for r in out] == [200] * 8
    assert g.count("shared_evidence") == 1
    assert g.row()["version"] - v0 == 1
    assert_db_sane(g)


def test_concurrent_games_in_one_db_do_not_interfere(syn_env):
    """같은 DB 파일에서 방 4개가 동시에 진행된다 (방별 락·phase_seq 독립)."""
    gs = [G.create(syn_env, "syn-location", 4) for _ in range(4)]
    for g in gs:
        g.connect_all()
    out, errs = run_threads(4, lambda i: [gs[i].ready(p).status_code for p in gs[i].players])
    assert not errs, errs
    assert all(codes == [200] * 4 for codes in out)
    for g in gs:
        assert g.row()["round_index"] == 1
        assert_db_sane(g)
