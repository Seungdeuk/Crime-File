"""Phase 5 Backend: D-11 제목, 만료/무효 구분, 닉네임 혼동, 헬스 체크·로그, 일시 장애(DB 잠금·재시작)와 멱등 재시도."""
import json
import logging
import sqlite3
import uuid
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import logs
from app.services.rooms import nick_key, nick_skeleton
from app.settings import Settings

from .conftest import create_room, full_room, rid


def _edit(path, fn):
    d = json.loads(path.read_text(encoding="utf-8"))
    fn(d)
    path.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def _row(ctx, code):
    with closing(ctx.connect()) as conn:
        return conn.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()


def _count(ctx, sql, *args):
    with closing(ctx.connect()) as conn:
        return conn.execute(sql, args).fetchone()[0]


# ───────────────────────── D-11 ─────────────────────────


def _change_scenario(scen, title):
    d = scen[0] / "ep00-lost-trophy"
    _edit(d / "scenario.json", lambda j: j.update(title=title))
    for f in (d / "variants").glob("*.json"):
        _edit(f, lambda j: j["solution"].update(motive=j["solution"]["motive"] + " (수정)"))


def test_changed_lobby_keeps_title_after_restart(make_app, scen):
    with TestClient(make_app()) as c1:
        room = full_room(c1, 4)
        room.ready_all()
        old_hash = _row(c1.app.state.ctx, room.code)["scenario_hash"]
    _change_scenario(scen, "바뀐 제목")
    app2 = make_app()
    with TestClient(app2) as c2:
        h = room.host.h
        st = c2.get(f"/api/rooms/{room.code}/state", headers=h).json()
        assert st["room"]["status"] == "LOBBY" and st["room"]["scenarioTitle"] == "바뀐 제목"
        assert c2.get(f"/api/rooms/{room.code}/preview").json()["scenarioTitle"] == "바뀐 제목"
        r = c2.post(f"/api/rooms/{room.code}/start", json={"requestId": rid()}, headers=h)
        assert r.status_code == 409 and r.json()["error"]["code"] == "scenario_changed"
        row = _row(app2.state.ctx, room.code)
        assert row["status"] == "LOBBY" and row["scenario_hash"] == old_hash


def test_aborted_game_shows_title_but_no_new_content(make_app, scen):
    with TestClient(make_app()) as c1:
        room = full_room(c1, 4)
        room.ready_all()
        room.start()
    _change_scenario(scen, "바뀐 제목")
    with TestClient(make_app()) as c2:
        st = c2.get(f"/api/rooms/{room.code}/state", headers=room.host.h).json()
        assert st["room"]["status"] == "ABORTED" and st["room"]["scenarioTitle"] == "바뀐 제목"
        assert st.get("phase") is None and st.get("result") is None
        assert all(p.get("publicName") is None and p.get("publicBio") is None for p in st["players"])
        assert "SENTINEL" not in json.dumps(st, ensure_ascii=False)


# ───────────────────────── 만료 vs 인증 오류 ─────────────────────────


def test_401_is_distinguishable_with_one_preview_call(client, clock):
    room = create_room(client, 4)
    bad = {"Authorization": f"Bearer {room.host.id}.{'x' * 43}"}
    assert client.get(f"/api/rooms/{room.code}/state", headers=bad).status_code == 401
    assert client.get(f"/api/rooms/{room.code}/preview").status_code == 200  # 방은 있다 → 입장 정보가 무효

    clock.advance(6 * 3600 * 1000 + 1)
    assert client.get(f"/api/rooms/{room.code}/state", headers=room.host.h).status_code == 200  # 아직 정리 전
    create_room(client, 4)  # 정리는 새 방을 만들 때 실행된다
    gone = client.get(f"/api/rooms/{room.code}/state", headers=room.host.h)
    assert gone.status_code == 401 and gone.json()["error"]["code"] == "unauthorized"
    pv = client.get(f"/api/rooms/{room.code}/preview")
    assert pv.status_code == 404 and pv.json()["error"]["code"] == "room_not_found"


# ───────────────────────── 닉네임 ─────────────────────────


@pytest.mark.parametrize("first,second", [
    ("Bob", "B0b"), ("COCO", "C0C0"), ("Alice", "AIice"), ("Alice", "A1ice"), ("Alice", "A|ice"), ("Alice", "AІice"),
    ("Bill", "BiII"), ("Kim1", "KimI"), ("lan", "Ian"), ("철수0", "철수O"),
])
def test_lookalike_nickname_is_taken_in_the_same_room(client, first, second):
    room = create_room(client, 4, first)
    r = client.post(f"/api/rooms/{room.code}/join", json={"requestId": rid(), "nickname": second})
    assert r.status_code == 409 and r.json()["error"]["code"] == "nickname_taken", r.text


@pytest.mark.parametrize("first,second", [
    ("Ali", "All"), ("Team1", "TeamL"), ("Lee", "Iee"), ("l1I", "Il1"), ("O0", "0O"), ("mom", "rnom"), ("민수1", "민수2"),
])
def test_distinct_nicknames_still_allowed(client, first, second):
    room = create_room(client, 4, first)
    room.join(second)


def test_skeleton_does_not_change_stored_name_or_recovery(client, ctx):
    room = create_room(client, 4, "AIice1")
    assert room.get(room.host, "state").json()["you"]["nickname"] == "AIice1"
    assert nick_skeleton("AIice1") is not None and nick_key("AIice1") == "aiice1"
    # 규칙 도입 전에 저장된 닮은 이름 두 개가 있어도 기존 참가자의 상태 조회·복구(좌석 번호 기준)는 그대로다
    b = room.join("철수")
    with closing(ctx.connect()) as conn:
        conn.execute("UPDATE players SET nickname = 'Alice1' WHERE id = ?", (b.id,))
    assert room.get(b, "state").status_code == 200
    code = room.post(b, "me/recovery-code").json()["recoveryCode"]
    r = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": b.seat, "recoveryCode": code})
    assert r.status_code == 200 and r.json()["playerId"] == b.id


# ───────────────────────── 헬스 체크·로그 ─────────────────────────


def test_health_checks_database_without_details(client, ctx, tmp_path, caplog):
    assert client.get("/api/health").json() == {"ok": True}
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database" * 100)
    ctx.settings.db_path = str(broken)
    r = client.get("/api/health")
    assert r.status_code == 503 and r.headers["cache-control"] == "no-store"
    assert r.json() == {"error": {"code": "unavailable", "message": "서버를 사용할 수 없습니다."}}
    assert "broken.db" not in r.text + caplog.text


def test_health_fails_when_schema_is_gone(client, ctx, tmp_path):
    ctx.settings.db_path = str(tmp_path / "empty.db")
    assert client.get("/api/health").status_code == 503


def test_log_level_from_env_only_affects_app_logger():
    env = {"CRIMEFILE_DEV": "1"}
    assert Settings.from_env(env).log_level == "INFO"
    assert Settings.from_env({**env, "LOG_LEVEL": "warning"}).log_level == "warning"
    app_log, root = logging.getLogger("crimefile"), logging.getLogger()
    before = root.level
    try:
        logs.configure("warning")
        assert app_log.level == logging.WARNING and logging.getLogger("crimefile.realtime").getEffectiveLevel() == logging.WARNING
        logs.configure("DEBUG")
        assert app_log.level == logging.DEBUG and root.level == before
        logs.configure("nonsense")
        assert app_log.level == logging.INFO
    finally:
        logs.configure("INFO")


def test_websocket_frame_logs_are_dropped(app, caplog):
    wire = logging.getLogger("uvicorn.error")
    with caplog.at_level(logging.DEBUG, logger="uvicorn.error"):
        wire.debug("< %s", "TEXT secret-token-frame")
        wire.debug("> %s", "TEXT secret-state-frame")
        wire.debug("connection open")
    assert "secret-" not in caplog.text and "connection open" in caplog.text


def test_unhandled_error_logs_type_and_place_only(client, ctx, monkeypatch, caplog):
    import app.api.rooms as rooms
    room = create_room(client, 4)

    def boom(*a, **k):
        raise ValueError("SENTINEL_solution_in_exception_message")
    monkeypatch.setattr(rooms.svc, "set_ready", boom)
    # raise_server_exceptions=True(기본)인 client 에서 예외가 올라오지 않는다 = uvicorn 이 traceback 을 기록할 일이 없다
    r = room.post(room.host, "ready", {"ready": True})
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"
    assert "ValueError" in caplog.text and "SENTINEL" not in caplog.text + r.text and room.host.token not in caplog.text


# ───────────────────────── 일시 장애와 멱등 재시도 ─────────────────────────


class _Locked:
    """다른 프로세스(백업 도구 등)가 쓰기 잠금을 잡은 상황."""

    def __init__(self, ctx):
        self.ctx = ctx

    def __enter__(self):
        self.ctx.busy_timeout_ms = 50
        self.conn = sqlite3.connect(self.ctx.settings.db_path, isolation_level=None)
        self.conn.execute("BEGIN IMMEDIATE")

    def __exit__(self, *exc):
        self.conn.execute("ROLLBACK")
        self.conn.close()
        self.ctx.busy_timeout_ms = 5000


def _busy(r):
    assert r.status_code == 503 and r.json()["error"]["code"] == "server_busy", r.text
    assert r.headers["retry-after"] == "1" and "no-store" in r.headers["cache-control"]


def _retry_once_applied(send):
    """잠금이 풀린 뒤 같은 requestId: 처음은 실행, 다음은 duplicate."""
    first, second = send(), send()
    assert first.status_code in (200, 201), first.text
    assert second.status_code == 200, second.text
    assert not first.json().get("duplicate") and second.json()["duplicate"] is True
    return first.json(), second.json()


def test_locked_db_create_and_join_retry_safe(client, ctx):
    create_body = {"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "host"}
    with _Locked(ctx):
        _busy(client.post("/api/rooms", json=create_body))
        assert client.get("/api/health").status_code == 200  # 읽기는 가능 (WAL)
    a, b = _retry_once_applied(lambda: client.post("/api/rooms", json=create_body))
    assert a["token"] == b["token"] and _count(ctx, "SELECT COUNT(*) FROM rooms") == 1

    join_body = {"requestId": rid(), "nickname": "guest"}
    url = f"/api/rooms/{a['roomCode']}/join"
    with _Locked(ctx):
        _busy(client.post(url, json=join_body))
    j1, j2 = _retry_once_applied(lambda: client.post(url, json=join_body))
    assert j1["token"] == j2["token"] and _count(ctx, "SELECT COUNT(*) FROM players") == 2


def test_locked_db_lobby_and_game_actions_retry_safe(client, ctx):
    room = full_room(client, 4)
    for p in room.players:
        key = rid()
        with _Locked(ctx):
            _busy(room.post(p, "ready", {"ready": True}, request_id=key))
        _retry_once_applied(lambda: room.post(p, "ready", {"ready": True}, request_id=key))
    for tail, check in (("start", "SELECT COUNT(*) FROM events WHERE type = 'started'"),
                        ("pause", "SELECT pause_count FROM rooms"),
                        ("resume", "SELECT COUNT(*) FROM events WHERE type = 'resumed'")):
        key = rid()
        with _Locked(ctx):
            _busy(room.post(room.host, tail, request_id=key))
        _retry_once_applied(lambda: room.post(room.host, tail, request_id=key))
        assert _count(ctx, check) == 1, tail


@pytest.mark.parametrize("tail,body", [("ready", {"ready": True}), ("transfer-host", None)])
def test_error_after_commit_then_retry_is_duplicate(client, ctx, monkeypatch, tail, body):
    """행동은 커밋됐는데 응답(상태 생성)이 실패해 5xx 가 난 경우."""
    import app.api.rooms as rooms
    room = create_room(client, 4)
    guest = room.join("guest")
    payload = body if body is not None else {"toPlayerId": guest.id}
    key = rid()
    real = rooms._state

    def locked_after_commit(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(rooms, "_state", locked_after_commit)
    _busy(room.post(room.host, tail, payload, request_id=key))
    monkeypatch.setattr(rooms, "_state", real)
    version = _row(ctx, room.code)["version"]
    r = room.post(room.host, tail, payload, request_id=key)
    assert r.status_code == 200 and r.json()["duplicate"] is True, r.text
    assert _row(ctx, room.code)["version"] == version


def test_locked_db_recover_is_not_reported_as_wrong_code(client, ctx):
    room = create_room(client, 4)
    guest = room.join("guest")
    code = room.post(guest, "me/recovery-code").json()["recoveryCode"]
    body = {"seatNo": guest.seat, "recoveryCode": code}
    with _Locked(ctx):
        for _ in range(8):  # 좌석 잠금 한도(5회)를 넘겨도 실패로 쌓이지 않는다
            _busy(client.post(f"/api/rooms/{room.code}/recover", json=body))
        _busy(client.post("/api/rooms/ZZZZZZ/recover", json=body))  # 없는 방도 같은 응답
    r = client.post(f"/api/rooms/{room.code}/recover", json=body)
    assert r.status_code == 200 and r.json()["playerId"] == guest.id


def test_retry_after_server_restart_is_idempotent(make_app):
    create_body = {"requestId": str(uuid.uuid4()), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "host"}
    join_body = {"requestId": str(uuid.uuid4()), "nickname": "guest"}
    with TestClient(make_app()) as c1:
        a = c1.post("/api/rooms", json=create_body).json()
        j = c1.post(f"/api/rooms/{a['roomCode']}/join", json=join_body).json()
    app2 = make_app()
    with TestClient(app2) as c2:
        r = c2.post("/api/rooms", json=create_body)
        assert r.status_code == 200 and r.json()["duplicate"] is True and r.json()["token"] == a["token"]
        r = c2.post(f"/api/rooms/{a['roomCode']}/join", json=join_body)
        assert r.status_code == 200 and r.json()["token"] == j["token"]
        assert _count(app2.state.ctx, "SELECT COUNT(*) FROM players") == 2


def test_ws_state_is_resent_after_transient_build_failure(app, client, monkeypatch):
    room = create_room(client, 4)
    hub = app.state.hub
    real, calls = hub._build_frame, []

    def flaky(c):
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(c)
    monkeypatch.setattr(hub, "_build_frame", flaky)
    with client.websocket_connect(f"/api/rooms/{room.code}/ws") as ws:
        ws.send_json({"type": "auth", "token": room.host.token})
        assert ws.receive_json()["type"] == "state"
    assert len(calls) >= 2


def test_writer_queue_timeout_is_server_busy_and_released(client, ctx):
    """이 프로세스의 다른 쓰기가 오래 걸려 순서를 기다리다 시간이 지나면 DB 잠금과 같은 503."""
    room = create_room(client, 4)
    key = rid()
    ctx.busy_timeout_ms = 50
    with ctx.writer():
        _busy(room.post(room.host, "ready", {"ready": True}, request_id=key))
        assert room.get(room.host, "state").status_code == 200  # 읽기는 순서를 기다리지 않는다
    ctx.busy_timeout_ms = 5000
    _retry_once_applied(lambda: room.post(room.host, "ready", {"ready": True}, request_id=key))


def test_writer_is_released_after_failed_transaction(client, ctx):
    room = create_room(client, 4)
    assert room.post(room.host, "start").status_code == 409  # 트랜잭션 안에서 거절
    ctx.busy_timeout_ms = 50
    assert room.post(room.host, "ready", {"ready": True}).status_code == 200
