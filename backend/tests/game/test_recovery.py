"""서버 재시작 복구: 새 앱/컨텍스트를 같은 SQLite 파일에 붙이고 시계를 건너뛴다."""
import uuid
from contextlib import closing

from fastapi.testclient import TestClient

from app.main import create_app
from app.services import game
from app.settings import ManualClock

from .conftest import FakeNotifier


def restart(make_settings, offset_ms: int, base_clock, **kw):
    clock2 = ManualClock(base_clock.now_ms() + offset_ms)
    app2 = create_app(make_settings(clock=clock2, **kw))
    app2.state.ctx.notifier = FakeNotifier()
    return app2, app2.state.ctx, clock2


def row_of(ctx, room_id):
    with closing(ctx.connect()) as c:
        return c.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()


def test_running_room_gets_restart_grace_not_lost(mkgame, make_settings, clock):
    g = mkgame(5)
    g.walk_to("r-intro")
    before = g.row()
    app2, ctx2, clock2 = restart(make_settings, 3_600_000, clock)  # 1시간 뒤 재시작 → ends_at 은 한참 지남
    assert app2.state.recover_stats["extended"] == 1
    row = row_of(ctx2, g.room_id)
    grace = ctx2.settings.restart_grace_sec * 1000
    assert row["status"] == "RUNNING" and row["round_index"] == before["round_index"]
    assert row["ends_at"] == clock2.now_ms() + grace
    assert row["version"] == before["version"] + 1
    # grace 전에는 아무 전이도 없고, 지나면 1단계만
    clock2.advance(grace - 1)
    assert game.tick_all(ctx2) == 0
    clock2.advance(1)
    assert game.tick_all(ctx2) == 1
    assert row_of(ctx2, g.room_id)["round_index"] == before["round_index"] + 1


def test_future_deadline_kept_and_recover_is_idempotent(mkgame, make_settings, clock):
    g = mkgame(5)
    before = g.row()
    app2, ctx2, clock2 = restart(make_settings, 1_000, clock)
    row = row_of(ctx2, g.room_id)
    assert row["ends_at"] == before["ends_at"] and row["version"] == before["version"]
    assert app2.state.recover_stats == {"aborted": 0, "repinned": 0, "extended": 0}
    assert game.recover_rooms(ctx2) == {"aborted": 0, "repinned": 0, "extended": 0}


def test_paused_room_pause_cap_restarts_after_long_outage(mkgame, make_settings, clock):
    """Phase 4 정책 (DESIGN §25): 일시정지 중 서버가 오래 멈췄다 와도 첫 tick 에 자동 재개되지 않는다.
    일시정지 상한을 재시작 시각부터 다시 센다."""
    g = mkgame(5)
    clock.advance(4_000)
    g.post(g.host, "pause")
    before = g.row()
    app2, ctx2, clock2 = restart(make_settings, 100_000_000, clock)  # 일시정지 상한(300s)을 한참 넘긴 중단
    assert app2.state.recover_stats["extended"] == 1
    row = row_of(ctx2, g.room_id)
    grace = ctx2.settings.restart_grace_sec * 1000
    assert row["ends_at"] is None and row["paused_remaining_ms"] == max(before["paused_remaining_ms"], grace)
    assert row["paused_at"] == clock2.now_ms() and row["version"] == before["version"] + 1
    assert game.tick_all(ctx2) == 0  # 구 정책이면 여기서 즉시 자동 재개
    assert row_of(ctx2, g.room_id)["paused_remaining_ms"] is not None
    clock2.advance(ctx2.settings.pause_max_sec * 1000 - 1)
    assert game.tick_all(ctx2) == 0
    clock2.advance(1)
    assert game.tick_all(ctx2) == 1  # 재시작 시각 + pause_max_sec 에는 자동 재개
    assert row_of(ctx2, g.room_id)["paused_remaining_ms"] is None


def test_paused_room_host_can_resume_after_restart_and_remaining_has_grace_floor(mkgame, make_settings, clock):
    g = mkgame(5)
    g.walk_to("r-intro")
    g.post(g.host, "pause")  # 남은 시간이 grace 보다 짧을 수 있도록
    with closing(g.ctx.connect()) as c:
        c.execute("UPDATE rooms SET paused_remaining_ms = 5000 WHERE id = ?", (g.room_id,))
    app2, ctx2, clock2 = restart(make_settings, 50_000_000, clock)
    row = row_of(ctx2, g.room_id)
    assert row["paused_remaining_ms"] == ctx2.settings.restart_grace_sec * 1000
    assert game.recover_rooms(ctx2) == {"aborted": 0, "repinned": 0, "extended": 1}  # 다시 호출해도 상태는 유효(상한만 재시작)
    with TestClient(app2) as client:
        r = client.post(f"/api/rooms/{g.code}/resume", json={"requestId": str(uuid.uuid4())},
                        headers={"Authorization": f"Bearer {g.host.token}"})
    assert r.status_code == 200, r.text
    row = row_of(ctx2, g.room_id)
    assert row["paused_remaining_ms"] is None and row["ends_at"] == clock2.now_ms() + ctx2.settings.restart_grace_sec * 1000


def test_result_room_gets_grace(mkgame, make_settings, clock):
    g = mkgame(4)
    g.walk_to("r-vote")
    g.to_deadline()  # 전원 기권 → 재토론
    g.to_deadline()
    g.to_deadline()
    assert g.row()["status"] == "RESULT"
    app2, ctx2, clock2 = restart(make_settings, 500_000, clock)
    row = row_of(ctx2, g.room_id)
    assert row["status"] == "RESULT" and row["ends_at"] == clock2.now_ms() + 30_000
    assert row["reveal_step"] == g.row()["reveal_step"]


def test_hash_mismatch_aborts_running_and_result(mkgame, make_settings, clock):
    g = mkgame(5)
    with closing(g.ctx.connect()) as c:
        c.execute("UPDATE rooms SET scenario_hash = ? WHERE id = ?", ("0" * 64, g.room_id))
    before = g.row()
    app2, ctx2, _ = restart(make_settings, 1000, clock)
    row = row_of(ctx2, g.room_id)
    assert row["status"] == "ABORTED" and row["ends_at"] is None and row["phase_seq"] == before["phase_seq"] + 1
    ev = [e["meta_json"] for e in g.q("SELECT meta_json FROM events WHERE type='aborted'")]
    assert len(ev) == 1 and "scenario_changed" in ev[0]


def test_legacy_hash_running_aborts_even_when_equal(mkgame, make_settings, clock, monkeypatch):
    g = mkgame(5)
    monkeypatch.setattr(game, "HASH_PREFIX", "zz:")  # 현재 해시가 구 형식이 된 상황 (저장 해시 == 현재 해시)
    _, ctx2, _ = restart(make_settings, 1000, clock)
    assert row_of(ctx2, g.room_id)["status"] == "ABORTED"


def test_legacy_hash_lobby_repinned(mkgame, make_settings, clock, monkeypatch):
    g = mkgame(5, start=False)
    with closing(g.ctx.connect()) as c:
        c.execute("UPDATE rooms SET scenario_hash = ? WHERE id = ?", ("legacyhash", g.room_id))
    monkeypatch.setattr(game, "HASH_PREFIX", "h2:")
    app2, ctx2, _ = restart(make_settings, 1000, clock)
    row = row_of(ctx2, g.room_id)
    assert row["status"] == "LOBBY" and row["scenario_hash"] == g.rv.hash
    assert app2.state.recover_stats["repinned"] == 1


def test_lobby_changed_hash_with_new_format_untouched(mkgame, make_settings, clock, monkeypatch):
    g = mkgame(5, start=False)
    monkeypatch.setattr(game, "HASH_PREFIX", "h2:")
    with closing(g.ctx.connect()) as c:
        c.execute("UPDATE rooms SET scenario_hash = ? WHERE id = ?", ("h2:other", g.room_id))
    _, ctx2, _ = restart(make_settings, 1000, clock)
    assert row_of(ctx2, g.room_id)["scenario_hash"] == "h2:other"  # 시작 시 scenario_changed 로 거부됨


def test_state_and_play_continue_after_restart(mkgame, make_settings, clock):
    g = mkgame(5)
    g.walk_to("r-vote")
    app2, ctx2, clock2 = restart(make_settings, 10_000_000, clock)
    with TestClient(app2) as c2:
        h = g.host.h
        st = c2.get(f"/api/rooms/{g.code}/state", headers=h).json()
        assert st["room"]["status"] == "RUNNING" and st["phase"]["roundId"] == "r-vote"
        assert st["phase"]["endsAt"] == clock2.now_ms() + 30_000 or st["phase"]["endsAt"] > clock2.now_ms()
        cast = g.rv.cast
        r = c2.post(f"/api/rooms/{g.code}/vote", json={"requestId": "66666666-6666-4666-8666-666666666666",
                                                       "target": next(x for x in cast if x != g.char(g.host))}, headers=h)
        assert r.status_code == 200


def test_ticker_loop_runs_and_stops_cleanly(mkgame, make_settings, clock):
    import time
    g = mkgame(5)
    app2 = create_app(make_settings(ticker_enabled=True, ticker_interval_ms=20))
    clock._now = g_row(app2, g.room_id)["ends_at"]  # 복구가 늘린 유예 시간이 지난 시점
    with TestClient(app2):  # lifespan 시작 → 루프 가동
        for _ in range(100):
            if g_row(app2, g.room_id)["round_index"] == 1:
                break
            time.sleep(0.02)
    assert g_row(app2, g.room_id)["round_index"] >= 1  # 종료 시 예외 없이 빠져나왔다


def g_row(app, room_id):
    return row_of(app.state.ctx, room_id)
