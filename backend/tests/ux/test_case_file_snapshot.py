"""게임 시작 때 저장한 브리핑·규칙은 파일을 고치고 서버를 다시 켜도 바뀌지 않는다 (Phase 7)."""
import json
import sqlite3

from fastapi.testclient import TestClient

from tests.investigation.helpers import make_env

from .support import env, game


def _edit(scen_dir, synopsis: str, rule: str) -> None:
    path = scen_dir / "scenario.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["publicSynopsis"], data["rules"] = synopsis, [rule]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _case(g):
    cf = g.state(g.players[0])["caseFile"]
    return cf["synopsis"], cf["rules"]


def test_running_room_keeps_briefing_and_rules_over_file_change_and_restart(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        before = _case(g)
        lobby = game(client, app, clock, d, start=False)
    _edit(d, "바뀐 브리핑", "바뀐 규칙")
    app2, clock2 = make_env(tmp_path, d.parent, "p7")
    clock2._now = clock.now_ms()
    with TestClient(app2) as client2:
        for room in (g, lobby):
            room.client, room.app, room.ctx, room.clock = client2, app2, app2.state.ctx, clock2
        assert _case(g) == before
        # 아직 시작하지 않은 방은 시작 시점의 파일 내용을 저장한다
        for p in lobby.players:
            assert lobby.post(p, "ready", {"ready": True}).status_code == 200
        assert lobby.post(lobby.players[0], "start").status_code == 200
        assert _case(lobby) == ("바뀐 브리핑", ["바뀐 규칙"])


def test_room_without_snapshot_falls_back_to_the_file(tmp_path):
    """이 기능 이전에 시작한 방(열이 비어 있음)도 그대로 열린다."""
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        before = _case(g)
        c = sqlite3.connect(tmp_path / "p7.db")
        c.execute("UPDATE rooms SET briefing_snapshot = NULL, rules_snapshot = NULL")
        c.commit()
        c.close()
        assert _case(g) == before


def test_old_database_gets_the_columns(tmp_path):
    from app.db import migrate
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE rooms (id TEXT, paused_at INTEGER, pause_count INTEGER)")
    c.execute("CREATE TABLE players (id TEXT, recovery_used_hash TEXT, recovery_used_at INTEGER)")
    migrate.apply(c)
    migrate.apply(c)  # 두 번 실행해도 안전
    assert {"briefing_snapshot", "rules_snapshot"} <= {r[1] for r in c.execute("PRAGMA table_info(rooms)")}
    c.close()


def test_image_target_is_info_only(tmp_path):
    from app.scenario import assets

    def png(w, h, pad=0):
        p = tmp_path / f"{w}x{h}x{pad}.png"
        ihdr = w.to_bytes(4, "big") + h.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00"
        p.write_bytes(b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + ihdr + b"\0" * 4
                      + pad.to_bytes(4, "big") + b"IDAT" + b"\0" * (pad + 4) + (0).to_bytes(4, "big") + b"IEND" + b"\0" * 4)
        return p

    assert assets.check_image_file(png(2048, 1000), "a") == []
    for path in (png(2049, 10), png(10, 10, assets.IMAGE_TARGET_BYTES)):
        assert [(i.level, i.code) for i in assets.check_image_file(path, "a")] == [("info", "IMAGE_ABOVE_TARGET")]
