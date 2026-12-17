"""Platform 테스트 공통: 공개 EP.00, 공개 HTTP/WS API 만 사용. 시간은 ManualClock."""
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import ManualClock, Settings
from tests.integration.helpers import EP00, SERVER_SECRET, P, Room, create_room, full_room, rid  # noqa: F401
from tests.realtime.conftest import closed_code, norm, recv_state, url  # noqa: F401


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def make_client(tmp_path, clock):
    """`make_client(trusted_proxy=..., **settings)` -> TestClient (컨텍스트 진입됨, 테스트 끝에 닫힘)."""
    opened: list[TestClient] = []
    counter = [0]

    def _mk(**kw) -> TestClient:
        counter[0] += 1
        kw.setdefault("trusted_proxy", False)
        s = Settings(server_secret=SERVER_SECRET, db_path=str(tmp_path / f"plat{counter[0]}.db"),
                     scenario_roots=[EP00.parent], clock=clock, public_base_url="http://test.local", **kw)
        c = TestClient(create_app(s))
        c.__enter__()
        opened.append(c)
        return c

    yield _mk
    for c in reversed(opened):
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def ctx(client):
    return client.app.state.ctx


@pytest.fixture
def hub(client):
    return client.app.state.hub


def open_ws(client: TestClient, room_code: str, token: str, headers: dict | None = None):
    """연결 + 인증 메시지. (컨텍스트매니저, ws). 헤더를 줄 수 있다 (X-Forwarded-For 등)."""
    cm = client.websocket_connect(url(room_code), headers=dict(headers or {}))
    ws = cm.__enter__()
    ws.send_json({"type": "auth", "token": token})
    return cm, ws


def close_ws(cm) -> None:
    try:
        cm.__exit__(None, None, None)
    except Exception:  # noqa: BLE001
        pass


def room_id(ctx, code: str) -> str:
    with closing(ctx.connect()) as conn:
        return conn.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()["id"]


def db_one(ctx, sql: str, *args):
    with closing(ctx.connect()) as conn:
        return conn.execute(sql, args).fetchone()


def wait_for(cond, timeout: float = 3.0) -> bool:
    import time
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False
