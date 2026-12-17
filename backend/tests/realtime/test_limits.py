import asyncio
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.realtime import hub as hubmod

from .conftest import closed_code, full_room, open_ws, recv_state, url


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_per_player_cap_rejects_newest(client, app):
    hub = app.state.hub
    hub.max_per_player = 2
    room = full_room(client, 4)
    p = room.players[0]
    cm1, ws1 = open_ws(client, room.code, p.token)
    cm2, ws2 = open_ws(client, room.code, p.token)
    with cm1, cm2:
        recv_state(ws1)
        recv_state(ws2)
        cm3, ws3 = open_ws(client, room.code, p.token)
        with cm3:
            assert closed_code(ws3) == 4429
        # 기존 소켓은 그대로 동작
        other = room.players[1]
        assert room.post(other, "ready", {"ready": True}).status_code == 200
        recv_state(ws1, lambda s: any(x["ready"] for x in s["players"]))
        recv_state(ws2, lambda s: any(x["ready"] for x in s["players"]))
    assert wait_for(lambda: not hub.presence(next(iter(hub._conns), "")) if hub._conns else True)
    # 해제 후에는 다시 연결 가능
    cm4, ws4 = open_ws(client, room.code, p.token)
    with cm4:
        assert recv_state(ws4)["you"]["playerId"] == p.id


def test_per_room_cap(client, app):
    hub = app.state.hub
    hub.max_per_room = 3
    room = full_room(client, 5)
    socks = [open_ws(client, room.code, p.token) for p in room.players[:3]]
    try:
        for _, ws in socks:
            recv_state(ws)
        cm, ws = open_ws(client, room.code, room.players[3].token)
        with cm:
            assert closed_code(ws) == 4429
    finally:
        for cm, _ in socks:
            cm.__exit__(None, None, None)


def test_per_ip_cap_before_accept(client, app):
    hub = app.state.hub
    hub.max_per_ip = 2
    room = full_room(client, 4)
    socks = [open_ws(client, room.code, p.token) for p in room.players[:2]]
    try:
        for _, ws in socks:
            recv_state(ws)
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect(url(room.code)):
                pass
        assert e.value.code == 4429  # accept 전에 거절
    finally:
        for cm, _ in socks:
            cm.__exit__(None, None, None)
    assert wait_for(lambda: not hub._ip_total)
    cm, ws = open_ws(client, room.code, room.host.token)
    with cm:
        recv_state(ws)


def test_pending_unauthenticated_cap_and_deadline(client, app, monkeypatch):
    hub = app.state.hub
    hub.max_pending_per_ip = 2
    monkeypatch.setattr(hubmod, "AUTH_TIMEOUT_SEC", 0.5)
    room = full_room(client, 4)
    cms = [client.websocket_connect(url(room.code)) for _ in range(2)]
    wss = [cm.__enter__() for cm in cms]
    try:
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect(url(room.code)):
                pass
        assert e.value.code == 4429
        for ws in wss:  # 인증 기한 후 닫힌다
            assert closed_code(ws) == 4401
        assert wait_for(lambda: not hub._ip_pending and not hub._ip_total)
    finally:
        for cm in cms:
            cm.__exit__(None, None, None)
    cm, ws = open_ws(client, room.code, room.host.token)
    with cm:
        recv_state(ws)


def test_oversized_first_message_rejected(client):
    room = full_room(client, 4)
    with client.websocket_connect(url(room.code)) as ws:
        ws.send_text("x" * 2000)
        assert closed_code(ws) == 4401


def test_notify_burst_is_coalesced(client, app):
    hub = app.state.hub
    room = full_room(client, 4)
    from contextlib import closing
    with closing(app.state.ctx.connect()) as conn:
        rid = conn.execute("SELECT id FROM rooms WHERE code = ?", (room.code,)).fetchone()["id"]
    cm, ws = open_ws(client, room.code, room.host.token)
    with cm:
        recv_state(ws)
        calls = 0
        orig = hub._build_frame

        def counting(c):
            nonlocal calls
            calls += 1
            return orig(c)

        hub._build_frame = counting
        for _ in range(100):
            hub.notify(rid)
        recv_state(ws)
        time.sleep(0.2)
        assert 1 <= calls <= 3, calls


def test_stuck_client_does_not_block_others(client, app, monkeypatch):
    hub = app.state.hub
    monkeypatch.setattr(hubmod, "SEND_TIMEOUT_SEC", 0.3)
    room = full_room(client, 4)
    a, b = room.players[0], room.players[1]
    cma, wsa = open_ws(client, room.code, a.token)
    cmb, wsb = open_ws(client, room.code, b.token)
    with cma, cmb:
        recv_state(wsa)
        recv_state(wsb)
        stuck = next(c for cs in hub._conns.values() for c in cs if c.player_id == a.id)

        async def hang(_text):
            await asyncio.sleep(30)

        stuck.ws = type("W", (), {"send_text": staticmethod(hang)})()
        t0 = time.time()
        assert room.post(b, "ready", {"ready": True}).status_code == 200
        s = recv_state(wsb, lambda s: s["you"]["ready"])
        assert s["you"]["ready"] and time.time() - t0 < 2
        assert wait_for(lambda: stuck not in hub._conns.get(stuck.room_id, ()))
