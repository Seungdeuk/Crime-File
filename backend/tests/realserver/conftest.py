"""실서버 E2E 지원: 서브프로세스 uvicorn + httpx + 실제 WebSocket(websockets 라이브러리, uvicorn[standard] 가 이미 설치).

- 합성 시나리오(syn-location)의 짧은 타이머 변형을 tmp 에 만들어 SCENARIO_DIR 로 지정한다 (본편·실제 시나리오 사용 안 함).
  `syn-location`(모든 라운드 5초, 결과 단계 1초) 과 `syn-slow`(r-brief 5초, 나머지 600초: 조작 중 타이머가 끼어들지 않는다).
- 포트는 빈 포트를 OS 에서 받는다 (8000/5173 은 다른 작업이 쓴다). 서버 로그와 DB 는 tmp 에 두고 끝나면 프로세스를 정리한다.
- 대기는 조건 폴링 + 상한 타임아웃 (고정 sleep 으로 맞추지 않는다).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

import httpx
import pytest
from websockets.sync.client import connect as ws_connect

BACKEND = Path(__file__).resolve().parents[2]
SYN = BACKEND / "tests" / "fixtures" / "scenarios" / "syn-location"
SECRET = "realserver-test-secret-0123456789abcdef-xyz"
CULPRITS = {4: "charlie", 5: "echo", 6: "foxtrot"}
CHARS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_until(fn, timeout: float = 15.0, interval: float = 0.05, msg: str = "condition"):
    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        try:
            last = fn()
        except Exception as e:  # noqa: BLE001 - 조건 함수는 아직 준비 안 된 상태에서 실패할 수 있다
            last = e
        else:
            if last:
                return last
        time.sleep(interval)
    raise AssertionError(f"timeout waiting for {msg} (last={last!r})")


def _retime(node, seconds: int, slow: dict | None = None, parent_key=None):
    if isinstance(node, dict):
        for k, v in list(node.items()):
            if k == "durationSec":
                node[k] = seconds
            elif k == "revealStepSec":
                node[k] = 1
            else:
                _retime(v, seconds, slow, k)
    elif isinstance(node, list):
        for v in node:
            _retime(v, seconds, slow, parent_key)


def build_scenarios(root: Path) -> Path:
    """tmp/scenarios/{syn-location(짧음), syn-slow(김)} 를 만든다."""
    for name, secs in (("syn-location", 5), ("syn-slow", 600)):
        dst = root / name
        shutil.copytree(SYN, dst)
        for f in [dst / "scenario.json", *(dst / "variants").glob("*.json")]:
            d = json.loads(f.read_text(encoding="utf-8"))
            if name == "syn-slow" and f.name == "scenario.json":
                d["id"], d["title"], d["episode"] = name, "[SYNTHETIC SLOW]", 901
            _retime(d, secs)
            if name == "syn-slow" and f.name == "scenario.json":
                for r in d["rounds"]:
                    if r["id"] == "r-brief":
                        r["durationSec"] = 5
            f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return root


class Server:
    def __init__(self, tmp: Path, scen_root: Path, db: Path | None = None, **env_extra) -> None:
        self.tmp = tmp
        self.scen_root = scen_root
        self.db = db or (tmp / f"rs-{uuid.uuid4().hex[:6]}.db")
        self.env_extra = env_extra
        self.proc: subprocess.Popen | None = None
        self.port = 0
        self.log_path = tmp / f"server-{uuid.uuid4().hex[:6]}.log"

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> "Server":
        self.port = free_port()
        # 모듈 범위 서버는 함수별 환경 격리보다 먼저 실행될 수 있다.
        local = {k: v for k, v in os.environ.items()
                 if not k.upper().startswith("PG") and k.upper() not in {"DATABASE_URL", "DIRECT_DATABASE_URL"}}
        env = {**local, "CRIMEFILE_DEV": "1", "SERVER_SECRET": SECRET, "DB_PATH": str(self.db),
               "SCENARIO_DIR": str(self.scen_root), "PUBLIC_BASE_URL": f"http://127.0.0.1:{self.port}",
               "TICKER_INTERVAL_MS": "200", "RESTART_GRACE_SEC": "2", "PYTHONUNBUFFERED": "1", **self.env_extra}
        cmd = [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port",
               str(self.port), "--ws-max-size", "4096", "--no-proxy-headers", "--log-level", "warning"]
        self._log = open(self.log_path, "ab")
        self.proc = subprocess.Popen(cmd, cwd=str(BACKEND), env=env, stdout=self._log, stderr=subprocess.STDOUT)

        def up():
            assert self.proc.poll() is None, f"server exited: {self.log_path.read_text(errors='replace')[-800:]}"
            return httpx.get(self.base + "/api/health", timeout=1).status_code == 200
        try:
            wait_until(up, timeout=30, interval=0.1, msg="server start")
        except BaseException:
            self.stop()
            raise
        return self

    def kill(self) -> None:
        """강제 종료 (SIGKILL 에 해당): 정리 코드를 실행할 기회를 주지 않는다."""
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)
        if getattr(self, "_log", None):
            self._log.close()

    def stop(self) -> None:
        self.kill()

    def log_text(self) -> str:
        return self.log_path.read_text(errors="replace") if self.log_path.exists() else ""


class Recorder:
    """모든 응답/푸시 본문을 (플레이어 캐릭터, 텍스트) 로 모아 누출을 검사한다."""

    def __init__(self) -> None:
        self.items: list[tuple[str | None, str, str]] = []
        self._lock = threading.Lock()

    def add(self, cid: str | None, where: str, text: str) -> None:
        with self._lock:
            self.items.append((cid, where, text))


SOL_TOKENS = ("SENTINEL_MOTIVE", "SENTINEL_TRUTH", "SENTINEL_TIMELINE", "SENTINEL_KEYEXPL", "SENTINEL_ENDING")
RAW_FRAGMENTS = ("ev-smoking-gun", "ev-culprit-hint", "ev-atrium", "ev-vault", "pu-hidden-twist", "pu-final-push", "pu-bravo-extra",
                 "decisive-photo", "plain-photo", "private/", "pointsTo", "mandatoryRevealBy", "availableRounds", "_detail.png")
_OWN = re.compile(r"^SENTINEL_(ROLE|SECRET|PU|REL)_V\d_([A-Z]+)")


def leaks(rec: Recorder, culprit: str, finished_ok: bool = False) -> list[str]:
    """누출 목록. finished_ok=True 면 진상 센티널은 허용(게임 종료 후 수집분)."""
    out = []
    for cid, where, text in rec.items:
        for frag in RAW_FRAGMENTS:
            if frag in text:
                out.append(f"{where}: raw fragment {frag}")
        for tok in set(re.findall(r"SENTINEL_[A-Z0-9_]+", text)):
            if tok.startswith("SENTINEL_CULPRITBRIEF") and cid != culprit:
                out.append(f"{where}: culprit brief to {cid}")
            m = _OWN.match(tok)
            if m and cid is not None and not tok.endswith("_PUBLIC") and m.group(2).lower() != cid:
                out.append(f"{where}: {tok} shown to {cid}")
            if not finished_ok and tok.startswith(SOL_TOKENS):
                out.append(f"{where}: solution token {tok} before finish")
    return out


class WsClient:
    """실제 WebSocket 연결. 백그라운드 스레드가 프레임을 받아 최신 state 를 보관한다."""

    def __init__(self, server: Server, code: str, token: str, rec: Recorder | None = None, cid_ref=lambda: None) -> None:
        self.state: dict | None = None
        self.frames = 0
        self.closed: int | None = None
        self.pings = 0
        self._rec, self._cid = rec, cid_ref
        with ExitStack() as stack:
            self.ws = stack.enter_context(ws_connect(
                f"ws://127.0.0.1:{server.port}/api/rooms/{code}/ws", open_timeout=10, max_size=2 ** 20))
            self.ws.send(json.dumps({"type": "auth", "token": token}))
            self._connection = stack.pop_all()  # 수신 루프가 끝나면 서버가 먼저 닫은 소켓도 정리한다.
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self) -> None:
        try:
            for msg in self.ws:
                if self._rec is not None:
                    self._rec.add(self._cid(), "ws", msg if isinstance(msg, str) else msg.decode("utf-8", "replace"))
                d = json.loads(msg)
                if d.get("type") == "state":
                    self.state = d["payload"]
                    self.frames += 1
                elif d.get("type") == "ping":
                    self.pings += 1
                    self.ws.send('{"type":"pong"}')
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._connection.close()
            try:
                r = self.ws.close_code
                self.closed = r if r is not None else -1
            except Exception:  # noqa: BLE001
                self.closed = -1

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        self.thread.join(5)


class Player:
    def __init__(self, server: Server, rec: Recorder, nick: str) -> None:
        self.server, self.rec, self.nick = server, rec, nick
        # 5초 타이머 경계에서 서버가 닫는 유휴 소켓을 재사용하지 않는다. 요청 제한과 재시도는 그대로 둔다.
        self.http = httpx.Client(base_url=server.base, timeout=15, trust_env=False,
                                 limits=httpx.Limits(keepalive_expiry=2.0))
        self.token = self.pid = self.code = ""
        self.seat = 0
        self.cid: str | None = None
        self.ws: WsClient | None = None

    # ── HTTP ──
    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _rec(self, where: str, r: httpx.Response) -> httpx.Response:
        ctype = r.headers.get("content-type", "")
        if "json" in ctype or "text" in ctype:
            self.rec.add(self.cid, where, r.text)
        return r

    def post(self, tail: str, body: dict | None = None, request_id: str | None = None, **kw) -> httpx.Response:
        b = dict(body or {})
        b.setdefault("requestId", request_id or str(uuid.uuid4()))
        if tail == "investigate" and "roundIndex" not in b:  # 필수: 실제 클라이언트처럼 지금 보이는 라운드를 보낸다
            b["roundIndex"] = (self.state().get("phase") or {}).get("roundIndex", 0)
        return self._rec(f"POST {tail}", self.http.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=self.h, **kw))

    def get(self, tail: str, **kw) -> httpx.Response:
        return self._rec(f"GET {tail}", self.http.get(f"/api/rooms/{self.code}/{tail}", headers=self.h, **kw))

    def state(self) -> dict:
        r = self.get("state")
        assert r.status_code == 200, r.text
        return r.json()

    def ready_round(self, agree: bool = True):
        idx = self.state()["phase"]["roundIndex"]
        return self.post("round/ready" if agree else "round/unready", {"roundIndex": idx})

    # ── WS ──
    def open_ws(self) -> WsClient:
        self.ws = WsClient(self.server, self.code, self.token, self.rec, lambda: self.cid)
        return self.ws

    def view(self) -> dict | None:
        """가장 최신 state (WS 가 있으면 푸시, 없으면 None)."""
        return self.ws.state if self.ws else None

    def close(self) -> None:
        if self.ws:
            self.ws.close()
        self.http.close()


class Room:
    """한 방의 플레이어들. players[0] 이 방장."""

    def __init__(self, server: Server, rec: Recorder, size: int, scenario: str, ws: bool = True) -> None:
        self.server, self.rec, self.size, self.scenario = server, rec, size, scenario
        self.players = [Player(server, rec, "방장")]
        h = self.players[0]
        r = h.http.post("/api/rooms", json={"requestId": str(uuid.uuid4()), "scenarioId": scenario, "players": size,
                                            "nickname": "방장"})
        assert r.status_code == 201, r.text
        j = r.json()
        h.code, h.token, h.pid, h.seat = j["roomCode"], j["token"], j["playerId"], j["seatNo"]
        for i in range(1, size):
            p = Player(server, rec, f"참가자{i}")
            r = p.http.post(f"/api/rooms/{h.code}/join", json={"requestId": str(uuid.uuid4()), "nickname": p.nick})
            assert r.status_code == 201, r.text
            j = r.json()
            p.code, p.token, p.pid, p.seat = h.code, j["token"], j["playerId"], j["seatNo"]
            self.players.append(p)
        self.code = h.code
        if ws:
            for p in self.players:
                p.open_ws()

    @property
    def host(self) -> Player:
        return self.players[0]

    def start(self) -> None:
        for p in self.players:
            assert p.post("ready", {"ready": True}).status_code == 200
        r = self.host.post("start")
        assert r.status_code == 200, r.text
        for p in self.players:
            p.cid = p.state()["you"]["characterId"]

    def phase(self, p: Player | None = None) -> str | None:
        s = (p or self.host).view() or (p or self.host).state()
        return s["phase"]["roundId"] if s.get("phase") else s["room"]["status"]

    def wait_round(self, round_id: str, timeout: float = 20.0) -> None:
        h = self.host
        wait_until(lambda: (h.view() or h.state()).get("phase", {}) and (h.view() or h.state())["phase"]["roundId"] == round_id,
                   timeout=timeout, msg=f"round {round_id}")

    def consent_all(self) -> None:
        for p in self.players:
            r = p.ready_round()
            assert r.status_code == 200, r.text

    def close(self) -> None:
        for p in self.players:
            p.close()


@pytest.fixture(scope="session")
def scen_root(tmp_path_factory):
    return build_scenarios(tmp_path_factory.mktemp("rs-scen"))


@pytest.fixture(scope="module")
def server(tmp_path_factory, scen_root):
    s = Server(tmp_path_factory.mktemp("rs-srv"), scen_root).start()
    yield s
    s.stop()
    for suffix in ("", "-wal", "-shm"):  # 임시 DB 정리 (Windows 는 프로세스 종료 직후 잠시 잠겨 있을 수 있다)
        for _ in range(20):
            try:
                Path(str(s.db) + suffix).unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.2)


@pytest.fixture
def rec():
    return Recorder()
