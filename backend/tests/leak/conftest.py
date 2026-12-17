import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import ManualClock, Settings

from .harness import SERVER_SECRET, P, Rec_Client, make_scenario_root, rid


@pytest.fixture(scope="session")
def scen(tmp_path_factory):
    root, reg = make_scenario_root(tmp_path_factory.mktemp("leakscen"))
    return root, reg


@pytest.fixture(scope="session")
def reg(scen):
    return scen[1]


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def make_settings(tmp_path, scen, clock):
    def _mk(**kw):
        kw.setdefault("public_base_url", "http://test.local")
        return Settings(server_secret=SERVER_SECRET, db_path=str(tmp_path / "leak.db"), scenario_roots=[scen[0]],
                        clock=clock, **kw)
    return _mk


@pytest.fixture
def make_app(make_settings):
    def _mk(**kw):
        return create_app(make_settings(**kw))
    return _mk


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def rc(client):
    return Rec_Client(client)


@pytest.fixture
def db_path(app):
    return app.state.ctx.settings.db_path


class Game:
    def __init__(self, rc: Rec_Client, code: str, players: list, size: int):
        self.rc, self.code, self.players, self.size = rc, code, players, size

    @property
    def host(self) -> P:
        return self.players[0]

    def url(self, tail: str) -> str:
        return f"/api/rooms/{self.code}/{tail}"

    def post(self, p, tail, body=None, request_id=None, **kw):
        b = dict(body or {})
        b["requestId"] = request_id or rid()
        return self.rc.post(p, self.url(tail), b, **kw)

    def get(self, p, tail, **kw):
        return self.rc.get(p, self.url(tail), **kw)

    def join(self, nick):
        r = self.rc.post(None, self.url("join"), {"requestId": rid(), "nickname": nick})
        assert r.status_code == 201, r.text
        j = r.json()
        p = P(j["playerId"], j["token"], j["seatNo"], nick)
        self.players.append(p)
        return p

    def start(self):
        for p in self.players:
            assert self.post(p, "ready", {"ready": True}).status_code == 200
        self.rc.phase = "post"   # the /start response itself already carries post-start state
        r = self.post(self.host, "start")
        assert r.status_code == 200, r.text
        for p in self.players:
            p.cid = self.get(p, "state").json()["you"]["characterId"]
        return r


def new_game(rc: Rec_Client, size: int, nick="방장", start=False, fill=True) -> Game:
    r = rc.post(None, "/api/rooms", {"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": size, "nickname": nick})
    assert r.status_code == 201, r.text
    j = r.json()
    g = Game(rc, j["roomCode"], [P(j["playerId"], j["token"], j["seatNo"], nick)], size)
    for i in range(1, size if fill else 1):
        g.join(f"참가자{i}")
    if start:
        g.start()
    return g


@pytest.fixture
def mk(rc):
    return lambda size=5, start=False, fill=True: new_game(rc, size, start=start, fill=fill)
