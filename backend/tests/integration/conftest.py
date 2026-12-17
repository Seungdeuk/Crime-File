import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import ManualClock, Settings

from .helpers import EP00, SERVER_SECRET, create_room, full_room, started_room


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def settings(tmp_path, clock):
    return Settings(server_secret=SERVER_SECRET, db_path=str(tmp_path / "it.db"), scenario_roots=[EP00.parent],
                    clock=clock, public_base_url="http://test.local", trusted_proxy=True)


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def ctx(app):
    return app.state.ctx


@pytest.fixture
def db(ctx):
    """읽기 전용 확인용 직접 DB 연결 (검증에만 사용)."""
    conn = ctx.connect()
    yield conn
    conn.close()


@pytest.fixture
def mk(client):
    class M:
        create = staticmethod(lambda size=5, nick="방장": create_room(client, size, nick))
        full = staticmethod(lambda size=5: full_room(client, size))
        started = staticmethod(lambda size=5: started_room(client, size))
    return M
