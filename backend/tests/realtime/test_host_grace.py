import time

from .conftest import full_room, open_ws, recv_state


def _hub(app):
    return app.state.hub


def _wait(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def _room_id(ctx, code):
    from contextlib import closing
    with closing(ctx.connect()) as conn:
        return conn.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()["id"]


def test_host_auto_transfer_after_grace(client, app, clock):
    hub = _hub(app)
    room = full_room(client, 4)
    rid_ = _room_id(app.state.ctx, room.code)
    host, other = room.players[0], room.players[1]
    cmo, wso = open_ws(client, room.code, other.token)
    with cmo:
        recv_state(wso)
        cmh, wsh = open_ws(client, room.code, host.token)
        with cmh:
            recv_state(wsh)
        assert _wait(lambda: rid_ in hub._host_pending)
        since = hub._host_pending[rid_][1]
        grace = app.state.ctx.settings.host_grace_sec * 1000
        assert hub.evaluate_host_grace(rid_, since + grace - 1) is None
        assert room.get(other, "state").json()["you"]["isHost"] is False
        assert hub.evaluate_host_grace(rid_, since + grace) == other.id
        s = recv_state(wso, lambda s: s["you"]["isHost"])
        assert s["you"]["isHost"] is True
        assert rid_ not in hub._host_pending
        assert room.get(host, "state").json()["you"]["isHost"] is False


def test_host_reconnect_cancels(client, app):
    hub = _hub(app)
    room = full_room(client, 4)
    rid_ = _room_id(app.state.ctx, room.code)
    host, other = room.players[0], room.players[1]
    cmo, wso = open_ws(client, room.code, other.token)
    with cmo:
        recv_state(wso)
        cmh, wsh = open_ws(client, room.code, host.token)
        with cmh:
            recv_state(wsh)
        assert _wait(lambda: rid_ in hub._host_pending)
        since = hub._host_pending[rid_][1]
        cmh, wsh = open_ws(client, room.code, host.token)
        with cmh:
            recv_state(wsh)
            assert _wait(lambda: rid_ not in hub._host_pending)
            assert hub.evaluate_host_grace(rid_, since + 10**9) is None
            assert room.get(host, "state").json()["you"]["isHost"] is True


def test_no_transfer_when_no_connected_candidate(client, app):
    hub = _hub(app)
    room = full_room(client, 4)
    rid_ = _room_id(app.state.ctx, room.code)
    cmh, wsh = open_ws(client, room.code, room.host.token)
    with cmh:
        recv_state(wsh)
    assert _wait(lambda: rid_ in hub._host_pending)
    since = hub._host_pending[rid_][1]
    assert hub.evaluate_host_grace(rid_, since + 10**9) is None
    assert room.get(room.host, "state").json()["you"]["isHost"] is True


def test_host_disconnect_tracked_after_start(client, app):
    """Phase 3 §5.2: 시작 후(RUNNING)에도 방장 끊김을 추적하고 유예 후 이양한다 (이전에는 LOBBY 만)."""
    hub = _hub(app)
    room = full_room(client, 4)
    room.ready_all()
    rid_ = _room_id(app.state.ctx, room.code)
    other = room.players[1]
    cmo, wso = open_ws(client, room.code, other.token)
    with cmo:
        recv_state(wso)
        cmh, wsh = open_ws(client, room.code, room.host.token)
        with cmh:
            recv_state(wsh)
            room.start()
        assert _wait(lambda: rid_ in hub._host_pending)
        since = hub._host_pending[rid_][1]
        grace = app.state.ctx.settings.host_grace_sec * 1000
        assert hub.evaluate_host_grace(rid_, since + grace - 1) is None
        assert hub.evaluate_host_grace(rid_, since + grace) == other.id
        assert recv_state(wso, lambda s: s["you"]["isHost"])["you"]["isHost"] is True
