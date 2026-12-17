import json
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.realtime import hub as hubmod

from .conftest import closed_code, full_room, norm, open_ws, recv_state, url, create_room, rid


def get_state(room, p):
    r = room.get(p, "state")
    assert r.status_code == 200
    return r.json()


def test_auth_success_state_equals_rest(client):
    room = full_room(client, 4)
    for p in room.players:
        cm, ws = open_ws(client, room.code, p.token)
        with cm:
            first = ws.receive_json()
            assert first["type"] == "state"
            rest = get_state(room, p)
            ws_state = first["payload"]
            # connected 만 REST(presence 반영 여부)와 다를 수 있으므로 같은 presence 상태로 비교
            assert ws_state["version"] == rest["version"]
            assert ws_state["you"] == rest["you"]
            assert ws_state["room"] == rest["room"]
            a = json.loads(json.dumps(ws_state)); b = json.loads(json.dumps(rest))
            for d in (a, b):
                d.pop("serverTime")
                for pl in d["players"]:
                    pl.pop("connected")
            assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
            me = next(x for x in ws_state["players"] if x["playerId"] == p.id)
            assert me["connected"] is True


def test_state_identical_to_rest_while_connected(client):
    room = full_room(client, 4)
    cm, ws = open_ws(client, room.code, room.host.token)
    with cm:
        ws_state = recv_state(ws)
        assert norm(ws_state) == norm(get_state(room, room.host))


def test_auth_timeout_closes_4401(client, monkeypatch):
    monkeypatch.setattr(hubmod, "AUTH_TIMEOUT_SEC", 0.3)
    room = create_room(client, 4)
    with client.websocket_connect(url(room.code)) as ws:
        assert closed_code(ws) == 4401


def test_bad_token_unknown_room_other_room_token(client):
    room = create_room(client, 4)
    other = create_room(client, 4)
    cases = [
        (room.code, "garbage"),
        (room.code, room.host.token[:-3] + "xyz"),
        ("ZZZZZZ", room.host.token),
        (room.code, other.host.token),
        (other.code, room.host.token),
    ]
    codes = set()
    for code, token in cases:
        with client.websocket_connect(url(code)) as ws:
            ws.send_json({"type": "auth", "token": token})
            codes.add(closed_code(ws))
    assert codes == {4401}


@pytest.mark.parametrize("raw", ["not json", "[]", '{"type":"state"}', '{"type":"auth"}', '{"type":"auth","token":5}'])
def test_bad_first_message(client, raw):
    room = create_room(client, 4)
    with client.websocket_connect(url(room.code)) as ws:
        ws.send_text(raw)
        assert closed_code(ws) == 4401


def test_ready_toggle_pushes_to_other_player(client):
    room = full_room(client, 4)
    a, b = room.players[0], room.players[1]
    cma, wsa = open_ws(client, room.code, a.token)
    cmb, wsb = open_ws(client, room.code, b.token)
    with cma, cmb:
        sa = recv_state(wsa, lambda s: all(p["connected"] for p in s["players"] if p["playerId"] in (a.id, b.id)))
        recv_state(wsb)
        v0 = sa["version"]
        assert room.post(b, "ready", {"ready": True}).status_code == 200
        s = recv_state(wsa, lambda s: s["version"] > v0)
        bb = next(p for p in s["players"] if p["playerId"] == b.id)
        assert bb["ready"] is True
        assert s["version"] == get_state(room, a)["version"]
        # 자기 자신에게도 push
        sb = recv_state(wsb, lambda s: s["you"]["ready"] is True)
        assert sb["you"]["playerId"] == b.id


def test_connected_flags_update(client):
    room = full_room(client, 4)
    a, b = room.players[0], room.players[1]
    cma, wsa = open_ws(client, room.code, a.token)
    with cma:
        s = recv_state(wsa)
        assert {p["playerId"]: p["connected"] for p in s["players"]}[b.id] is False
        cmb, wsb = open_ws(client, room.code, b.token)
        with cmb:
            recv_state(wsa, lambda s: next(p for p in s["players"] if p["playerId"] == b.id)["connected"])
        recv_state(wsa, lambda s: not next(p for p in s["players"] if p["playerId"] == b.id)["connected"])


def test_revoke_on_recover(client):
    room = full_room(client, 4)
    p = room.players[1]
    cm, ws = open_ws(client, room.code, p.token)
    with cm:
        recv_state(ws)
        r = room.post(p, "me/recovery-code")
        assert r.status_code == 200
        code = r.json()["recoveryCode"]
        rr = client.post(f"/api/rooms/{room.code}/recover", json={"seatNo": p.seat, "recoveryCode": code})
        assert rr.status_code == 200
        new = rr.json()
        assert closed_code(ws) == 4001
    assert client.get(f"/api/rooms/{room.code}/state", headers=p.h).status_code == 401
    cm2, ws2 = open_ws(client, room.code, new["token"])
    with cm2:
        assert recv_state(ws2)["you"]["playerId"] == p.id
    cm3, ws3 = open_ws(client, room.code, p.token)
    with cm3:
        assert closed_code(ws3) == 4401


def test_leave_in_lobby_closes_socket(client):
    room = full_room(client, 4)
    p = room.players[2]
    cm, ws = open_ws(client, room.code, p.token)
    with cm:
        recv_state(ws)
        assert room.post(p, "leave").status_code == 200
        assert closed_code(ws) == 4001


def test_stale_token_closed_on_next_push(client, app):
    """revoke 알림이 없어도(토큰 해시 변경) 다음 push 에서 4001."""
    room = full_room(client, 4)
    p = room.players[1]
    cm, ws = open_ws(client, room.code, p.token)
    with cm:
        recv_state(ws)
        ctx = app.state.ctx
        from contextlib import closing
        with closing(ctx.connect()) as conn:
            conn.execute("UPDATE players SET token_version = token_version + 1 WHERE id = ?", (p.id,))
        ctx.notifier.notify(_room_id(ctx, room.code)[0])
        assert closed_code(ws) == 4001


def _room_id(ctx, code):
    from contextlib import closing
    with closing(ctx.connect()) as conn:
        return [conn.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()["id"]]


def test_reconnect_restores_state_after_start(client):
    room = full_room(client, 4)
    room.ready_all()
    room.start()
    p = room.players[1]
    cm, ws = open_ws(client, room.code, p.token)
    with cm:
        s1 = recv_state(ws)
    cm, ws = open_ws(client, room.code, p.token)
    with cm:
        s2 = recv_state(ws)
    assert s1["room"]["status"] != "LOBBY"
    assert s1["you"].get("characterId") and s1["you"] == s2["you"]
    assert s1["version"] == s2["version"] == get_state(room, p)["version"]
    assert s1["phase"] == s2["phase"]


def test_malformed_and_oversized_messages(client):
    room = full_room(client, 4)
    a, b = room.players[0], room.players[1]
    cm, ws = open_ws(client, room.code, a.token)
    with cm:
        recv_state(ws)
        ws.send_text("garbage")
        ws.send_text('{"type":"nope"}')
        ws.send_bytes(b"\x00\x01")
        ws.send_text("[1,2,3]")
        ws.send_json({"type": "pong"})
        v0 = get_state(room, a)["version"]
        assert room.post(b, "ready", {"ready": True}).status_code == 200
        assert recv_state(ws, lambda s: s["version"] > v0)  # 아직 살아있다
        ws.send_text("x" * 5000)
        assert closed_code(ws) == 1009
    # 서버는 계속 동작
    cm, ws = open_ws(client, room.code, b.token)
    with cm:
        assert recv_state(ws)["you"]["playerId"] == b.id


def test_rate_limit_closes_flooder_only(client):
    room = full_room(client, 4)
    a, b = room.players[0], room.players[1]
    cma, wsa = open_ws(client, room.code, a.token)
    cmb, wsb = open_ws(client, room.code, b.token)
    with cma, cmb:
        recv_state(wsa)
        recv_state(wsb)
        for _ in range(60):
            wsa.send_json({"type": "pong"})
        assert closed_code(wsa) == 4429
        v0 = get_state(room, b)["version"]
        assert room.post(a, "ready", {"ready": True}).status_code == 200
        assert recv_state(wsb, lambda s: s["version"] > v0)


def test_no_cross_player_leak(client, scen):
    root, reg = scen
    room = full_room(client, 5)
    room.ready_all()
    socks = []
    frames: dict[str, list[str]] = {p.id: [] for p in room.players}
    for p in room.players:
        socks.append((p, *open_ws(client, room.code, p.token)))
    try:
        room.start()
        for p, cm, ws in socks:
            for _ in range(30):
                msg = ws.receive_json()
                frames[p.id].append(json.dumps(msg, ensure_ascii=False))
                if msg["type"] == "state" and msg["payload"]["room"]["status"] != "LOBBY":
                    break
    finally:
        for _, cm, _ in socks:
            cm.__exit__(None, None, None)
    sentinels = list(reg["global"])
    for variant in reg["roles"].values():
        for fields in variant.values():
            for vals in fields.values():
                sentinels.extend(vals)
    assert sentinels
    for pid, fs in frames.items():
        blob = "\n".join(fs)
        assert "characterId" in blob
        for s in sentinels:
            assert s not in blob
        for key in ("isCulprit", "culpritBrief", "solution", "pointsTo", "tags", "token_hash", "secrets"):
            assert key not in blob
        # 타인의 you 정보가 들어있지 않다
        others = [p.id for p in room.players if p.id != pid]
        for f in fs:
            m = json.loads(f)
            if m["type"] == "state":
                assert m["payload"]["you"]["playerId"] == pid
