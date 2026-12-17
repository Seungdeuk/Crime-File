"""조사 테스트 공통 도구: 합성 location 시나리오(syn-location)와 EP.00(evidence 모드)로 방을 만들고, 라운드를 직접 이동시킨다.

센티널·합성 문자열만 쓰며 실제 본편은 쓰지 않는다. 라운드 이동은 DB 를 직접 고쳐 결정적으로 한다
(시간 기반 전이 자체는 test_race.py 가 실제 `services.game.ensure_current` 로 검사한다).
"""
import json
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.services import game as game_svc
from app.services.refs import evidence_ref
from app.settings import ManualClock, Settings

REPO = Path(__file__).resolve().parents[3]
EP00_ROOT = REPO / "backend" / "scenarios"
SYN_ROOT = REPO / "backend" / "tests" / "fixtures" / "scenarios"
SYN = SYN_ROOT / "syn-location"
EP00 = EP00_ROOT / "ep00-lost-trophy"
SECRET = b"investigation-secret-0123456789abcdef"
PNG = b"\x89PNG\r\n\x1a\n"


def rid() -> str:
    return str(uuid.uuid4())


def variant_json(root: Path, n: int) -> dict:
    return json.loads((root / "variants" / f"{n}.json").read_text(encoding="utf-8"))


def scenario_json(root: Path) -> dict:
    return json.loads((root / "scenario.json").read_text(encoding="utf-8"))


@dataclass
class P:
    id: str
    token: str
    seat: int
    nick: str

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}


class Game:
    def __init__(self, client: TestClient, app, clock, code: str, players: list[P], size: int, scenario_dir: Path):
        self.client, self.app, self.clock = client, app, clock
        self.code, self.players, self.size = code, players, size
        self.dir = scenario_dir
        self.ctx = app.state.ctx
        self.variant = variant_json(scenario_dir, size)
        self.scen = scenario_json(scenario_dir)
        with closing(self.ctx.connect()) as c:
            self.room_id = c.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()["id"]

    # --- HTTP ---
    def post(self, p: P, tail: str, body: dict | None = None, request_id: str | None = None):
        b = dict(body or {})
        b["requestId"] = request_id or rid()
        if tail == "investigate" and "roundIndex" not in b:  # 필수. 누락·지연은 tests/reveal 에서 따로 검사
            b["roundIndex"] = self.current_round()
        return self.client.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=p.h if p else {})

    def current_round(self) -> int:
        return max(self.q("SELECT round_index FROM rooms WHERE id = ?", self.room_id)[0]["round_index"], 0)

    def get(self, p: P | None, tail: str):
        return self.client.get(f"/api/rooms/{self.code}/{tail}", headers=p.h if p else {})

    def state(self, p: P) -> dict:
        r = self.get(p, "state")
        assert r.status_code == 200, r.text
        return r.json()

    def inv(self, p: P, location: str | None = None, ref: str | None = None, request_id: str | None = None):
        body = {}
        if location is not None:
            body["locationId"] = location
        if ref is not None:
            body["evidenceRef"] = ref
        return self.post(p, "investigate", body, request_id)

    def share(self, p: P, ref: str, request_id: str | None = None):
        return self.post(p, "evidence/share", {"evidenceRef": ref}, request_id)

    # --- 시나리오 조회 ---
    def ref(self, evidence_id: str) -> str:
        return evidence_ref(self.ctx, self.room_id, evidence_id)

    def ev(self, evidence_id: str) -> dict:
        return next(e for e in self.variant["evidence"] if e["id"] == evidence_id)

    def round_index(self, round_id: str) -> int:
        return next(i for i, r in enumerate(self.scen["rounds"]) if r["id"] == round_id)

    def evidence_in(self, location: str, round_id: str) -> list[dict]:
        return [e for e in self.variant["evidence"] if e["locationId"] == location and round_id in e["availableRounds"]]

    # --- 진행 (DB 직접) ---
    def goto(self, round_id: str, sub: str = "main", status: str = "RUNNING") -> None:
        is_vote = next(r for r in self.scen["rounds"] if r["id"] == round_id)["type"] == "vote"
        vote_round = (2 if sub == "revote" else 1) if is_vote else 0
        with closing(self.ctx.connect()) as c:
            c.execute("UPDATE rooms SET status = ?, round_index = ?, sub = ?, ends_at = ?, paused_remaining_ms = NULL, "
                      "vote_round = ?, phase_seq = phase_seq + 1, version = version + 1 WHERE id = ?",
                      (status, self.round_index(round_id), sub, self.clock.now_ms() + 3_600_000, vote_round, self.room_id))

    def pause(self) -> None:
        with closing(self.ctx.connect()) as c:
            c.execute("UPDATE rooms SET paused_remaining_ms = 5000, ends_at = NULL, paused_at = ? WHERE id = ?",
                      (self.clock.now_ms(), self.room_id))

    def unpause(self) -> None:
        with closing(self.ctx.connect()) as c:
            c.execute("UPDATE rooms SET paused_remaining_ms = NULL, ends_at = ? WHERE id = ?",
                      (self.clock.now_ms() + 3_600_000, self.room_id))

    def q(self, sql: str, *args):
        with closing(self.ctx.connect()) as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    def my_rows(self, p: P) -> list[str]:
        return [r["evidence_id"] for r in self.q("SELECT evidence_id FROM investigations WHERE player_id = ? ORDER BY id", p.id)]


def make_env(tmp_path, root: Path, name: str = "t", **kw):
    clock = ManualClock()
    s = Settings(server_secret=SECRET, db_path=str(tmp_path / f"{name}.db"), scenario_roots=[root], clock=clock,
                 public_base_url="http://test.local", **kw)
    app = create_app(s)
    ctx = app.state.ctx
    ctx.ensure_current = lambda conn, room_id: game_svc.ensure_current(conn, ctx, room_id)
    return app, clock


def new_game(client: TestClient, app, clock, scenario: str, scenario_dir: Path, size: int = 5, start: bool = True) -> Game:
    r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": scenario, "players": size, "nickname": "방장"})
    assert r.status_code == 201, r.text
    j = r.json()
    players = [P(j["playerId"], j["token"], j["seatNo"], "방장")]
    code = j["roomCode"]
    for i in range(1, size):
        r = client.post(f"/api/rooms/{code}/join", json={"requestId": rid(), "nickname": f"참가자{i}"})
        assert r.status_code == 201, r.text
        jj = r.json()
        players.append(P(jj["playerId"], jj["token"], jj["seatNo"], f"참가자{i}"))
    g = Game(client, app, clock, code, players, size, scenario_dir)
    if start:
        for p in players:
            assert g.post(p, "ready", {"ready": True}).status_code == 200
        r = g.post(players[0], "start")
        assert r.status_code == 200, r.text
    return g
