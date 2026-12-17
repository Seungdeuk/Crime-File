import json
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import ManualClock, Settings

REPO = Path(__file__).resolve().parents[3]
EP00 = REPO / "backend" / "scenarios" / "ep00-lost-trophy"
SERVER_SECRET = b"test-secret-0123456789abcdef-test"


def plant_sentinels(directory: Path) -> dict:
    """테스트용 복사본에 고유 센티널을 심는다. EP.00 원본은 건드리지 않는다.

    반환: {"roles": {variant: {char: {field: [sentinel,...]}}}, "global": [solution/evidence sentinels]}
    """
    reg: dict = {"roles": {}, "global": []}
    for f in sorted((directory / "variants").glob("*.json")):
        n = f.stem
        d = json.loads(f.read_text(encoding="utf-8"))
        reg["roles"][n] = {}
        for cid, role in d["roles"].items():
            mine: dict[str, list[str]] = {}
            s = f"SENTINEL_secrets_{n}_{cid}"
            role["secrets"] = role.get("secrets", []) + [s]
            mine["secrets"] = [s]
            k = f"SENTINEL_knownFacts_{n}_{cid}"
            role["knownFacts"] = role.get("knownFacts", []) + [k]
            mine["knownFacts"] = [k]
            if role.get("culpritBrief"):
                b = f"SENTINEL_culpritBrief_{n}_{cid}"
                role["culpritBrief"] += " " + b
                mine["culpritBrief"] = [b]
            for u in role.get("privateUpdates", []):
                b = f"SENTINEL_privateUpdate_{n}_{cid}_{u['id']}"
                u["body"] += " " + b
                mine.setdefault("privateUpdates", []).append(b)
            reg["roles"][n][cid] = mine
        sol = d["solution"]
        for field in ("motive",):
            sol[field] += f" SENTINEL_solution_{field}_{n}"
            reg["global"].append(f"SENTINEL_solution_{field}_{n}")
        sol["truth"].append(f"SENTINEL_solution_truth_{n}")
        reg["global"].append(f"SENTINEL_solution_truth_{n}")
        for cid in list(sol["endings"]):
            sol["endings"][cid] += f" SENTINEL_solution_ending_{n}_{cid}"
            reg["global"].append(f"SENTINEL_solution_ending_{n}_{cid}")
        for e in d["evidence"]:
            c = e["content"]
            tag = f"SENTINEL_evidence_{n}_{e['id']}"
            if e["type"] == "text":
                c["paragraphs"].append(tag)
            elif e["type"] == "record":
                c["lines"].append(tag)
            elif e["type"] == "chat":
                c["messages"].append({"from": c["participants"][0], "text": tag})
            else:
                continue
            reg["global"].append(tag)
        f.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return reg


@pytest.fixture
def scen(tmp_path):
    root = tmp_path / "scenarios"
    dst = root / "ep00-lost-trophy"
    shutil.copytree(EP00, dst)
    reg = plant_sentinels(dst)
    return root, reg


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def make_app(tmp_path, scen, clock):
    def _make(**kw):
        s = Settings(server_secret=SERVER_SECRET, db_path=str(tmp_path / "t.db"), scenario_roots=[scen[0]],
                     clock=clock, public_base_url="http://test.local", **kw)
        return create_app(s)
    return _make


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def ctx(app):
    return app.state.ctx


@dataclass
class P:
    id: str
    token: str
    seat: int
    nick: str

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}


def rid() -> str:
    return str(uuid.uuid4())


class Room:
    def __init__(self, client: TestClient, code: str, players: list[P], size: int):
        self.client, self.code, self.players, self.size = client, code, players, size

    @property
    def host(self) -> P:
        return self.players[0]

    def post(self, p: P, tail: str, body: dict | None = None, request_id: str | None = None):
        b = dict(body or {})
        b["requestId"] = request_id or rid()
        return self.client.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=p.h)

    def get(self, p: P, tail: str):
        return self.client.get(f"/api/rooms/{self.code}/{tail}", headers=p.h)

    def join(self, nick: str) -> P:
        r = self.client.post(f"/api/rooms/{self.code}/join", json={"requestId": rid(), "nickname": nick})
        assert r.status_code == 201, r.text
        j = r.json()
        p = P(j["playerId"], j["token"], j["seatNo"], nick)
        self.players.append(p)
        return p

    def ready_all(self):
        for p in self.players:
            assert self.post(p, "ready", {"ready": True}).status_code == 200

    def start(self):
        r = self.post(self.host, "start")
        assert r.status_code == 200, r.text
        return r


def create_room(client: TestClient, size: int = 5, nick: str = "방장", scenario: str = "ep00-lost-trophy") -> Room:
    r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": scenario, "players": size, "nickname": nick})
    assert r.status_code == 201, r.text
    j = r.json()
    return Room(client, j["roomCode"], [P(j["playerId"], j["token"], j["seatNo"], nick)], size)


def full_room(client: TestClient, size: int = 5) -> Room:
    room = create_room(client, size)
    for i in range(1, size):
        room.join(f"참가자{i}")
    return room


@pytest.fixture
def mk(client):
    class M:
        create = staticmethod(lambda size=5, nick="방장": create_room(client, size, nick))
        full = staticmethod(lambda size=5: full_room(client, size))
    return M
