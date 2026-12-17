"""QA(e2e) 공통 도구. 공개 HTTP/WS API 와 DB 읽기(검증용)만 쓴다. 구현 코드·구현자의 테스트 헬퍼는 쓰지 않는다.

- 시계는 ManualClock, 진행은 `G.step()` (시계를 현재 단계의 종료 시각으로 보내고 GET /state 로 전이 1단계를 유발).
- 접속 상태(presence)는 실제 Hub 위에 '강제 접속' 집합을 얹은 알림기로 제어한다 (all_ready 조기 진행 시험용).
- 모든 응답은 누출 검사기(`Leaks`)를 통과해야 한다 (센티널·내부 ID·내부 키).
"""
import dataclasses
import json
import re
import shutil
import threading
import uuid
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import ManualClock, Settings
from tests.fixtures import syn as synmod

REPO = Path(__file__).resolve().parents[3]
EP_ROOT = REPO / "backend" / "scenarios"
SYN_ROOT = REPO / "backend" / "tests" / "fixtures" / "scenarios"
SECRET = b"e2e-qa-secret-0123456789abcdef0123456789"
BASE_MS = 1_700_000_000_000

FORBIDDEN_KEYS = {"kind", "pointsTo", "mandatory", "mandatoryRevealBy", "availableRounds", "importance", "isCulprit",
                  "tags", "evidenceId", "decisive", "sharedBy", "sharedByPlayerId", "solution"}


def rid() -> str:
    return str(uuid.uuid4())


def walk_keys(o, out=None):
    out = set() if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            out.add(k)
            walk_keys(v, out)
    elif isinstance(o, list):
        for v in o:
            walk_keys(v, out)
    return out


def norm(state: dict) -> str:
    s = dict(state)
    s.pop("serverTime", None)
    return json.dumps(s, sort_keys=True, ensure_ascii=False)


# ───────────────────────── 환경 ─────────────────────────


class PresenceNotifier:
    """실제 Hub 에 위임하되, 테스트가 '접속 중'으로 강제한 플레이어를 더한다."""

    def __init__(self, inner):
        self.inner = inner
        self.forced: dict[str, set[str]] = {}
        self.notified: list[str] = []

    def presence(self, room_id):
        return set(self.inner.presence(room_id)) | set(self.forced.get(room_id, ()))

    def notify(self, room_id):
        self.notified.append(room_id)
        self.inner.notify(room_id)

    def __getattr__(self, name):
        return getattr(self.inner, name)


class Env:
    def __init__(self, tmp_path: Path, root: Path, *, db: str = "e2e.db", clock: ManualClock | None = None,
                 settings: Settings | None = None, registry: list | None = None, **kw):
        self._open = False
        self.tmp_path, self.root = tmp_path, root
        self.registry = registry
        if registry is not None:
            registry.append(self)
        self.clock = clock or ManualClock(BASE_MS)
        if settings is None:
            kw.setdefault("create_limit", 10_000)
            kw.setdefault("max_lobbies_per_ip", 1000)
            kw.setdefault("max_lobby_rooms", 5000)
            base = dict(server_secret=SECRET, db_path=str(tmp_path / db), scenario_roots=[root], clock=self.clock,
                        public_base_url="http://test.local", ticker_enabled=False, trusted_proxy=False)
            base.update(kw)
            settings = Settings(**base)
        self.settings = settings
        self.app = create_app(settings)
        self.ctx = self.app.state.ctx
        self.hub = self.app.state.hub
        self.notifier = PresenceNotifier(self.hub)
        self.ctx.notifier = self.notifier
        self.client = TestClient(self.app)
        self.client.__enter__()
        self._open = True

    def close(self):
        if self._open:
            self._open = False
            self.client.__exit__(None, None, None)

    def restart(self, **overrides) -> "Env":
        """같은 DB 파일·같은 SERVER_SECRET·같은 시계로 새 앱을 만든다 (이전 앱 객체는 버린다)."""
        self.close()
        s = dataclasses.replace(self.settings, **overrides) if overrides else dataclasses.replace(self.settings)
        return Env(self.tmp_path, s.scenario_roots[0], clock=self.clock, settings=s, registry=self.registry)

    def connect(self):
        return self.ctx.connect()

    def integrity(self):
        with closing(self.ctx.connect()) as c:
            if self.settings.database_url is not None:
                assert c.execute("SELECT current_database()").fetchone()[0].startswith("cf_test_")
                assert c.execute("SELECT count(*) FROM pg_constraint WHERE connamespace = 'public'::regnamespace "
                                 "AND contype = 'f' AND convalidated").fetchone()[0] >= 12
                assert c.execute("SELECT count(*) FROM pg_index WHERE NOT indisvalid").fetchone()[0] == 0
                return
            assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert c.execute("PRAGMA foreign_key_check").fetchall() == []


# ───────────────────────── 누출 검사 ─────────────────────────

_SENT = re.compile(r"SENTINEL_[A-Z0-9_]+")
_OWNED = re.compile(r"^SENTINEL_(ROLE|SECRET|REL|PU)_V\d_([A-Z]+)(?:_([A-Z]+))?$")
_TRUTH = re.compile(r"SENTINEL_(MOTIVE|TRUTH|TIMELINE|KEYEXPL|ENDING)_")
_PATH = re.compile(r"(?:private|public)/[\w\-./]+\.png")


class Leaks:
    """합성 시나리오(syn-location) 전용 센티널 검사. G 가 모든 응답에 적용한다."""

    def __init__(self, g: "G"):
        self.g = g
        self.ev_sent: dict[str, set[str]] = {}
        for e in g.variant["evidence"]:
            self.ev_sent[e["id"]] = set(_SENT.findall(json.dumps(e["content"], ensure_ascii=False)))

    def check(self, p, path: str, text: str, ctype: str):
        if "json" not in ctype:
            return
        g = self.g
        mine_pu = {u["id"] for u in g.variant["roles"].get(g.char_of.get(p.id if p else ""), {}).get("privateUpdates", [])}
        for frag in synmod.HIDDEN_ID_FRAGMENTS + synmod.EVIDENCE_IDS:
            if frag in mine_pu and path.endswith("me/role"):
                continue  # 개인 정보 ID 는 본인 역할 카드(이미지 URL 키)에만 나간다 — 계약 §3.5 의 pu 키
            assert frag not in text, f"leak: {frag} in {path}"
        assert not _PATH.search(text), f"leak: file path in {path}"
        obj = json.loads(text)
        bad = walk_keys(obj) & FORBIDDEN_KEYS
        assert not bad, f"leak: internal keys {bad} in {path}"
        found = set(_SENT.findall(text))
        if not found:
            return
        status = g.row()["status"]
        me_char = g.char_of.get(p.id) if p else None
        viewable = self.viewable(p) if p else set()
        for s in sorted(found):
            if _TRUTH.search(s):
                assert status == "FINISHED", f"leak: {s} before FINISHED in {path}"
                continue
            m = _OWNED.match(s)
            if m:
                kind, who = m.group(1), m.group(2).lower()
                if kind == "REL" and m.group(3) == "PUBLIC":
                    continue
                assert p is not None and who == me_char and path.endswith("me/role"), f"leak: {s} in {path} for {me_char}"
                continue
            if s.startswith("SENTINEL_CULPRITBRIEF"):
                assert p is not None and me_char == g.culprit_id and path.endswith("me/role"), f"leak: {s} in {path}"
                continue
            if s.startswith("SENTINEL_NOTE"):
                continue  # 테스트가 심은 메모 문자열 (별도 검사)
            owner_evs = {eid for eid, ss in self.ev_sent.items() if s in ss}
            assert owner_evs, f"leak: unknown sentinel {s} in {path}"
            assert owner_evs & viewable, f"leak: evidence sentinel {s} not viewable by {me_char} in {path}"

    def viewable(self, p) -> set[str]:
        g = self.g
        mine = {r["evidence_id"] for r in g.q("SELECT evidence_id FROM investigations WHERE player_id = ?", p.id)}
        shared = {r["evidence_id"] for r in g.q("SELECT evidence_id FROM shared_evidence WHERE room_id = ?", g.room_id)}
        return mine | shared


# ───────────────────────── 게임 ─────────────────────────


@dataclasses.dataclass
class P:
    id: str
    token: str
    seat: int
    nick: str

    @property
    def h(self):
        return {"Authorization": f"Bearer {self.token}"}


class G:
    def __init__(self, env: Env, scenario_id: str, size: int, scenario_dir: Path, code: str, players: list[P], leaks=True):
        self.env, self.client, self.ctx, self.clock = env, env.client, env.ctx, env.clock
        self.scenario_id, self.size, self.dir, self.code, self.players = scenario_id, size, scenario_dir, code, players
        self.scen = json.loads((scenario_dir / "scenario.json").read_text(encoding="utf-8"))
        self.variant = json.loads((scenario_dir / "variants" / f"{size}.json").read_text(encoding="utf-8"))
        self.char_of: dict[str, str] = {}
        with closing(self.ctx.connect()) as c:
            self.room_id = c.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()["id"]
        self.leaks = Leaks(self) if (leaks and scenario_id == "syn-location") else None
        self.responses: list[tuple[str, str]] = []  # (viewer player id, path, raw text) — 마지막까지 모은 JSON 응답

    # ── 생성 ──
    @classmethod
    def create(cls, env: Env, scenario_id: str, size: int, *, start=True, root: Path | None = None, leaks=True) -> "G":
        c = env.client
        r = c.post("/api/rooms", json={"requestId": rid(), "scenarioId": scenario_id, "players": size, "nickname": "방장"})
        assert r.status_code == 201, r.text
        j = r.json()
        code = j["roomCode"]
        players = [P(j["playerId"], j["token"], j["seatNo"], "방장")]
        for i in range(1, size):
            r = c.post(f"/api/rooms/{code}/join", json={"requestId": rid(), "nickname": f"참가자{i}"})
            assert r.status_code == 201, r.text
            jj = r.json()
            players.append(P(jj["playerId"], jj["token"], jj["seatNo"], f"참가자{i}"))
        d = (root or env.root) / scenario_id
        g = cls(env, scenario_id, size, d, code, players, leaks=leaks)
        if start:
            g.start()
        return g

    def start(self):
        for p in self.players:
            r = self.post(p, "ready", {"ready": True})
            assert r.status_code == 200, r.text
        r = self.post(self.host, "start")
        assert r.status_code == 200, r.text
        for p in self.players:
            self.char_of[p.id] = self.state(p)["you"]["characterId"]
        return self

    def rebind(self, env: Env) -> "G":
        """서버 재시작 뒤 같은 방을 새 앱으로 계속 다룬다."""
        self.env, self.client, self.ctx, self.clock = env, env.client, env.ctx, env.clock
        return self

    def learn_chars(self):
        for p in self.players:
            self.char_of[p.id] = self.state(p)["you"]["characterId"]

    # ── 접근자 ──
    @property
    def host(self) -> P:
        hid = self.row()["host_player_id"]
        return next(p for p in self.players if p.id == hid)

    @property
    def culprit_id(self) -> str:
        return self.variant["solution"]["culpritId"]

    def by_char(self, cid: str) -> P:
        return next(p for p in self.players if self.char_of[p.id] == cid)

    @property
    def culprit(self) -> P:
        return self.by_char(self.culprit_id)

    def non_culprits(self) -> list[P]:
        return [p for p in self.players if self.char_of[p.id] != self.culprit_id]

    # ── HTTP ──
    def _record(self, p, path, r):
        ct = r.headers.get("content-type", "")
        if self.leaks and p is not None and r.status_code != 401:
            self.leaks.check(p, path, r.text, ct)
        elif "json" in ct and r.status_code != 401:
            bad = walk_keys(r.json()) & FORBIDDEN_KEYS
            assert not bad, f"leak: internal keys {bad} in {path}"
        if "json" in ct:
            self.responses.append((p.id if p else "", path, r.text))
        return r

    def _inject_ri(self, tail: str, b: dict) -> dict:
        """round/ready·round/unready·investigate 는 roundIndex 가 필수다 — 안 준 호출에는 지금 방의 라운드 인덱스를 넣는다."""
        if tail in ("round/ready", "round/unready", "investigate") and "roundIndex" not in b:
            b["roundIndex"] = max(0, self.row()["round_index"])
        return b

    def post(self, p: P, tail: str, body: dict | None = None, request_id: str | None = None, token: str | None = None):
        b = self._inject_ri(tail, dict(body or {}))
        b.setdefault("requestId", request_id or rid())
        h = {"Authorization": f"Bearer {token}"} if token else (p.h if p else {})
        r = self.client.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=h)
        return self._record(p, tail, r)

    def rawpost(self, p: P, tail: str, body: dict | None = None, request_id: str | None = None):
        """검사·기록 없이 보내는 POST (스레드 시험용)."""
        b = self._inject_ri(tail, dict(body or {}))
        b["requestId"] = request_id or rid()
        return self.client.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=p.h)

    def rawget(self, p: P, tail: str):
        return self.client.get(f"/api/rooms/{self.code}/{tail}", headers=p.h)

    def get(self, p: P | None, tail: str, token: str | None = None):
        h = {"Authorization": f"Bearer {token}"} if token else (p.h if p else {})
        r = self.client.get(f"/api/rooms/{self.code}/{tail}", headers=h)
        return self._record(p, tail, r)

    def state(self, p: P) -> dict:
        r = self.get(p, "state")
        assert r.status_code == 200, r.text
        return r.json()

    def role(self, p: P) -> dict:
        r = self.get(p, "me/role")
        assert r.status_code == 200, r.text
        return r.json()

    def board(self, p: P) -> dict:
        r = self.get(p, "me/board")
        assert r.status_code == 200, r.text
        return r.json()

    def inv(self, p, location=None, ref=None, request_id=None):
        body = {}
        if location is not None:
            body["locationId"] = location
        if ref is not None:
            body["evidenceRef"] = ref
        return self.post(p, "investigate", body, request_id)

    def share(self, p, ref, request_id=None):
        return self.post(p, "evidence/share", {"evidenceRef": ref}, request_id)

    def vote(self, p, target, request_id=None):
        return self.post(p, "vote", {"target": target}, request_id)

    def ready(self, p, request_id=None):
        return self.post(p, "round/ready", {}, request_id)

    # ── DB (읽기 전용 검증) ──
    def q(self, sql, *args):
        with closing(self.ctx.connect()) as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    def row(self) -> dict:
        return self.q("SELECT * FROM rooms WHERE id = ?", self.room_id)[0]

    def count(self, table, where="", *args):
        return self.q(f"SELECT COUNT(*) AS n FROM {table} WHERE room_id = ? {where}", self.room_id, *args)[0]["n"]

    # ── 접속(presence) ──
    def connect_all(self, players=None):
        self.env.notifier.forced[self.room_id] = {p.id for p in (players or self.players)}

    def disconnect_all(self):
        self.env.notifier.forced[self.room_id] = set()

    # ── 시간·진행 ──
    def phase(self, p=None) -> dict:
        return self.state(p or self.players[0]).get("phase") or {}

    def step(self, n=1) -> dict:
        """현재 단계의 종료 시각까지 시계를 보내고 GET /state 로 전이를 1단계 유발한다. 새 상태를 돌려준다."""
        s = None
        for _ in range(n):
            s0 = self.state(self.players[0])
            ends = (s0.get("phase") or {}).get("endsAt")
            assert ends is not None, f"no deadline in {s0['room']['status']}"
            self.clock._now = max(self.clock.now_ms(), ends)
            s = self.state(self.players[0])
        return s

    def walk_to(self, round_id: str, stage: str = "main") -> dict:
        for _ in range(40):
            s = self.state(self.players[0])
            ph = s.get("phase") or {}
            if s["room"]["status"] == "RUNNING" and ph.get("roundId") == round_id and ph.get("stage") == stage:
                return s
            assert s["room"]["status"] == "RUNNING", s["room"]["status"]
            self.step()
        raise AssertionError(f"could not reach {round_id}")

    def walk_to_finished(self) -> dict:
        for _ in range(40):
            s = self.state(self.players[0])
            if s["room"]["status"] == "FINISHED":
                return s
            self.step()
        raise AssertionError("never finished")

    def ready_all(self, players=None):
        for p in players or self.players:
            r = self.ready(p)
            assert r.status_code == 200, r.text


def run_threads(n, fn, timeout=60):
    barrier = threading.Barrier(n)
    out, errs = [None] * n, []

    def w(i):
        try:
            barrier.wait(timeout=30)
            out[i] = fn(i)
        except BaseException as e:  # noqa: BLE001
            errs.append(repr(e))
            out[i] = e

    ts = [threading.Thread(target=w, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(timeout) for t in ts]
    return out, errs


def copy_scenario(src: Path, tmp_path: Path, sub: str = "root") -> Path:
    """시나리오 폴더를 임시 루트로 복사한다 (해시 변경 시험용). 루트 경로를 돌려준다."""
    root = tmp_path / sub
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, root / src.name)
    return root


# ───────────────────────── WebSocket ─────────────────────────


def ws_url(code: str) -> str:
    return f"/api/rooms/{code}/ws"


def open_ws(env: Env, code: str, token: str, headers: dict | None = None):
    """연결 + 인증 메시지. (컨텍스트매니저, ws)."""
    cm = env.client.websocket_connect(ws_url(code), headers=dict(headers or {}))
    ws = cm.__enter__()
    ws.send_json({"type": "auth", "token": token})
    return cm, ws


def close_ws(cm) -> None:
    try:
        cm.__exit__(None, None, None)
    except Exception:  # noqa: BLE001
        pass


def _recv(ws, pred, limit):
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == "ping":
            continue
        assert msg["type"] == "state", msg
        if pred(msg["payload"]):
            return msg["payload"]
    raise AssertionError("expected state frame never arrived")


def recv_state(ws, pred=lambda s: True, limit: int = 60, timeout: float = 10.0) -> dict:
    """pred 를 만족하는 state 프레임의 payload 를 읽는다 (ping 은 건너뜀). 프레임이 오지 않으면 timeout 초 뒤 실패."""
    box: dict = {}

    def run():
        try:
            box["v"] = _recv(ws, pred, limit)
        except BaseException as e:  # noqa: BLE001
            box["e"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise AssertionError(f"timeout: no matching state frame within {timeout}s")
    if "e" in box:
        raise box["e"]
    return box["v"]


def closed_code(ws, timeout: float = 10.0) -> int:
    from starlette.websockets import WebSocketDisconnect
    box: dict = {}

    def run():
        try:
            for _ in range(60):
                ws.receive_json()
            box["v"] = None
        except WebSocketDisconnect as e:
            box["v"] = e.code
        except BaseException as e:  # noqa: BLE001
            box["e"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise AssertionError("socket did not close")
    if "e" in box:
        raise box["e"]
    assert box["v"] is not None, "socket did not close"
    return box["v"]


def wait_for(cond, timeout: float = 3.0) -> bool:
    import time
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False
