"""수락 7 — 투표: 자기 투표/비후보 차단, 기권, 멱등, 확정(다른 대상 409), 결과 공개 전 득표 비노출."""
import json

import pytest

from . import flows
from .harness import G, SYN_ROOT, copy_scenario, rid, walk_keys

RESULT_KEYS = {"counts", "ballots", "accusedId", "culpritId", "winner", "truth", "result"}
VOTE_KEYS = {"voteRound", "candidates", "youVoted", "youTarget", "votedCount", "total"}


def at_vote(env, size=5):
    g = G.create(env, "syn-location", size)
    g.walk_to("r-vote")
    return g


def err(r):
    return r.json()["error"]["code"]


def test_validation_errors_and_unauthenticated(syn_env):
    g = at_vote(syn_env)
    p = g.players[0]
    me = g.char_of[p.id]
    other = next(c for c in g.variant["cast"] if c != me)
    assert g.client.post(f"/api/rooms/{g.code}/vote", json={"requestId": rid(), "target": other}).status_code == 401
    assert g.post(p, "vote", {"target": other}, token="bad.token").status_code == 401
    r = g.vote(p, me)  # 자기 자신
    assert r.status_code == 400 and err(r) == "invalid_target"
    for bad in ("nobody", "", "foxtrot" if "foxtrot" not in g.variant["cast"] else "zzz", other.upper()):
        r = g.vote(p, bad)
        assert r.status_code == 400 and err(r) == "invalid_target", bad
    assert g.client.post(f"/api/rooms/{g.code}/vote", json={"requestId": rid()}, headers=p.h).status_code == 422  # target 필수
    assert g.post(p, "vote", {"target": 5}).status_code == 422
    assert g.post(p, "vote", {"target": other, "extra": 1}).status_code == 422
    assert g.client.post(f"/api/rooms/{g.code}/vote", json={"target": other}, headers=p.h).status_code == 422  # requestId 필수
    # 잘못된 투표는 상태를 바꾸지 않는다
    assert g.count("votes") == 0
    v = g.state(p)["vote"]
    assert v["youVoted"] is False and v["votedCount"] == 0
    r = g.vote(p, other)  # 이제 정상 투표 가능 (거절된 요청이 확정되지 않았다)
    assert r.status_code == 200 and r.json()["duplicate"] is False


def test_vote_is_final_idempotent_resend_and_conflict(syn_env):
    g = at_vote(syn_env)
    p = g.players[0]
    me = g.char_of[p.id]
    a, b = [c for c in g.variant["cast"] if c != me][:2]
    rq = rid()
    r = g.vote(p, a, request_id=rq)
    assert r.status_code == 200 and r.json()["duplicate"] is False
    assert r.json()["state"]["vote"]["youTarget"] == a and r.json()["state"]["vote"]["votedCount"] == 1
    r = g.vote(p, a, request_id=rq)  # 같은 requestId
    assert r.status_code == 200 and r.json()["duplicate"] is True
    r = g.vote(p, a)  # 같은 대상, 새 requestId
    assert r.status_code == 200 and r.json()["duplicate"] is True
    r = g.vote(p, b)  # 다른 대상
    assert r.status_code == 409 and err(r) == "already_voted"
    r = g.vote(p, None)  # 기권으로 번복도 불가
    assert r.status_code == 409 and err(r) == "already_voted"
    assert g.count("votes") == 1 and g.q("SELECT target_character_id AS t FROM votes")[0]["t"] == a
    assert g.state(p)["vote"]["youTarget"] == a and g.state(p)["vote"]["votedCount"] == 1


def test_abstain_is_explicit_final_and_recorded(syn_env):
    g = at_vote(syn_env)
    p, q = g.players[0], g.players[1]
    r = g.vote(p, None)
    assert r.status_code == 200 and r.json()["duplicate"] is False
    v = r.json()["state"]["vote"]
    assert v["youVoted"] is True and "youTarget" not in v and v["votedCount"] == 1
    assert g.vote(p, None).json()["duplicate"] is True
    other = next(c for c in g.variant["cast"] if c != g.char_of[p.id])
    r = g.vote(p, other)
    assert r.status_code == 409 and err(r) == "already_voted"
    rows = g.q("SELECT target_character_id AS t FROM votes WHERE voter_id = ?", p.id)
    assert rows == [{"t": None}]
    # 다른 사람에게는 누가 기권했는지도 안 보인다
    v2 = g.state(q)["vote"]
    assert v2["votedCount"] == 1 and v2["youVoted"] is False and "youTarget" not in v2


def test_not_vote_stage_before_and_after(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    p = g.players[0]
    other = next(c for c in g.variant["cast"] if c != g.char_of[p.id])
    for rid_ in ("r-read", "r-inv1", "r-talk2"):
        g.walk_to(rid_)
        r = g.vote(p, other)
        assert r.status_code == 409 and err(r) == "not_vote_stage", rid_
    g.walk_to("r-vote")
    cul = g.culprit_id
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = g.char_of[g.non_culprits()[0].id]
    flows.cast_votes(g, plan, vote_round=1)
    assert g.row()["status"] == "RESULT"
    r = g.vote(p, other)
    assert r.status_code == 409 and err(r) == "not_vote_stage"
    assert g.count("votes") == 4


def test_tallies_absent_from_every_response_until_result_step1(syn_env):
    g = at_vote(syn_env, 6)
    cul = g.culprit_id
    non = [g.char_of[p.id] for p in g.non_culprits()]
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = non[0]
    items = list(plan.items())
    start = len(g.responses)
    for voter, target in items[:-1]:
        r = g.vote(g.by_char(voter), target)
        assert r.status_code == 200
        assert not (walk_keys(r.json()) & RESULT_KEYS)
        for q in g.players:
            s = g.state(q)
            assert not (walk_keys(s) & RESULT_KEYS)
            assert set(s["vote"]) <= VOTE_KEYS
            if q.id != g.by_char(voter).id and not s["vote"]["youVoted"]:
                assert "youTarget" not in s["vote"]
            for pl in s["players"]:  # 누가 투표했는지도 플레이어 목록에 없다
                assert not (set(pl) & {"voted", "vote", "target", "youVoted", "votedCount"})
    # 이 시점까지의 모든 응답에서 지목 정보는 투표자 본인의 youTarget 뿐이다
    for pid, path, text in g.responses[start:]:
        o = json.loads(text)
        st = o.get("state", o)
        if isinstance(st, dict) and "vote" in st:
            v = st["vote"]
            if "youTarget" in v:
                voter = next(p for p in g.players if p.id == pid)
                assert plan[g.char_of[voter.id]] == v["youTarget"]
    # 마지막 투표로 마감 -> RESULT 1단계부터 득표 공개
    voter, target = items[-1]
    r = g.vote(g.by_char(voter), target)
    s = r.json()["state"]
    assert s["room"]["status"] == "RESULT" and s["result"]["step"] == 1
    assert {c["characterId"]: c["count"] for c in s["result"]["counts"]} == flows.tally(plan, g.variant["cast"])
    assert "vote" not in s  # 투표 단계가 끝났다
    for q in g.players:
        assert g.state(q)["result"] == s["result"]


def test_results_absent_in_other_players_pre_reveal_states_during_revote(syn_env):
    g = at_vote(syn_env, 4)
    cul = g.culprit_id
    X = g.char_of[g.non_culprits()[0].id]
    flows.cast_votes(g, flows.split_plan(g, cul, X), vote_round=1)
    for q in g.players:  # 재토론/재투표 중에도 1차 득표는 어디에도 없다
        s = g.state(q)
        assert not (walk_keys(s) & RESULT_KEYS)
    g.step()
    for q in g.players:
        s = g.state(q)
        assert s["vote"]["voteRound"] == 2 and s["vote"]["votedCount"] == 0 and not (walk_keys(s) & RESULT_KEYS)


def test_vote_resolution_when_not_everyone_votes_timer_close(syn_env):
    g = at_vote(syn_env, 5)
    cul = g.culprit_id
    voters = g.non_culprits()[:3]
    for p in voters:
        assert g.vote(p, cul).status_code == 200
    assert g.state(g.players[0])["room"]["status"] == "RUNNING"  # 전원이 아니면 즉시 마감하지 않는다
    s = g.step()  # 시간 만료: 미제출은 기권
    assert s["room"]["status"] == "RESULT"
    res = s["result"]
    assert {c["characterId"]: c["count"] for c in res["counts"]}[cul] == 3
    ballots = {b["voterId"]: b.get("targetId") for b in res["ballots"]}
    assert sum(1 for t in ballots.values() if t is None) == 2  # 미제출 2명은 기권으로 기록


def test_reveal_voters_option_false_hides_ballots(tmp_path, envs):
    root = copy_scenario(SYN_ROOT / "syn-location", tmp_path, "novoters")
    sj = root / "syn-location" / "scenario.json"
    d = json.loads(sj.read_text(encoding="utf-8"))
    d["options"]["revealVoters"] = False
    sj.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    env = envs(root, db="novoters.db")
    g = G.create(env, "syn-location", 4, root=root)
    g.walk_to("r-vote")
    cul = g.culprit_id
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = g.char_of[g.non_culprits()[0].id]
    flows.cast_votes(g, plan, vote_round=1)
    s = g.state(g.players[0])
    assert s["result"]["step"] == 1 and "counts" in s["result"] and "ballots" not in s["result"]
    g.walk_to_finished()
    fin = g.state(g.players[0])
    assert "ballots" not in fin["result"] and fin["result"]["truth"]


def test_vote_all_players_including_culprit_and_early_close_on_last_vote(syn_env):
    g = at_vote(syn_env, 4)
    cul = g.culprit_id
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = g.char_of[g.non_culprits()[0].id]
    t0 = g.clock.now_ms()
    last = flows.cast_votes(g, plan, vote_round=1)
    assert g.clock.now_ms() == t0  # 시간이 흐르지 않아도 마지막 제출에서 즉시 마감
    assert last.json()["state"]["room"]["status"] == "RESULT"
    assert g.row()["winner"] == "suspects" and g.row()["accused"] == cul
