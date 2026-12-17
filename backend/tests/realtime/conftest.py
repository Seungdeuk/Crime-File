import json

from starlette.websockets import WebSocketDisconnect

from tests.api.conftest import (EP00, SERVER_SECRET, P, Room, app, client, clock, create_room, ctx,  # noqa: F401
                                full_room, make_app, mk, plant_sentinels, rid, scen)


def url(code: str) -> str:
    return f"/api/rooms/{code}/ws"


class _Open:
    """이미 연결된 소켓을 `with` 로 닫기 위한 래퍼 (진입 시 재연결하지 않는다)."""

    def __init__(self, cm, ws):
        self.cm, self.ws = cm, ws

    def __enter__(self):
        return self.ws

    def __exit__(self, *exc):
        return self.cm.__exit__(*exc)


def open_ws(client, room_code: str, token: str):
    """연결 + 인증 메시지 전송. (컨텍스트, ws) 를 돌려준다."""
    cm = client.websocket_connect(url(room_code))
    ws = cm.__enter__()
    ws.send_json({"type": "auth", "token": token})
    return _Open(cm, ws), ws


def recv_state(ws, pred=lambda s: True, limit: int = 30) -> dict:
    """pred 를 만족하는 state 페이로드가 올 때까지 읽는다 (ping 은 건너뜀)."""
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == "ping":
            continue
        assert msg["type"] == "state"
        if pred(msg["payload"]):
            return msg["payload"]
    raise AssertionError("expected state never arrived")


def closed_code(ws) -> int:
    try:
        for _ in range(30):
            ws.receive_json()
    except WebSocketDisconnect as e:
        return e.code
    raise AssertionError("socket did not close")


def norm(state: dict) -> str:
    s = dict(state)
    s.pop("serverTime", None)
    return json.dumps(s, sort_keys=True, ensure_ascii=False)
