"""일시정지/재개: 방장 전용, RUNNING 전용, 횟수 제한, 자동 재개, 일시정지 중 차단."""
import pytest


def err(r):
    return r.json()["error"]["code"]


def test_pause_host_only_and_state(mkgame, clock):
    g = mkgame(5)
    r = g.post(g.players[1], "pause")
    assert r.status_code == 403 and err(r) == "not_host"
    clock.advance(10_000)
    left = g.row()["ends_at"] - clock.now_ms()
    r = g.post(g.host, "pause")
    assert r.status_code == 200
    ph = r.json()["state"]["phase"]
    assert ph["paused"] is True and ph["pausedRemainingMs"] == left and "endsAt" not in ph
    row = g.row()
    assert row["ends_at"] is None and row["pause_count"] == 1 and row["paused_at"] == clock.now_ms()
    r = g.post(g.host, "pause")
    assert r.status_code == 409 and err(r) == "paused"


def test_resume_host_only_and_restores_remaining(mkgame, clock):
    g = mkgame(5)
    clock.advance(10_000)
    g.post(g.host, "pause")
    clock.advance(60_000)  # 일시정지 중에는 시간이 흐르지 않는다
    assert g.tick() == 0
    r = g.post(g.players[2], "resume")
    assert r.status_code == 403 and err(r) == "not_host"
    left = g.row()["paused_remaining_ms"]
    r = g.post(g.host, "resume")
    assert r.status_code == 200 and r.json()["state"]["phase"]["paused"] is False
    assert g.row()["ends_at"] == clock.now_ms() + left and g.row()["paused_at"] is None
    r = g.post(g.host, "resume")
    assert r.status_code == 409 and err(r) == "not_paused"


def test_pause_only_running(mkgame):
    g = mkgame(4, start=False)
    r = g.post(g.host, "pause")
    assert r.status_code == 409 and err(r) == "not_running"
    r = g.post(g.host, "resume")
    assert r.status_code == 409 and err(r) == "not_paused"
    g.start()
    g.walk_to("r-vote")
    cu = g.culprit_id
    other = next(c for c in g.rv.cast if c != cu)
    g.vote_all(lambda p, c: cu if c != cu else other)
    assert g.row()["status"] == "RESULT"
    r = g.post(g.host, "pause")
    assert r.status_code == 409 and err(r) == "not_running"


def test_pause_limit(mkgame, ctx):
    g = mkgame(5)
    for _ in range(ctx.settings.max_pauses):
        assert g.post(g.host, "pause").status_code == 200
        assert g.post(g.host, "resume").status_code == 200
    r = g.post(g.host, "pause")
    assert r.status_code == 409 and err(r) == "pause_limit"


def test_paused_blocks_actions_and_transitions(mkgame, clock):
    g = mkgame(5)
    g.connect()
    g.post(g.host, "pause")
    r = g.post(g.players[1], "round/ready")
    assert r.status_code == 409 and err(r) == "paused"
    clock.advance(200_000)  # 최대 시간(300s) 미만
    assert g.tick() == 0 and g.row()["round_index"] == 0
    g.state(g.host)
    assert g.row()["round_index"] == 0
    g.post(g.host, "resume")
    g.walk_to("r-vote")
    g.post(g.host, "pause")
    r = g.post(g.players[1], "vote", {"target": None})
    assert r.status_code == 409 and err(r) == "paused"
    g.post(g.host, "resume")
    assert g.post(g.players[1], "vote", {"target": None}).status_code == 200


def test_all_voted_does_not_close_while_paused(mkgame):
    g = mkgame(4)
    g.walk_to("r-vote")
    for p in g.players[:3]:
        g.post(p, "vote", {"target": None})
    g.post(g.host, "pause")
    assert g.tick() == 0
    g.post(g.host, "resume")
    assert g.post(g.players[3], "vote", {"target": None}).status_code == 200
    assert g.row()["sub"] == "revote_discussion"


def test_auto_resume_after_max_seconds(mkgame, clock, ctx):
    g = mkgame(5)
    clock.advance(5_000)
    g.post(g.host, "pause")
    left = g.row()["paused_remaining_ms"]
    clock.advance(ctx.settings.pause_max_sec * 1000 - 1)
    assert g.tick() == 0 and g.row()["paused_remaining_ms"] == left
    clock.advance(1)
    assert g.tick() == 1  # 자동 재개 (1단계)
    row = g.row()
    assert row["paused_remaining_ms"] is None and row["ends_at"] == clock.now_ms() + left and row["round_index"] == 0
    assert g.state(g.host)["phase"]["paused"] is False
    # 방장이 없어도 이후 라운드는 계속 진행
    g.to_deadline()
    assert g.round_id() == "r-brief"


def test_pause_idempotent_duplicate(mkgame):
    g = mkgame(5)
    rq = "55555555-5555-4555-8555-555555555555"
    assert g.post(g.host, "pause", request_id=rq).json()["duplicate"] is False
    assert g.post(g.host, "pause", request_id=rq).json()["duplicate"] is True
    assert g.row()["pause_count"] == 1
