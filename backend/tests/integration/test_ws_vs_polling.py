"""항목 9: WebSocket 과 REST 폴링의 일치, 개인별 뷰, 토큰 교체 시 4001."""
import json
import threading
import time
from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from app.realtime import install_realtime

from .helpers import P, create_room, full_room, rid


@pytest.fixture
def app(settings):
    a = create_app(settings)
    install_realtime(a)
    return a


def norm(state: dict) -> dict:
    s = json.loads(json.dumps(state))
    s.pop("serverTime", None)
    return s


class WS:
    """TestClient websocket + 타임아웃 있는 수신."""

    def __init__(self, client, code, token, auth=True):
        self.cm = client.websocket_connect(f"/api/rooms/{code}/ws")
        self.ws = self.cm.__enter__()
        if auth:
            self.ws.send_json({"type": "auth", "token": token})

    def recv(self, timeout=8.0):
        box = []

        def run():
            try:
                box.append(("ok", self.ws.receive_json()))
            except BaseException as e:  # noqa
                box.append(("err", e))

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(timeout)
        if not box:
            raise TimeoutError("no WS message")
        kind, v = box[0]
        if kind == "err":
            raise v
        return v

    def recv_state(self, timeout=8.0):
        while True:
            m = self.recv(timeout)
            if m["type"] == "state":
                return m["payload"]

    def recv_until(self, pred, timeout=10.0):
        end = time.time() + timeout
        last = None
        while time.time() < end:
            last = self.recv_state(max(0.5, end - time.time()))
            if pred(last):
                return last
        raise AssertionError(f"condition never reached, last={last}")

    def close(self):
        try:
            self.cm.__exit__(None, None, None)
        except Exception:
            pass


def test_first_frame_equals_rest(client, mk):
    room = mk.full(5)
    for p in room.players:
        w = WS(client, room.code, p.token)
        try:
            st = w.recv_state()
            assert norm(st) == norm(room.state(p))
        finally:
            w.close()


def test_action_pushes_same_version_as_rest(client, mk):
    room = mk.full(4)
    a, b = room.players[1], room.players[2]
    wb = WS(client, room.code, b.token)
    try:
        first = wb.recv_state()
        room.post(a, "ready", {"ready": True})
        st = wb.recv_until(lambda s: s["version"] > first["version"])
        rest = room.state(b)
        assert st["version"] == rest["version"] and norm(st) == norm(rest)
        assert next(p for p in st["players"] if p["playerId"] == a.id)["ready"] is True
        # start -> role info arrives, with REST equality
        room.ready_all()
        room.start()
        st = wb.recv_until(lambda s: s["room"]["status"] == "RUNNING")
        assert norm(st) == norm(room.state(b))
        assert st["you"]["characterId"]
    finally:
        wb.close()


def test_reconnect_returns_same_state(client, mk):
    room = mk.full(4)
    p = room.players[1]
    w = WS(client, room.code, p.token)
    s1 = w.recv_state()
    w.close()
    room.post(room.players[2], "ready", {"ready": True})
    w2 = WS(client, room.code, p.token)
    try:
        s2 = w2.recv_state()
        assert s2["version"] > s1["version"]
        assert norm(s2) == norm(room.state(p))
    finally:
        w2.close()
    # reconnect without any change in between gives identical frames
    w3 = WS(client, room.code, p.token); a = w3.recv_state(); w3.close()
    w4 = WS(client, room.code, p.token); b = w4.recv_state(); w4.close()
    assert a["version"] == b["version"]


def test_bad_auth_closes(client, mk):
    room = mk.full(4)
    for tok in ("garbage", mk.full(4).host.token):
        w = WS(client, room.code, tok)
        with pytest.raises(WebSocketDisconnect) as e:
            w.recv()
        assert e.value.code == 4401
        w.close()
    w = WS(client, room.code, "", auth=False)
    with pytest.raises(WebSocketDisconnect) as e:
        w.recv(timeout=10)
    assert e.value.code == 4401
    w.close()


@pytest.mark.parametrize("size", [4, 5, 6])
def test_simultaneous_players_get_only_own_view(client, mk, size):
    room = mk.full(size)
    socks = {}
    with ExitStack() as stack:
        for p in room.players:
            w = WS(client, room.code, p.token)
            stack.callback(w.close)
            socks[p.id] = w
        for p in room.players:
            assert socks[p.id].recv_state()["you"]["playerId"] == p.id
        room.ready_all()
        room.start()
        cards = {p.id: room.role(p).json() for p in room.players}
        for p in room.players:
            st = socks[p.id].recv_until(lambda s: s["room"]["status"] == "RUNNING")
            assert st["you"]["playerId"] == p.id
            assert st["you"]["characterId"] == cards[p.id]["character"]["id"]
            assert norm(st) == norm(room.state(p))
            blob = json.dumps(st, ensure_ascii=False)
            for q in room.players:
                if q.id == p.id:
                    continue
                c = cards[q.id]
                for s in c["secrets"] + c["knownFacts"] + [c["goal"], c["actingNotes"], c["whereabouts"]]:
                    assert s not in blob
                if "culpritBrief" in c:
                    assert c["culpritBrief"] not in blob
            assert "culpritBrief" not in blob and "isCulprit" not in blob
        # connected flag reflects presence
        st = room.state(room.host)
        assert all(x["connected"] for x in st["players"])


def test_recovery_closes_old_ws_with_4001(client, mk):
    room = mk.full(4)
    victim, other = room.players[1], room.players[2]
    wv, wo = WS(client, room.code, victim.token), WS(client, room.code, other.token)
    try:
        wv.recv_state(); wo.recv_state()
        code = room.recovery_code(victim)
        r = room.recover(victim.seat, code)
        assert r.status_code == 200
        with pytest.raises(WebSocketDisconnect) as e:
            wv.recv_until(lambda s: False, timeout=10)
        assert e.value.code == 4001
        # new token connects fine; the bystander's socket is unaffected and gets updates
        nv = P(victim.id, r.json()["token"], victim.seat, victim.nick)
        wn = WS(client, room.code, nv.token)
        try:
            assert wn.recv_state()["you"]["playerId"] == victim.id
        finally:
            wn.close()
        # old token cannot reconnect
        wold = WS(client, room.code, victim.token)
        with pytest.raises(WebSocketDisconnect) as e2:
            wold.recv()
        assert e2.value.code == 4401
        wold.close()
        room.post(room.host, "ready", {"ready": True})
        assert wo.recv_until(lambda s: next(p for p in s["players"] if p["playerId"] == room.host.id)["ready"])
    finally:
        wv.close(); wo.close()


def test_leave_in_lobby_closes_ws_4001(client, mk):
    room = mk.full(4)
    p = room.players[3]
    w = WS(client, room.code, p.token)
    try:
        w.recv_state()
        assert room.post(p, "leave").status_code == 200
        with pytest.raises(WebSocketDisconnect) as e:
            w.recv_until(lambda s: False, timeout=10)
        assert e.value.code == 4001
    finally:
        w.close()


def test_presence_connected_toggles(client, mk):
    room = mk.full(4)
    a, b = room.players[1], room.players[2]
    wa = WS(client, room.code, a.token)
    try:
        wa.recv_state()
        assert next(p for p in room.state(a)["players"] if p["playerId"] == b.id)["connected"] is False
        wb = WS(client, room.code, b.token)
        wb.recv_state()
        st = wa.recv_until(lambda s: next(p for p in s["players"] if p["playerId"] == b.id)["connected"])
        assert st["version"] == room.state(a)["version"]  # connected change does not bump version
        wb.close()
        wa.recv_until(lambda s: not next(p for p in s["players"] if p["playerId"] == b.id)["connected"])
    finally:
        wa.close()
