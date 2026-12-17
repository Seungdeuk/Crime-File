"""수락 4 — 서버 재시작. 앱 객체를 버리고 같은 sqlite 파일·같은 SERVER_SECRET 으로 새 앱을 만든다 (시계는 초/시간 단위로 앞당김)."""
import json

import pytest

from . import flows
from .harness import G, SYN_ROOT, Env, copy_scenario, rid

HOUR = 3_600_000


def snap(g: G, p) -> dict:
    s = g.state(p)
    return {"you": s["you"], "evidence": s["evidence"], "investigation": s.get("investigation"), "vote": s.get("vote"),
            "role": g.role(p), "board": g.board(p), "round": s["phase"]["roundId"], "stage": s["phase"]["stage"]}


def grace_ms(env):
    return env.settings.restart_grace_sec * 1000


def to_investigation_with_board(env, size=5):
    g = G.create(env, "syn-location", size)
    g.connect_all()
    g.walk_to("r-inv1")
    plan = [["atrium", "lab"], ["atrium", "vault"], ["garden", "vault"], ["lab", "garden"], ["atrium"]]
    for p, picks in zip(g.players, plan):
        for loc in picks:
            assert g.inv(p, location=loc).status_code == 200
    p0 = g.players[0]
    cards = g.state(p0)["evidence"]["mine"]
    assert g.share(p0, cards[0]["ref"]).status_code == 200
    b = g.post(p0, "me/notes", {"text": "SENTINEL_NOTE_RESTART 메모\n둘째 줄", "baseRev": 0}).json()
    assert b["noteRev"] == 1
    assert g.post(p0, "me/star", {"ref": cards[1]["ref"], "starred": True}).status_code == 200
    me = g.char_of[p0.id]
    sus = next(c for c in g.variant["cast"] if c != me)
    assert g.post(p0, "me/suspect", {"suspectId": sus}).status_code == 200
    g.post(g.players[1], "me/notes", {"text": "player1 note", "baseRev": 0})
    return g, sus


@pytest.mark.parametrize("delta_ms", [5_000, 14_000, 3 * HOUR], ids=["+5s", "+14s", "+3h"])
def test_restart_mid_investigation(syn_env, delta_ms):
    g, sus = to_investigation_with_board(syn_env)
    before = {p.id: snap(g, p) for p in g.players}
    old_ends = g.row()["ends_at"]
    seq0 = g.row()["phase_seq"]
    syn_env.clock.advance(delta_ms)
    env2 = syn_env.restart()
    g.rebind(env2)
    # 같은 토큰으로 계속 쓸 수 있다
    for p in g.players:
        after = snap(g, p)
        assert after == before[p.id], p.id
    row = g.row()
    now = env2.clock.now_ms()
    assert row["status"] == "RUNNING" and row["round_index"] == 3
    # 타이머: 재시작 유예 — ends_at = max(ends_at, now + restart_grace_sec). 놓친 라운드를 잃지 않는다
    assert row["ends_at"] == max(old_ends, now + grace_ms(env2))
    assert row["ends_at"] >= now + grace_ms(env2) or row["ends_at"] == old_ends
    assert g.count("events", "AND type = 'restart_grace'") == (1 if old_ends < now + grace_ms(env2) else 0)
    assert row["phase_seq"] == seq0  # 전이를 건너뛰지 않음
    ph = g.state(g.players[0])["phase"]
    assert ph["roundId"] == "r-inv1" and ph["endsAt"] == row["ends_at"]
    # 조사 가능 (남은 횟수 1 이 있는 5번째 플레이어)
    p4 = g.players[4]
    assert g.state(p4)["investigation"]["chargesLeft"] == 1
    r = g.inv(p4, location="vault")
    assert r.status_code == 200
    r = g.inv(p4, location="lab")  # 이제 횟수 없음
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
    # 공유 상태·보드가 그대로
    b = g.board(g.players[0])
    assert b["note"] == "SENTINEL_NOTE_RESTART 메모\n둘째 줄" and b["noteRev"] == 1 and b["suspectId"] == sus
    # 시간이 지나면 정확히 한 단계만 전진
    env2.clock._now = row["ends_at"] - 1
    assert g.state(g.players[0])["phase"]["roundId"] == "r-inv1"
    env2.clock._now = row["ends_at"]
    assert g.state(g.players[0])["phase"]["roundId"] == "r-talk1"
    # 끝까지 계속할 수 있다
    g.connect_all()
    g.walk_to("r-vote")
    s = flows.vote_phase(g, "caught")
    assert s["result"]["winner"] == "suspects"
    env2.integrity()


def test_restart_during_vote_keeps_votes_and_secrecy(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-vote")
    cul = g.culprit_id
    voters = g.players[:3]
    targets = {}
    for i, p in enumerate(voters):
        c = g.char_of[p.id]
        # 두 표가 같은 대상으로 가도록 고정한다 (캐릭터 배정이 무작위라 이전 방식은 1:1 동률로 재토론이 될 수 있었다)
        t = None if i == 2 else next(x for x in g.variant["cast"] if x not in {g.char_of[v.id] for v in voters[:2]})
        targets[p.id] = t
        assert g.vote(p, t).status_code == 200
    old_ends = g.row()["ends_at"]
    syn_env.clock.advance(7_000)
    env2 = syn_env.restart()
    g.rebind(env2)
    assert g.count("votes") == 3
    for p in g.players:
        s = g.state(p)
        v = s["vote"]
        assert v["votedCount"] == 3 and v["total"] == 5 and v["voteRound"] == 1
        assert "result" not in s
        if p in voters:
            assert v["youVoted"] is True
            if targets[p.id] is None:
                assert "youTarget" not in v
            else:
                assert v["youTarget"] == targets[p.id]
        else:
            assert v["youVoted"] is False and "youTarget" not in v
    # 재전송은 멱등, 다른 대상은 409 (재시작 뒤에도 확정)
    p0 = voters[0]
    assert g.vote(p0, targets[p0.id]).json()["duplicate"] is True
    other = next(x for x in g.variant["cast"] if x not in (g.char_of[p0.id], targets[p0.id]))
    r = g.vote(p0, other)
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_voted"
    assert g.row()["ends_at"] >= env2.clock.now_ms() + grace_ms(env2) or g.row()["ends_at"] == old_ends
    # 나머지가 투표 -> 마감 -> 결과
    for p in g.players[3:]:
        assert g.vote(p, None).status_code == 200
    s = g.state(g.players[0])
    assert s["room"]["status"] == "RESULT" and s["result"]["step"] == 1
    n_ballots = {b["voterId"]: b.get("targetId") for b in s["result"]["ballots"]}
    assert n_ballots[g.char_of[voters[0].id]] == targets[voters[0].id]


@pytest.mark.parametrize("delta_ms", [4_000, 5 * HOUR], ids=["+4s", "+5h"])
def test_restart_in_result_stage_continues_to_finished(syn_env, delta_ms):
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-vote")
    cul = g.culprit_id
    X = g.char_of[g.non_culprits()[0].id]
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = X
    flows.cast_votes(g, plan, vote_round=1)
    g.step()  # RESULT step 2
    s = g.state(g.players[0])
    assert s["result"]["step"] == 2
    syn_env.clock.advance(delta_ms)
    env2 = syn_env.restart()
    g.rebind(env2)
    s2 = g.state(g.players[0])
    assert s2["room"]["status"] == "RESULT" and s2["result"] == s["result"]  # 건너뛰지 않았다
    assert s2["phase"]["endsAt"] >= env2.clock.now_ms() + grace_ms(env2) - 1 or delta_ms < grace_ms(env2)
    # 남은 단계(2,3,4) 를 직접 진행
    for expect in (2, 3, 4):
        st = g.state(g.players[0])
        assert st["result"]["step"] == expect and "truth" not in st["result"]
        g.step()
    fin = g.state(g.players[0])
    assert fin["room"]["status"] == "FINISHED" and fin["result"]["final"] is True
    assert fin["result"]["truth"]["motive"] == g.variant["solution"]["motive"]
    # 종료된 방은 재시작 후에도 그대로 읽힌다
    env3 = env2.restart()
    g.rebind(env3)
    assert g.state(g.players[0])["result"] == fin["result"]


def test_restart_during_revote_keeps_candidates(syn_env):
    g = G.create(syn_env, "syn-location", 6)
    g.walk_to("r-vote")
    cul = g.culprit_id
    X = g.char_of[g.non_culprits()[0].id]
    flows.cast_votes(g, flows.split_plan(g, cul, X), vote_round=1)
    s = g.state(g.players[0])
    assert s["phase"]["stage"] == "revote_discussion"
    syn_env.clock.advance(2 * HOUR)
    env2 = syn_env.restart()
    g.rebind(env2)
    assert g.state(g.players[0])["phase"]["stage"] == "revote_discussion"
    g.step()
    for p in g.players:
        v = g.state(p)["vote"]
        me = g.char_of[p.id]
        assert v["voteRound"] == 2 and v["candidates"] == [c for c in g.variant["cast"] if c in (cul, X) and c != me]
    plan2 = flows.split_plan(g, cul, X)
    flows.cast_votes(g, plan2, vote_round=2)
    assert g.state(g.players[0])["result"]["step"] == 1
    assert "accusedId" not in g.state(g.players[0])["result"]


def test_restart_keeps_paused_room_paused_then_auto_resumes(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-inv1")
    host = g.host
    syn_env.clock.advance(5_000)
    assert g.post(host, "pause").status_code == 200
    s = g.state(host)
    rem = s["phase"]["pausedRemainingMs"]
    assert s["phase"]["paused"] is True and rem > 0 and "endsAt" not in s["phase"]
    syn_env.clock.advance(20_000)
    env2 = syn_env.restart()
    g.rebind(env2)
    s = g.state(host)
    # Phase 4 (DESIGN §25.2): 복구 시 일시정지 상한이 재시작부터 다시 세어지고 남은 시간은 최소 restart_grace_sec
    grace = env2.ctx.settings.restart_grace_sec * 1000
    assert s["phase"]["paused"] is True and s["phase"]["pausedRemainingMs"] == max(rem, grace) and "endsAt" not in s["phase"]
    assert g.row()["ends_at"] is None and g.row()["paused_at"] == env2.clock.now_ms()
    # 재시작 직후에는 (중단이 길었어도) 자동 재개되지 않고, 재시작부터 pause_max_sec 가 지나야 재개된다
    env2.clock.advance(env2.ctx.settings.pause_max_sec * 1000 - 1)
    assert g.state(host)["phase"]["paused"] is True
    env2.clock.advance(HOUR)
    s = g.state(host)
    assert s["phase"]["paused"] is False and "pausedRemainingMs" not in s["phase"]
    assert s["phase"]["endsAt"] == env2.clock.now_ms() + max(rem, grace)
    assert s["phase"]["roundId"] == "r-inv1"


def test_restart_with_changed_scenario_hash_aborts_running_and_blocks_actions(tmp_path, envs):
    root = copy_scenario(SYN_ROOT / "syn-location", tmp_path, "mutroot")
    env = envs(root, db="mut.db")
    g = G.create(env, "syn-location", 5, root=root)
    g.walk_to("r-inv1")
    assert g.inv(g.players[0], location="atrium").status_code == 200
    lobby = G.create(env, "syn-location", 4, start=False, root=root)
    keep = G.create(env, "syn-location", 4, start=False, root=root)
    # 시나리오 내용 변경 (라운드 MC 문구)
    sj = root / "syn-location" / "scenario.json"
    data = json.loads(sj.read_text(encoding="utf-8"))
    data["rounds"][3]["mcText"] = "PUBLICMARK_MC_INV1 CHANGED after the game started."
    sj.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    env2 = env.restart()
    for x in (g, lobby, keep):
        x.rebind(env2)
    row = g.row()
    assert row["status"] == "ABORTED" and row["ends_at"] is None
    s = g.state(g.players[0])
    assert s["room"]["status"] == "ABORTED" and "phase" not in s
    p = g.players[0]
    r = g.inv(p, location="lab")
    assert r.status_code == 409
    assert g.vote(p, None).status_code == 409
    assert g.ready(p).status_code == 409
    assert g.post(p, "pause").status_code == 409
    assert g.get(p, "me/board").status_code == 409
    assert g.q("SELECT meta_json FROM events WHERE room_id = ? AND type = 'aborted'", g.room_id)[0]["meta_json"] == \
        json.dumps({"reason": "scenario_changed"}, separators=(",", ":")) or "scenario_changed" in \
        g.q("SELECT meta_json FROM events WHERE room_id = ? AND type = 'aborted'", g.room_id)[0]["meta_json"]
    # 로비 방은 중단되지 않으며, 시작하려 하면 거절된다 (바뀐 시나리오로 시작 불가)
    assert lobby.row()["status"] == "LOBBY"
    for q in lobby.players:
        assert lobby.post(q, "ready", {"ready": True}).status_code == 200
    r = lobby.post(lobby.players[0], "start")
    assert r.status_code == 409 and r.json()["error"]["code"] == "scenario_changed"
    assert lobby.row()["status"] == "LOBBY"


def test_restart_with_unchanged_scenario_keeps_running(tmp_path, envs):
    root = copy_scenario(SYN_ROOT / "syn-location", tmp_path, "sameroot")
    env = envs(root, db="same.db")
    g = G.create(env, "syn-location", 4, root=root)
    g.walk_to("r-inv1")
    env2 = env.restart()
    g.rebind(env2)
    assert g.row()["status"] == "RUNNING" and env2.app.state.recover_stats["aborted"] == 0


def test_restart_with_scenario_removed_aborts(tmp_path, envs):
    import shutil
    root = copy_scenario(SYN_ROOT / "syn-location", tmp_path, "gone")
    env = envs(root, db="gone.db")
    g = G.create(env, "syn-location", 4, root=root)
    g.walk_to("r-inv1")
    other = tmp_path / "other"
    other.mkdir()
    # 같은 id 의 시나리오 폴더를 지운다 (다른 시나리오 하나는 남겨 카탈로그가 비지 않게)
    shutil.rmtree(root / "syn-location")
    shutil.copytree(SYN_ROOT.parent.parent.parent / "scenarios" / "ep00-lost-trophy", root / "ep00-lost-trophy")
    env2 = env.restart()
    g.rebind(env2)
    assert g.row()["status"] == "ABORTED"
    assert g.state(g.players[0])["room"]["status"] == "ABORTED"


def test_restart_keeps_evidence_refs_stable_with_same_secret(syn_env):
    """같은 SERVER_SECRET 이면 증거 ref 가 재시작 전후로 같고, 재시작 전에 받은 ref 로 공유할 수 있다."""
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-inv1")
    p = g.players[0]
    assert g.inv(p, location="atrium").status_code == 200
    refs = [c["ref"] for c in g.state(p)["evidence"]["mine"]]
    env2 = syn_env.restart()
    g.rebind(env2)
    assert [c["ref"] for c in g.state(p)["evidence"]["mine"]] == refs
    # 재시작 뒤 공유도 같은 ref 로
    assert g.share(p, refs[0]).status_code == 200
