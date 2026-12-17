"""통합 테스트 공통 헬퍼 (공개 EP.00 시나리오, 공개 HTTP API 만 사용)."""
import json
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]
EP00 = REPO / "backend" / "scenarios" / "ep00-lost-trophy"
SCENARIO = "ep00-lost-trophy"
SERVER_SECRET = b"integration-secret-0123456789abcdef"


def variant_json(n: int) -> dict:
    return json.loads((EP00 / "variants" / f"{n}.json").read_text(encoding="utf-8"))


def rid() -> str:
    return str(uuid.uuid4())


@dataclass
class P:
    id: str
    token: str
    seat: int
    nick: str

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}


class Room:
    def __init__(self, client: TestClient, code: str, players: list[P], size: int):
        self.client, self.code, self.players, self.size = client, code, players, size

    @property
    def host(self) -> P:
        return self.players[0]

    def post(self, p: P, tail: str, body: dict | None = None, request_id: str | None = None, headers=None):
        b = dict(body or {})
        b["requestId"] = request_id or rid()
        h = dict(p.h) if p else {}
        h.update(headers or {})
        return self.client.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=h)

    def get(self, p: P, tail: str):
        return self.client.get(f"/api/rooms/{self.code}/{tail}", headers=p.h)

    def state(self, p: P) -> dict:
        r = self.get(p, "state")
        assert r.status_code == 200, r.text
        return r.json()

    def role(self, p: P):
        return self.get(p, "me/role")

    def try_join(self, nick: str, request_id: str | None = None):
        return self.client.post(f"/api/rooms/{self.code}/join",
                                json={"requestId": request_id or rid(), "nickname": nick})

    def join(self, nick: str) -> P:
        r = self.try_join(nick)
        assert r.status_code == 201, r.text
        j = r.json()
        p = P(j["playerId"], j["token"], j["seatNo"], nick)
        self.players.append(p)
        return p

    def ready_all(self):
        for p in self.players:
            r = self.post(p, "ready", {"ready": True})
            assert r.status_code == 200, r.text

    def start(self):
        r = self.post(self.host, "start")
        assert r.status_code == 200, r.text
        return r

    def recovery_code(self, p: P) -> str:
        r = self.post(p, "me/recovery-code")
        assert r.status_code == 200, r.text
        return r.json()["recoveryCode"]

    def recover(self, seat: int, code: str, headers=None):
        return self.client.post(f"/api/rooms/{self.code}/recover",
                                json={"seatNo": seat, "recoveryCode": code}, headers=headers or {})


def create_room(client: TestClient, size: int = 5, nick: str = "방장") -> Room:
    r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": SCENARIO, "players": size, "nickname": nick})
    assert r.status_code == 201, r.text
    j = r.json()
    return Room(client, j["roomCode"], [P(j["playerId"], j["token"], j["seatNo"], nick)], size)


def full_room(client: TestClient, size: int = 5) -> Room:
    room = create_room(client, size)
    for i in range(1, size):
        room.join(f"참가자{i}")
    return room


def started_room(client: TestClient, size: int = 5) -> Room:
    room = full_room(client, size)
    room.ready_all()
    room.start()
    return room
