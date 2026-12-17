"""게임 진행 테스트 공통: FakeClock, 접속 상태를 흉내 내는 알림기, 방 헬퍼. EP.00(공개 예제)만 사용한다."""
import json
import uuid
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.context import NullNotifier
from app.main import create_app
from app.scenario.loader import load_package
from app.services import game
from app.settings import ManualClock, Settings

REPO = Path(__file__).resolve().parents[3]
EP00 = REPO / "backend" / "scenarios" / "ep00-lost-trophy"
SECRET = b"game-test-secret-0123456789abcdef0123"


class FakeNotifier(NullNotifier):
    def __init__(self):
        self.present: dict[str, set[str]] = {}
        self.notified: list[str] = []

    def notify(self, room_id):
        self.notified.append(room_id)

    def presence(self, room_id):
        return set(self.present.get(room_id, ()))


def rid() -> str:
    return str(uuid.uuid4())


@pytest.fixture(autouse=True)
def _hash_prefix(monkeypatch):
    """Schema 에이전트의 `h2:` 해시가 반영되기 전에도 복구 테스트가 동작하도록 접두사를 현재 해시 형식에 맞춘다."""
    rv = load_package(EP00).variants[5]
    if not rv.hash.startswith("h2:"):
        monkeypatch.setattr(game, "HASH_PREFIX", "")


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def make_settings(tmp_path, clock):
    def _mk(**kw):
        kw.setdefault("db_path", str(tmp_path / "game.db"))
        kw.setdefault("clock", clock)
        kw.setdefault("ticker_enabled", False)
        return Settings(server_secret=SECRET, scenario_roots=[EP00.parent], public_base_url="http://test.local", **kw)
    return _mk


@pytest.fixture
def app(make_settings):
    a = create_app(make_settings())
    a.state.ctx.notifier = FakeNotifier()
    return a


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def ctx(app):
    return app.state.ctx


@pytest.fixture
def rvs():
    pkg = load_package(EP00)
    return pkg.variants


class Player:
    def __init__(self, pid, token, seat, nick):
        self.id, self.token, self.seat, self.nick = pid, token, seat, nick

    @property
    def h(self):
        return {"Authorization": f"Bearer {self.token}"}


class G:
    """한 방의 진행을 다루는 테스트 헬퍼."""

    def __init__(self, client, ctx, clock, rvs, size):
        self.client, self.ctx, self.clock, self.size = client, ctx, clock, size
        self.rv = rvs[size]
        r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": size, "nickname": "방장"})
        assert r.status_code == 201, r.text
        j = r.json()
        self.code = j["roomCode"]
        self.players = [Player(j["playerId"], j["token"], j["seatNo"], "방장")]
        for i in range(1, size):
            r = client.post(f"/api/rooms/{self.code}/join", json={"requestId": rid(), "nickname": f"참가자{i}"})
            assert r.status_code == 201, r.text
            j = r.json()
            self.players.append(Player(j["playerId"], j["token"], j["seatNo"], f"참가자{i}"))
        self.room_id = self.row()["id"]

    # ── 기본 ──
    @property
    def host(self):
        return self.players[0]

    def post(self, p, tail, body=None, request_id=None):
        b = dict(body or {})
        b["requestId"] = request_id or rid()
        if tail in ("round/ready", "round/unready", "investigate") and "roundIndex" not in b:
            b["roundIndex"] = max(self.row()["round_index"], 0)  # 실제 클라이언트처럼 현재 라운드를 보낸다 (누락은 raw 로 따로 검증)
        return self.client.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=p.h)

    def raw_post(self, p, tail, body):
        return self.client.post(f"/api/rooms/{self.code}/{tail}", json=body, headers=p.h)

    def state(self, p):
        r = self.client.get(f"/api/rooms/{self.code}/state", headers=p.h)
        assert r.status_code == 200, r.text
        return r.json()

    def row(self):
        with closing(self.ctx.connect()) as c:
            return c.execute("SELECT * FROM rooms WHERE code = ?", (self.code,)).fetchone()

    def q(self, sql, *args):
        with closing(self.ctx.connect()) as c:
            return c.execute(sql, args).fetchall()

    def start(self):
        for p in self.players:
            assert self.post(p, "ready", {"ready": True}).status_code == 200
        r = self.post(self.host, "start")
        assert r.status_code == 200, r.text
        return self

    # ── 시간 ──
    def tick(self):
        return game.tick_all(self.ctx)

    def to_deadline(self):
        """현재 단계의 종료 시각까지 시계를 보내고 tick 1회."""
        row = self.row()
        self.clock._now = max(self.clock.now_ms(), row["ends_at"])
        return self.tick()

    def connect(self, *players):
        self.ctx.notifier.present[self.room_id] = {p.id for p in (players or self.players)}

    def rid_of(self):
        return self.row()["round_index"]

    def round_id(self):
        return self.rv.rounds[self.row()["round_index"]].id

    def walk_to(self, round_id):
        guard = 0
        while self.row()["status"] == "RUNNING" and self.round_id() != round_id:
            self.to_deadline()
            guard += 1
            assert guard < 30
        return self

    # ── 역할 ──
    def char(self, p):
        return self.state(p)["you"]["characterId"]

    def by_char(self):
        return {self.char(p): p for p in self.players}

    @property
    def culprit_id(self):
        return self.rv.solution.culpritId

    def vote_all(self, target_for):
        """target_for(player, char) -> 대상 캐릭터 ID 또는 None."""
        for p in self.players:
            c = self.char(p)
            r = self.post(p, "vote", {"target": target_for(p, c)})
            assert r.status_code == 200, r.text

    def play_to_result(self, target_for):
        self.walk_to("r-vote")
        self.vote_all(target_for)
        return self

    def finish(self):
        guard = 0
        while self.row()["status"] in ("RESULT",):
            self.to_deadline()
            guard += 1
            assert guard < 10
        return self


@pytest.fixture
def mkgame(client, ctx, clock, rvs):
    def _mk(size=5, start=True):
        g = G(client, ctx, clock, rvs, size)
        return g.start() if start else g
    return _mk


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False)
