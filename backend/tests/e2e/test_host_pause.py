"""수락 5 — 방장 이탈(소켓 없음), 방장 자동 이양(RUNNING), 일시정지/재개(방장 전용), 일시정지 중 전면 차단, 자동 재개, 최대 횟수."""
import pytest

from . import flows
from .harness import G, SYN_ROOT, close_ws, open_ws, recv_state, wait_for


# ───────────────────────── 방장 오프라인 ─────────────────────────


def test_game_advances_by_timers_with_nobody_connected(syn_env):
    """접속자가 0명이어도 (방장 포함 아무도 소켓이 없다) 오프라인은 자동 동의가 아니다: 한 명이라도 미동의면 타이머로만 진행한다."""
    g = G.create(syn_env, "syn-location", 5)
    g.disconnect_all()
    g.ready_all(g.players[:4])  # 5명 중 4명만 동의 (전원 동의가 아니므로 조기 진행 없음)
    s = g.state(g.players[0])
    assert s["phase"]["roundId"] == "r-read"
    assert flows.rr_core(s) == {"you": True, "count": 4, "total": 5}
    syn_env.clock._now = s["phase"]["endsAt"] - 1
    assert g.state(g.players[0])["phase"]["roundId"] == "r-read"
    syn_env.clock._now = s["phase"]["endsAt"]
    assert g.state(g.players[0])["phase"]["roundId"] == "r-brief"
    # 끝까지 (방장 없이도) 진행: 아무도 접속하지 않은 채 투표 시간 만료 -> 재투표 -> 범인 승리
    g.walk_to("r-vote")
    s = flows.vote_phase(g, "timeout")
    assert s["room"]["status"] == "FINISHED" and s["result"]["winner"] == "culprit"


def test_host_offline_others_connected_all_ready_still_waits_for_host(syn_env):
    """방장이 오프라인이어도 자동 동의가 아니다: 나머지 4명이 눌러도 기다리고, 방장이 REST 로 동의하면 진행한다."""
    g = G.create(syn_env, "syn-location", 5)
    host = g.host
    g.connect_all([p for p in g.players if p.id != host.id])  # 방장만 접속 없음
    for p in g.players:
        if p.id != host.id:
            assert g.ready(p).status_code == 200
    s = g.state(g.players[1])
    assert s["phase"]["roundId"] == "r-read" and flows.rr_core(s)["count"] == 4
    assert [pl["connected"] for pl in s["players"] if pl["isHost"]] == [False]
    assert g.ready(host).status_code == 200
    assert g.state(g.players[1])["phase"]["roundId"] == "r-brief"


# ───────────────────────── 방장 자동 이양 (RUNNING, 실제 WebSocket) ─────────────────────────


def test_running_room_host_grace_transfer_with_real_sockets(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    hub = syn_env.hub
    host, p1, p2, p3 = g.players[:4]
    rid_ = g.room_id
    g.walk_to("r-inv1")
    cms = []
    try:
        for p in (p3, p2):  # 접속 순서는 입장 순서와 반대
            cm, ws = open_ws(syn_env, g.code, p.token)
            cms.append(cm)
            recv_state(ws)
        cmh, wsh = open_ws(syn_env, g.code, host.token)
        recv_state(wsh)
        close_ws(cmh)
        assert wait_for(lambda: rid_ in hub._host_pending)
        since = hub._host_pending[rid_][1]
        grace = syn_env.settings.host_grace_sec * 1000
        assert hub.evaluate_host_grace(rid_, since + grace - 1) is None
        assert g.state(p2)["you"]["isHost"] is False
        new = hub.evaluate_host_grace(rid_, since + grace)
        assert new == p2.id  # p1 은 접속 중이 아님 -> 접속 중인 가장 먼저 입장한 p2
        assert g.state(p2)["you"]["isHost"] is True and g.state(host)["you"]["isHost"] is False
        # 진행 상태는 그대로이고 새 방장만 일시정지할 수 있다
        assert g.row()["status"] == "RUNNING" and g.row()["round_index"] == 3
        assert g.post(host, "pause").status_code == 403
        assert g.post(p2, "pause").status_code == 200
        assert g.post(p2, "resume").status_code == 200
        # 옛 방장은 방장 권한 없이 일반 플레이어로 계속 참여한다
        assert g.inv(host, location="atrium").status_code == 200
    finally:
        for cm in cms:
            close_ws(cm)


def test_no_transfer_when_nobody_else_is_connected(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    hub = syn_env.hub
    host = g.players[0]
    cmh, wsh = open_ws(syn_env, g.code, host.token)
    try:
        recv_state(wsh)
        close_ws(cmh)
        assert wait_for(lambda: g.room_id in hub._host_pending)
        since = hub._host_pending[g.room_id][1]
        assert hub.evaluate_host_grace(g.room_id, since + syn_env.settings.host_grace_sec * 1000 + 1) is None
        assert g.state(host)["you"]["isHost"] is True
        # 게임은 방장 없이도 타이머로 진행
        g.walk_to("r-inv1")
    finally:
        pass


# ───────────────────────── 일시정지 / 재개 ─────────────────────────


def paused_game(env, size=5, round_id="r-inv1"):
    g = G.create(env, "syn-location", size)
    g.connect_all()
    g.walk_to(round_id)
    return g


def test_pause_resume_authorization_and_error_codes(syn_env):
    g = paused_game(syn_env)
    host = g.host
    other = next(p for p in g.players if p.id != host.id)
    r = g.post(other, "pause")
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_host"
    r = g.post(other, "resume")
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_host"
    r = g.post(host, "resume")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_paused"
    assert g.get(host, "state").status_code == 200
    assert g.post(None, "pause", token="bad.token").status_code == 401
    rq = g.post(host, "pause")
    assert rq.status_code == 200 and rq.json()["duplicate"] is False
    assert rq.json()["state"]["phase"]["paused"] is True
    r = g.post(host, "pause")
    assert r.status_code == 409 and r.json()["error"]["code"] == "paused"
    # 비방장은 일시정지 중에도 재개할 수 없다
    r = g.post(other, "resume")
    assert r.status_code == 403
    assert g.post(host, "resume").status_code == 200
    assert g.state(host)["phase"]["paused"] is False


def test_pause_freezes_time_and_blocks_every_action(syn_env):
    g = paused_game(syn_env)
    host, p1, p2 = g.players[0], g.players[1], g.players[2]
    assert g.inv(p1, location="atrium").status_code == 200
    ref = g.state(p1)["evidence"]["mine"][0]["ref"]
    syn_env.clock.advance(7_000)
    ends0 = g.row()["ends_at"]
    expect_rem = ends0 - syn_env.clock.now_ms()
    rq = flows_rid()
    r = g.post(host, "pause", request_id=rq)
    assert r.status_code == 200
    assert g.post(host, "pause", request_id=rq).json()["duplicate"] is True  # 같은 requestId = 멱등
    assert g.row()["pause_count"] == 1
    s = g.state(host)
    ph = s["phase"]
    assert ph["paused"] is True and ph["pausedRemainingMs"] == expect_rem and "endsAt" not in ph
    seq = g.row()["phase_seq"]
    v0 = g.row()["version"]
    visits = g.count("location_visits")
    # 모든 행동이 409 paused
    for call in (lambda: g.inv(p2, location="lab"), lambda: g.share(p1, ref), lambda: g.vote(p2, None),
                 lambda: g.ready(p2), lambda: g.post(host, "pause")):
        r = call()
        assert r.status_code == 409 and r.json()["error"]["code"] == "paused", r.text
    assert g.count("location_visits") == visits and g.count("shared_evidence") == 0 and g.count("votes") == 0
    # 시계가 마감을 넘어가도(일시정지 최대 시간 전) 전이는 없다
    syn_env.clock.advance(100_000)
    from app.services import game
    assert game.tick_all(g.ctx) == 0
    s = g.state(p2)
    assert s["phase"]["roundId"] == "r-inv1" and s["phase"]["pausedRemainingMs"] == expect_rem
    assert g.row()["phase_seq"] == seq and g.row()["version"] == v0
    # 재개: 남은 시간 그대로 이어진다
    r = g.post(host, "resume")
    assert r.status_code == 200
    ph = r.json()["state"]["phase"]
    assert ph["paused"] is False and ph["endsAt"] == syn_env.clock.now_ms() + expect_rem and "pausedRemainingMs" not in ph
    assert g.inv(p2, location="lab").status_code == 200
    assert g.share(p1, ref).status_code == 200
    assert g.row()["pause_count"] == 1
    # 마감까지 남은 시간만큼만 기다리면 전이된다
    syn_env.clock.advance(expect_rem - 1)
    assert g.state(host)["phase"]["roundId"] == "r-inv1"
    syn_env.clock.advance(1)
    assert g.state(host)["phase"]["roundId"] == "r-talk1"


def flows_rid():
    from .harness import rid
    return rid()


def test_pause_blocks_all_ready_completion_and_votes(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    g.connect_all()
    host = g.host
    for p in g.players[:3]:
        assert g.ready(p).status_code == 200
    assert g.post(host, "pause").status_code == 200
    last = g.players[3]
    r = g.ready(last)
    assert r.status_code == 409 and r.json()["error"]["code"] == "paused"
    assert g.state(host)["phase"]["roundId"] == "r-read"
    assert g.post(host, "resume").status_code == 200
    r = g.ready(last)
    assert r.status_code == 200 and r.json()["state"]["phase"]["roundId"] == "r-brief"
    # 투표 중 일시정지: 마감이 지나도 닫히지 않고, 투표도 못 한다
    g.walk_to("r-vote")
    p = g.players[1]
    assert g.vote(p, None).status_code == 200
    assert g.post(host, "pause").status_code == 200
    assert g.vote(g.players[2], None).status_code == 409
    syn_env.clock.advance(120_000)
    s = g.state(host)
    assert s["room"]["status"] == "RUNNING" and s["phase"]["roundId"] == "r-vote" and s["vote"]["votedCount"] == 1
    assert g.post(host, "resume").status_code == 200
    assert g.vote(g.players[2], None).status_code == 200


def test_pause_only_while_running(syn_env):
    g = G.create(syn_env, "syn-location", 4, start=False)
    host = g.players[0]
    r = g.post(host, "pause")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_running"  # LOBBY
    g.start()
    g.walk_to("r-vote")
    cul = g.culprit_id
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = g.char_of[g.non_culprits()[0].id]
    flows.cast_votes(g, plan, vote_round=1)
    assert g.row()["status"] == "RESULT"
    r = g.post(g.host, "pause")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_running"  # RESULT
    r = g.post(g.host, "resume")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_paused"
    g.walk_to_finished()
    r = g.post(g.host, "pause")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_running"  # FINISHED


def test_auto_resume_after_pause_max_sec_even_with_no_host_and_no_readers(envs):
    env = envs(SYN_ROOT, pause_max_sec=60, max_pauses=3)
    g = paused_game(env, 4)
    host = g.host
    assert g.post(host, "pause").status_code == 200
    rem = g.state(host)["phase"]["pausedRemainingMs"]
    env.clock.advance(59_999)
    assert g.state(g.players[1])["phase"]["paused"] is True
    env.clock.advance(1)  # 정확히 pause_max_sec
    from app.services import game
    assert game.tick_all(g.ctx) == 1  # 아무도 읽지 않아도 티커가 자동 재개
    row = g.row()
    assert row["paused_remaining_ms"] is None and row["ends_at"] == env.clock.now_ms() + rem
    assert g.count("events", "AND type = 'resumed' AND meta_json LIKE '%auto%'") == 1
    assert row["pause_count"] == 1
    s = g.state(g.players[2])
    assert s["phase"]["paused"] is False and s["phase"]["roundId"] == "r-inv1"
    # 방장은 다시 일시정지할 수 있다 (횟수는 계속 센다)
    assert g.post(host, "pause").status_code == 200 and g.row()["pause_count"] == 2
    # REST 읽기만으로도 자동 재개
    env.clock.advance(60_000)
    assert g.state(g.players[1])["phase"]["paused"] is False


def test_max_pauses_per_game(envs):
    env = envs(SYN_ROOT, max_pauses=2)
    g = paused_game(env, 4)
    host = g.host
    for _ in range(2):
        assert g.post(host, "pause").status_code == 200
        assert g.post(host, "resume").status_code == 200
    r = g.post(host, "pause")
    assert r.status_code == 409 and r.json()["error"]["code"] == "pause_limit"
    assert g.row()["pause_count"] == 2 and g.state(host)["phase"]["paused"] is False
    # 방장 이양 후에도 게임당 한도는 그대로
    g.walk_to("r-vote")
    assert g.post(host, "pause").status_code == 409


def test_concurrent_pause_requests_pause_once(syn_env):
    from .harness import run_threads
    g = paused_game(syn_env, 5)
    host = g.host
    out, errs = run_threads(6, lambda i: g.rawpost(host, "pause"))
    assert not errs, errs
    codes = sorted(r.status_code for r in out)
    assert codes == [200] + [409] * 5
    assert all(r.json()["error"]["code"] == "paused" for r in out if r.status_code == 409)
    assert g.row()["pause_count"] == 1
    out, errs = run_threads(6, lambda i: g.rawpost(host, "resume"))
    assert not errs and sorted(r.status_code for r in out) == [200] + [409] * 5
    assert all(r.json()["error"]["code"] == "not_paused" for r in out if r.status_code == 409)
