"""로컬 검증·측정용 스택: 백엔드(uvicorn, 127.0.0.1) + Caddy(Caddyfile.lan, 127.0.0.1 HTTPS).

모든 데이터(DB·프런트 사본·Caddy 내부 CA·로그)는 임시 작업 폴더에 둔다. 시스템 신뢰 저장소를 바꾸지 않는다.
`backend/.venv` 의 파이썬으로 실행한다 (httpx·websockets 필요).
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
from websockets.sync.client import connect as ws_connect

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
DEPLOY = REPO / "deploy"


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def listening_pid(port: int) -> int | None:
    """포트를 실제로 열고 있는 PID (Windows venv 의 python.exe 는 실제 인터프리터를 자식으로 띄운다)."""
    if os.name != "nt":
        return None
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, errors="replace").stdout
    for line in out.splitlines():
        f = line.split()
        if len(f) >= 5 and f[1].endswith(f":{port}") and f[2].endswith(":0"):
            return int(f[-1])
    return None


def wait_until(fn, timeout: float = 20.0, interval: float = 0.1, msg: str = "condition"):
    end = time.monotonic() + timeout
    last = None
    while time.monotonic() < end:
        try:
            last = fn()
            if last:
                return last
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(interval)
    raise AssertionError(f"timeout: {msg} (last={last!r})")


def rid() -> str:
    return str(uuid.uuid4())


class Stack:
    def __init__(self, work: Path, caddy: Path, *, web: Path | None = None, backend_port: int = 8240,
                 https_port: int = 8440, scenario_dir: str | None = None, env_extra: dict | None = None) -> None:
        self.work, self.caddy_bin = Path(work), Path(caddy)
        self.backend_port, self.https_port = backend_port, https_port
        for p in (backend_port, https_port):
            if not port_free(p):
                raise RuntimeError(f"port {p} is in use")
        self.web = self.work / "web"
        self.logs = self.work / "logs"
        self.data = self.work / "data"
        for d in (self.logs, self.data):
            d.mkdir(parents=True, exist_ok=True)
        src = web or REPO / "frontend" / "dist"
        shutil.copytree(src, self.web, dirs_exist_ok=True)  # 다른 작업이 dist 를 다시 빌드해도 영향 없게 사본 사용
        self.db = self.data / "crimefile.db"
        self.base = f"https://localhost:{https_port}"
        self.secret = secrets.token_urlsafe(48)
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CF_", "CRIMEFILE_"))}
        self.env.update({
            "SERVER_SECRET": self.secret, "DB_PATH": str(self.db), "PUBLIC_BASE_URL": self.base,
            "TRUSTED_PROXY": "1", "PYTHONUNBUFFERED": "1", "SCENARIO_DIR": scenario_dir or str(BACKEND / "scenarios"),
            "CF_LAN_HOST": "localhost", "CF_BIND": "127.0.0.1", "CF_HTTPS_PORT": str(https_port),
            "CF_BACKEND": f"127.0.0.1:{backend_port}", "CF_WEB_ROOT": self.web.as_posix(),
            "CF_LOG_DIR": self.logs.as_posix(), "CF_HSTS": "max-age=31536000",  # 운영 값과 같게 두고 측정
            "XDG_DATA_HOME": str(self.work / "caddy-data"), "XDG_CONFIG_HOME": str(self.work / "caddy-config"),
        })
        self.env.update(env_extra or {})
        self.backend: subprocess.Popen | None = None
        self.caddy: subprocess.Popen | None = None
        self._files: list = []

    @property
    def ca_file(self) -> Path:
        return self.work / "caddy-data" / "caddy" / "pki" / "authorities" / "local" / "root.crt"

    def _log(self, name: str):
        f = open(self.logs / name, "ab")
        self._files.append(f)
        return f

    def start_backend(self) -> None:
        cmd = [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1",
               "--port", str(self.backend_port), "--workers", "1", "--ws-max-size", "4096", "--no-proxy-headers", "--no-access-log",
               "--log-level", "warning"]
        log = self._log("backend.log")
        self.backend = subprocess.Popen(cmd, cwd=str(BACKEND), env=self.env, stdout=log, stderr=subprocess.STDOUT)

        def up():
            assert self.backend.poll() is None, "backend exited"
            return httpx.get(f"http://127.0.0.1:{self.backend_port}/api/health", timeout=1, trust_env=False).status_code == 200
        wait_until(up, 40, msg="backend start")

    def stop_backend(self) -> None:
        self._kill(self.backend)
        self.backend = None
        wait_until(lambda: port_free(self.backend_port), msg="backend stop")

    def start_caddy(self) -> None:
        log = self._log("caddy.log")
        self.caddy = subprocess.Popen([str(self.caddy_bin), "run", "--config", str(DEPLOY / "Caddyfile.lan"),
                                       "--adapter", "caddyfile"], env=self.env, stdout=log, stderr=subprocess.STDOUT)

        def up():
            assert self.caddy.poll() is None, "caddy exited"
            return self.ca_file.is_file() and self.client().get("/api/health", timeout=2).status_code == 200
        wait_until(up, 40, msg="caddy start")

    def start(self) -> "Stack":
        self.start_backend()
        self.start_caddy()
        return self

    @staticmethod
    def _kill(p: subprocess.Popen | None) -> None:
        if p and p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
            else:
                p.kill()
            p.wait(15)

    def stop(self) -> None:
        self._kill(self.caddy)
        self._kill(self.backend)
        for f in self._files:
            f.close()

    # ── 클라이언트 ──
    def ssl_context(self) -> ssl.SSLContext:
        return ssl.create_default_context(cafile=str(self.ca_file))  # 검증을 끄지 않는다

    def client(self, source_ip: str | None = None, **kw) -> httpx.Client:
        transport = httpx.HTTPTransport(verify=self.ssl_context(), local_address=source_ip)
        return httpx.Client(base_url=self.base, transport=transport, trust_env=False, **{"timeout": 20, **kw})

    def ws(self, code: str, source_ip: str | None = None, **kw):
        if source_ip:
            kw["source_address"] = (source_ip, 0)
        return ws_connect(f"wss://localhost:{self.https_port}/api/rooms/{code}/ws", ssl=self.ssl_context(),
                          open_timeout=15, max_size=2 ** 22, proxy=None, **kw)


def make_room(client: httpx.Client, scenario: str, size: int) -> tuple[str, list[dict]]:
    r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": scenario, "players": size, "nickname": "방장"})
    assert r.status_code == 201, r.text
    code = r.json()["roomCode"]
    players = [r.json()]
    for i in range(1, size):
        r = client.post(f"/api/rooms/{code}/join", json={"requestId": rid(), "nickname": f"참가자{i}"})
        assert r.status_code == 201, r.text
        players.append(r.json())
    return code, players


def auth(player: dict) -> dict:
    return {"Authorization": f"Bearer {player['token']}"}


def ws_login(stack: Stack, code: str, player: dict, **kw):
    ws = stack.ws(code, **kw)
    ws.send(json.dumps({"type": "auth", "token": player["token"]}))
    return ws


def recv_state(ws, timeout: float = 10.0) -> dict:
    end = time.monotonic() + timeout
    while True:
        m = json.loads(ws.recv(timeout=max(0.1, end - time.monotonic())))
        if m["type"] == "state":
            return m["payload"]
        if m["type"] == "ping":
            ws.send('{"type":"pong"}')
