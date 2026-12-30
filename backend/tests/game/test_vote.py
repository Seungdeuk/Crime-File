"""투표 규칙: 자기 투표·잘못된 대상·멱등·확정·기권·조기 마감·동률/재투표·비밀 유지."""
import pytest

from .conftest import dumps


def err(r):
    return r.json()["error"]["code"]


@pytest.fixture
def vg(mkgame):
    g = mkgame(5)
    g.walk_to("r-vote")
    return g


def test_vote_before_vote_stage_rejected(mkgame):
    g = mkgame(5)
    r = g.post(g.host, "vote", {"target": g.rv.cast[0]})
    assert r.status_code == 409 and err(r) == "not_vote_stage"


def test_vote_requires_target_key(vg):
    r = vg.client.post(f"/api/rooms/{vg.code}/vote", json={"requestId": "22222222-2222-4222-8222-222222222222"},
                       headers=vg.host.h)
    assert r.status_code == 422


def test_self_vote_and_invalid_target_rejected(vg):
    p = vg.players[1]
    me = vg.char(p)
    r = vg.post(p, "vote", {"target": me})
    assert r.status_code == 400 and err(r) == "invalid_target"
    for bad in ("nobody-here", "", "ev-glass-log"):
        r = vg.post(p, "vote", {"target": bad})
        assert r.status_code == 400 and err(r) == "invalid_target"
        assert bad not in r.text or bad == ""
    assert vg.q("SELECT * FROM votes") == []
    # 실패는 멱등 기록되지 않아 같은 requestId 로 올바른 값을 다시 보낼 수 있다
    other = next(c for c in vg.rv.cast if c != me)
    rq = "33333333-3333-4333-8333-333333333333"
    assert vg.post(p, "vote", {"target": me}, request_id=rq).status_code == 400
    assert vg.post(p, "vote", {"target": other}, request_id=rq).status_code == 200


def test_vote_final_same_target_idempotent_different_409(vg):
    p = vg.players[1]
    a, b = [c for c in vg.rv.cast if c != vg.char(p)][:2]
    r1 = vg.post(p, "vote", {"target": a})
    assert r1.status_code == 200 and r1.json()["duplicate"] is False
    v = vg.row()["version"]
    r2 = vg.post(p, "vote", {"target": a})  # 새 requestId, 같은 대상
    assert r2.status_code == 200 and r2.json()["duplicate"] is True
    assert vg.row()["version"] == v
    r3 = vg.post(p, "vote", {"target": b})
    assert r3.status_code == 409 and err(r3) == "already_voted"
    r4 = vg.post(p, "vote", {"target": None})
    assert r4.status_code == 409 and err(r4) == "already_voted"
    assert len(vg.q("SELECT * FROM votes")) == 1


def test_same_request_id_replay_and_key_reuse(vg):
    p = vg.players[1]
    a, b = [c for c in vg.rv.cast if c != vg.char(p)][:2]
    rq = "44444444-4444-4444-8444-444444444444"
    assert vg.post(p, "vote", {"target": a}, request_id=rq).json()["duplicate"] is False
    assert vg.post(p, "vote", {"target": a}, request_id=rq).json()["duplicate"] is True
    r = vg.post(p, "vote", {"target": b}, request_id=rq)
    assert r.status_code == 409 and err(r) == "idempotency_key_reuse"


def test_abstain_is_explicit_and_counts_as_voted(vg):
    p = vg.players[1]
    r = vg.post(p, "vote", {"target": None})
    assert r.status_code == 200
    v = r.json()["state"]["vote"]
    assert v["youVoted"] is True and "youTarget" not in v and v["votedCount"] == 1
    assert vg.post(p, "vote", {"target": None}).json()["duplicate"] is True


def test_voting_is_secret_before_reveal(vg):
    a, b = vg.players[1], vg.players[2]
    target = next(c for c in vg.rv.cast if c not in (vg.char(a), vg.char(b)))
    r = vg.post(a, "vote", {"target": target})
    mine = r.json()["state"]["vote"]
    assert mine["youTarget"] == target and mine["votedCount"] == 1 and mine["total"] == 5
    seen_by_b = vg.state(b)
    assert seen_by_b["vote"]["votedCount"] == 1 and "youTarget" not in seen_by_b["vote"]
    assert "result" not in seen_by_b and seen_by_b["vote"]["youVoted"] is False
    # 방장 포함 다른 사람의 응답에 a 의 선택이 구조적으로 드러나지 않는다
    for p in vg.players:
        if p is not a:
            assert "youTarget" not in (vg.state(p).get("vote") or {})
    # 이벤트에도 대상이 없다
    for e in vg.q("SELECT meta_json FROM events WHERE type = 'voted'"):
        assert target not in e["meta_json"]


def test_candidates_exclude_self(vg):
    for p in vg.players:
        v = vg.state(p)["vote"]
        assert vg.char(p) not in v["candidates"] and len(v["candidates"]) == 4 and v["voteRound"] == 1


def test_all_voted_closes_immediately(vg, clock):
    cu = vg.culprit_id
    other = next(c for c in vg.rv.cast if c != cu)
    ends = vg.row()["ends_at"]
    assert clock.now_ms() < ends
    for i, p in enumerate(vg.players):
        c = vg.char(p)
        r = vg.post(p, "vote", {"target": cu if c != cu else other})
        assert r.status_code == 200
        assert (vg.row()["status"] == "RESULT") == (i == len(vg.players) - 1)
    assert vg.row()["reveal_step"] == 1


def test_retalk_unanimous_skip_and_cancel(vg):
    vg.vote_all(lambda p, c: None)
    assert vg.state(vg.host)["phase"]["advanceMode"] == "all_ready"
    for p in vg.players[:-1]:
        assert vg.post(p, "round/ready").status_code == 200
    assert vg.post(vg.players[0], "round/unready").status_code == 200
    assert vg.post(vg.players[-1], "round/ready").status_code == 200
    assert vg.row()["sub"] == "revote_discussion"
    assert vg.state(vg.host)["roundReady"]["count"] == len(vg.players) - 1
    assert vg.post(vg.players[0], "round/ready").status_code == 200
    assert vg.row()["sub"] == "revote"
    assert vg.post(vg.host, "round/ready").status_code == 409


def test_vote_after_close_rejected(vg):
    vg.vote_all(lambda p, c: None)
    # 전원 기권 → 동률 → 재토론
    assert vg.row()["sub"] == "revote_discussion"
    r = vg.post(vg.host, "vote", {"target": vg.rv.cast[1]})
    assert r.status_code == 409 and err(r) == "not_vote_stage"


def test_timeout_closes_with_missing_as_abstain(vg, clock):
    cu = vg.culprit_id
    other = next(c for c in vg.rv.cast if c != cu)
    for p in vg.players[:3]:
        c = vg.char(p)
        vg.post(p, "vote", {"target": cu if c != cu else other})
    assert vg.row()["status"] == "RUNNING"
    vg.to_deadline()
    assert vg.row()["status"] == "RESULT"


def tie_game(mkgame, size=5):
    g = mkgame(size)
    g.walk_to("r-vote")
    cast = g.rv.cast
    A, B = cast[0], cast[1]
    others = cast[2:]
    # others 를 반반 나눠 A, B 에게. A 는 B 에게, B 는 A 에게 (자기 자신 불가) → A 와 B 의 득표가 같도록 구성
    plan = {A: B, B: A}
    for i, o in enumerate(others):
        plan[o] = A if i % 2 == 0 else B
    counts = {c: 0 for c in cast}
    for t in plan.values():
        counts[t] += 1
    return g, plan, counts, A, B


@pytest.mark.parametrize("size", [4, 6])
def test_tie_then_revote_decides(mkgame, size):
    g, plan, counts, A, B = tie_game(mkgame, size)
    if counts[A] != counts[B]:  # 홀수 인원 보정: 마지막 투표자 기권
        last = g.rv.cast[-1]
        plan[last] = None
        counts = {c: sum(1 for t in plan.values() if t == c) for c in g.rv.cast}
    assert counts[A] == counts[B] and max(counts.values()) == counts[A]
    g.vote_all(lambda p, c: plan[c])
    row = g.row()
    assert row["status"] == "RUNNING" and row["sub"] == "revote_discussion"
    import json
    assert set(json.loads(row["revote_candidates"])) == {A, B}
    assert g.state(g.host)["phase"]["stage"] == "revote_discussion" and "vote" not in g.state(g.host)
    g.to_deadline()
    assert g.row()["sub"] == "revote" and g.row()["vote_round"] == 2
    by = g.by_char()
    # 재투표: 후보는 동률 후보로 한정, 후보 자신은 자기를 못 고른다
    for c, p in by.items():
        v = g.state(p)["vote"]
        assert v["voteRound"] == 2 and v["youVoted"] is False and v["votedCount"] == 0
        assert set(v["candidates"]) == ({A, B} - {c})
    r = g.post(by[g.rv.cast[2]], "vote", {"target": g.rv.cast[3]})  # 후보가 아님
    assert r.status_code == 400 and err(r) == "invalid_target"
    # 같은 사람이 1차와 2차에 따로 투표 가능
    for c, p in by.items():
        t = A if c != A else B
        assert g.post(p, "vote", {"target": t}).status_code == 200
    row = g.row()
    assert row["status"] == "RESULT" and row["accused"] == A and row["vote_round"] == 2
    assert row["winner"] == ("suspects" if A == g.culprit_id else "culprit")
    res = g.state(g.host)["result"]
    assert {c["characterId"] for c in res["counts"]} == {A, B}  # 결정 표(2차)의 집계


def test_second_tie_culprit_wins(mkgame):
    g, plan, counts, A, B = tie_game(mkgame, 4)
    plan = {A: B, B: A, g.rv.cast[2]: A, g.rv.cast[3]: B}
    g.vote_all(lambda p, c: plan[c])
    assert g.row()["sub"] == "revote_discussion"
    g.to_deadline()
    by = g.by_char()
    # 재투표도 동률: A↔B 각 1표 + 나머지는 기권
    assert g.post(by[A], "vote", {"target": B}).status_code == 200
    assert g.post(by[B], "vote", {"target": A}).status_code == 200
    assert g.post(by[g.rv.cast[2]], "vote", {"target": A}).status_code == 200
    assert g.post(by[g.rv.cast[3]], "vote", {"target": B}).status_code == 200
    row = g.row()
    assert row["status"] == "RESULT" and row["winner"] == "culprit" and row["accused"] is None


def test_everyone_votes_inactive_players_do_not_block_timeout(vg):
    # 일부만 투표해도 시간이 되면 닫힌다 (위 테스트와 별개로 상태 확인)
    vg.post(vg.host, "vote", {"target": None})
    assert vg.state(vg.host)["vote"]["votedCount"] == 1
    vg.to_deadline()
    assert vg.row()["sub"] == "revote_discussion"


def test_vote_errors_do_not_leak_solution(vg):
    r = vg.post(vg.host, "vote", {"target": vg.culprit_id})
    # (방장이 범인일 수도 있어 자기 자신이면 400) — 어느 쪽이든 본문에 정답 서술이 없다
    assert vg.rv.solution.motive not in r.text
    r = vg.post(vg.host, "vote", {"target": "zzz"})
    assert vg.culprit_id not in r.text or vg.culprit_id in "zzz"
    assert dumps(r.json()).count("culprit") == 0
