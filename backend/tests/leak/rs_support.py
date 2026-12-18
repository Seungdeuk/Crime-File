"""Phase 4 Security: 실제 uvicorn(서브프로세스, 빈 포트, 임시 DB) 탐침 지원. 합성 시나리오(syn-location)만 쓴다.

구현자의 realserver 테스트를 재사용하지 않고 독립적으로 만든 최소 클라이언트다. 8000/5173 은 쓰지 않는다.
시나리오 변형 `syn-sec`: 모든 라운드 duration 600초 + 투표 외 전부 all_ready(전원 동의로만 진행), revealStepSec 는 인자.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[2]
SYN = BACKEND / "tests" / "fixtures" / "scenarios" / "syn-location"
SECRET = "sec-agent-test-secret-0123456789abcdef-xyz-pq"
CULPRITS = {4: "charlie", 5: "echo", 6: "foxtrot"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_until(fn, timeout=20.0, interval=0.05, msg="condition"):
    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        try:
            last = fn()
        except Exception as e:  # noqa: BLE001
            last = e
        else:
            if last:
                return last
        time.sleep(interval)
    raise AssertionError(f"timeout: {msg} (last={last!r})")


def build_scenarios(root: Path, reveal_step_sec: int = 8, synopsis_tag: str = "") -> Path:
    dst = root / "syn-sec"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(SYN, dst)
    for f in [dst / "scenario.json", *(dst / "variants").glob("*.json")]:
        d = json.loads(f.read_text(encoding="utf-8"))
        if f.name == "scenario.json":
            d["id"], d["title"], d["episode"] = "syn-sec", "[SYNTHETIC SEC]", 902
            d["publicSynopsis"] += synopsis_tag
            d["rounds"][0]["mcText"] += synopsis_tag  # 해시는 진행 내용에 의존: 태그가 있으면 시나리오가 '바뀐' 것
            for r in d["rounds"]:
                r["durationSec"] = 600
                if r["type"] != "vote":
                    r["advance"] = {"mode": "all_ready"}
            d["options"]["revealStepSec"] = reveal_step_sec
        else:
            _fix_variant(d)
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return root


def _fix_variant(d: dict) -> None:
    def walk(n):
        if isinstance(n, dict):
            for k, v in list(n.items()):
                if k == "durationSec":
                    n[k] = 600
                elif k == "advance" and isinstance(v, dict):
                    pass
                else:
                    walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(d)


class Server:
    def __init__(self, tmp: Path, scen_root: Path, db: Path | None = None, **env_extra) -> None:
        self.tmp, self.scen_root = tmp, scen_root
        self.db = db or (tmp / f"sec-{uuid.uuid4().hex[:6]}.db")
        self.env_extra = env_extra
        self.proc: subprocess.Popen | None = None
        self.port = 0
        self.log_path = tmp / f"sec-server-{uuid.uuid4().hex[:6]}.log"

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
               str(self.port), "--ws-max-size", "4096", "--no-proxy-headers", "--log-level", "info"]
        self._log = open(self.log_path, "ab")
        self.proc = subprocess.Popen(cmd, cwd=str(BACKEND), env=env, stdout=self._log, stderr=subprocess.STDOUT)

        def up():
            assert self.proc.poll() is None, f"server exited: {self.log_text()[-800:]}"
            return httpx.get(self.base + "/api/health", timeout=1).status_code == 200
        wait_until(up, timeout=30, interval=0.1, msg="server start")
        return self

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)
        if getattr(self, "_log", None):
            self._log.close()

    def cleanup(self) -> None:
        self.stop()
        for suffix in ("", "-wal", "-shm"):
            for _ in range(20):
                try:
                    Path(str(self.db) + suffix).unlink(missing_ok=True)
                    break
                except PermissionError:
                    time.sleep(0.2)

    def log_text(self) -> str:
        return self.log_path.read_text(errors="replace") if self.log_path.exists() else ""


class P:
    """플레이어 (httpx). 모든 응답 본문을 log 리스트에 기록한다."""

    def __init__(self, server: Server, nick: str, log: list | None = None) -> None:
        self.server, self.nick = server, nick
        self.http = httpx.Client(base_url=server.base, timeout=15)
        self.token = self.pid = self.code = ""
        self.cid: str | None = None
        self.log = log if log is not None else []

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _rec(self, where: str, r: httpx.Response) -> httpx.Response:
        ct = r.headers.get("content-type", "")
        if "json" in ct or "text" in ct:
            self.log.append((self.cid, where, r.text))
        self.log.append((self.cid, where + " [headers]", json.dumps(dict(r.headers))))
        return r

    def post(self, tail: str, body: dict | None = None, rid: str | None = None, **kw) -> httpx.Response:
        b = dict(body or {})
        b.setdefault("requestId", rid or str(uuid.uuid4()))
        if tail == "investigate" and "roundIndex" not in b:  # 필수: 실제 클라이언트처럼 지금 보이는 라운드를 보낸다
            b["roundIndex"] = (self.state().get("phase") or {}).get("roundIndex", 0)
        return self._rec(f"POST {tail}", self.http.post(f"/api/rooms/{self.code}/{tail}", json=b, headers=self.h, **kw))

    def get(self, tail: str, **kw) -> httpx.Response:
        kw.setdefault("headers", self.h)
        return self._rec(f"GET {tail}", self.http.get(f"/api/rooms/{self.code}/{tail}", **kw))

    def state(self) -> dict:
        r = self.get("state")
        assert r.status_code == 200, r.text
        return r.json()

    def ready(self, agree=True):
        idx = self.state()["phase"]["roundIndex"]
        return self.post("round/ready" if agree else "round/unready", {"roundIndex": idx})

    def close(self) -> None:
        self.http.close()


class R:
    """한 방 (players[0] = 방장)."""

    def __init__(self, server: Server, size: int, scenario: str = "syn-sec", log: list | None = None, tag: str = "") -> None:
        self.server, self.size = server, size
        self.log = log if log is not None else []
        host = P(server, "방장" + tag, self.log)
        r = host.http.post("/api/rooms", json={"requestId": str(uuid.uuid4()), "scenarioId": scenario, "players": size,
                                                "nickname": host.nick})
        assert r.status_code == 201, r.text
        j = r.json()
        host.code, host.token, host.pid = j["roomCode"], j["token"], j["playerId"]
        self.players = [host]
        for i in range(1, size):
            p = P(server, f"참가자{i}{tag}", self.log)
            r = p.http.post(f"/api/rooms/{host.code}/join", json={"requestId": str(uuid.uuid4()), "nickname": p.nick})
            assert r.status_code == 201, r.text
            j = r.json()
            p.code, p.token, p.pid = host.code, j["token"], j["playerId"]
            self.players.append(p)
        self.code = host.code

    @property
    def host(self) -> P:
        return self.players[0]

    def start(self) -> None:
        for p in self.players:
            assert p.post("ready", {"ready": True}).status_code == 200
        r = self.host.post("start")
        assert r.status_code == 200, r.text
        for p in self.players:
            p.cid = p.state()["you"]["characterId"]

    def round_id(self) -> str | None:
        s = self.host.state()
        return s["phase"]["roundId"] if s.get("phase") else None

    def consent_all(self) -> None:
        for p in self.players:
            r = p.ready()
            assert r.status_code == 200, r.text

    def advance(self) -> None:
        """현재 라운드를 전원 동의로 넘긴다 (다음 라운드 도달까지 기다림)."""
        cur = self.host.state()["phase"]["roundIndex"]
        self.consent_all()
        wait_until(lambda: (self.host.state().get("phase") or {}).get("roundIndex", -1) != cur or
                   self.host.state()["room"]["status"] != "RUNNING", msg="advance")

    def goto(self, round_id: str) -> None:
        for _ in range(12):
            if self.round_id() == round_id:
                return
            self.advance()
        raise AssertionError(f"cannot reach {round_id}")

    def close(self) -> None:
        for p in self.players:
            p.close()
