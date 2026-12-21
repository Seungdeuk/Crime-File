"""출시 압축을 풀고 테스트 전용 HTTPS와 WSS로 합성 게임을 연다. 운영 파일 접근 없음."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from contextlib import ExitStack, closing

import httpx
from websockets.sync.client import connect

REPO = Path(__file__).resolve().parents[2]


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def check(ok):
    if not ok:
        raise RuntimeError("합성 검사 실패")


def run(root, archive, stack):
    with tarfile.open(archive) as tar:
        check(all(m.isfile() and m.name.split("/")[0] in {
            "backend", "ops", "site", "wheels", "requirements.txt", "SHA256SUMS"} for m in tar))
        tar.extractall(root, filter="data")
    manifest = (root / "SHA256SUMS").read_bytes()
    check(hashlib.sha256(manifest).hexdigest()[:16] == archive.stem.split("-")[-1].split(".")[0])
    for line in manifest.decode().splitlines():
        sha, path = line.split("  ", 1)
        check(hashlib.sha256((root / path).read_bytes()).hexdigest() == sha)
    print("릴리스 파일 해시 대조", len(manifest.splitlines()), flush=True)
    data = root / "mock"
    package = data / "scenarios/local-demo"
    shutil.copytree(REPO / "backend/tests/fixtures/scenarios/syn-location", package)
    path = package / "scenario.json"
    meta = json.loads(path.read_text("utf8"))
    meta["id"] = package.name
    meta["episode"] = 999
    path.write_text(json.dumps(meta), "utf8")
    (data / "db").mkdir()
    (data / "server_secret.txt").write_text("test-key-" * 6, encoding="ascii")
    db = data / "db/rooms.db"
    with closing(sqlite3.connect(db)) as con:
        con.executescript((root / "backend/app/db/schema.sql").read_text("utf8"))
    sys.path.insert(0, str(root / "ops"))
    import launch
    key = launch.preflight(data)
    openssl = shutil.which("openssl") or r"C:\Program Files\Git\usr\bin\openssl.exe"
    caddy = os.environ.get("CADDY_BIN") or shutil.which("caddy") or REPO / "backend/.venv/Scripts/caddy.exe"
    env = dict(os.environ, CF_IP="127.0.0.1", APPDATA=str(root), LOCALAPPDATA=str(root),
               HOME=str(root), XDG_DATA_HOME=str(root), XDG_CONFIG_HOME=str(root))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    opts = dict(cwd=root, env=env, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([caddy, "adapt", "--config", "ops/Caddyfile", "--adapter", "caddyfile"], check=True, **opts)
    subprocess.run([openssl, "req", "-new", "-newkey", "rsa:2048", "-nodes", "-x509", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", "privkey.pem", "-out", "fullchain.pem"], check=True, **opts)
    public, api = port(), port()
    check(public != api)
    env["CF_IP"] = f"127.0.0.1:{public}"
    origin = "https://" + env["CF_IP"]
    edge = (root / "ops/https.caddy").read_text("utf8")
    edge = edge.replace("/etc/crimefile/", "").replace("127.0.0.1:8000", f"127.0.0.1:{api}")
    edge = edge.replace("https://{$CF_IP} {", "https://{$CF_IP} {\n bind 127.0.0.1")
    (root / "Caddyfile").write_text("{\n admin off\n auto_https off\n default_sni 127.0.0.1\n}\n"+edge, "utf8")
    env.update(PUBLIC_BASE_URL=origin, CORS_ORIGINS=origin, SERVER_SECRET=key,
               SCENARIO_DIR=str(package.parent), DB_PATH=str(db), CRIMEFILE_DIST=str(root / "site"),
               TRUSTED_PROXY="1", TRUSTED_PROXY_HOPS="1", LOG_LEVEL="ERROR", CRIMEFILE_DEV="0")

    def start(command):
        proc = subprocess.Popen(command, **opts)
        def stop():
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=15)
        stack.callback(stop)
        return proc

    proxy = start([caddy, "run", "--config", "Caddyfile", "--adapter", "caddyfile"])
    server = start([sys.executable, "-I", "-B", "-m", "uvicorn", "app.tunnel:create_app",
                    "--app-dir", "backend", "--factory", "--host", "127.0.0.1", "--port", str(api),
                    "--ws", "websockets-sansio", "--http", "h11", "--loop", "asyncio", "--ws-max-size", "4096",
                    "--no-proxy-headers", "--no-access-log", "--workers", "1"])
    ssl_ctx = ssl.create_default_context(cafile=str(root / "fullchain.pem"))
    client = stack.enter_context(httpx.Client(base_url=origin, verify=ssl_ctx, trust_env=False, timeout=8))
    for _ in range(100):
        check(proxy.poll() is None and server.poll() is None)
        try:
            if client.get("/api/health").status_code == 200:
                break
        except httpx.TransportError:
            pass
        time.sleep(.2)
    check(client.get("/api/config").json()["publicBaseUrl"] == origin)
    check(client.get("/").status_code == 200)
    for loc in ("/server_secret.txt", "/rooms.db", "/scenarios/local-demo/scenario.json",
                "/api/docs", "/admin", "/openapi.json", "/.env", "/assets/backup.tar.gz"):
        check(client.get(loc).status_code == 404)
    print("로컬 TLS, 주소 설정, 차단 경로 8건 확인", flush=True)

    def post(path, headers=None, **kw):
        r = client.post("/api/rooms"+path, headers=headers, json={"requestId": str(uuid.uuid4()), **kw})
        check(r.is_success)
        return r.json()

    host = post("", scenarioId=package.name, players=4, nickname="QA0")
    room = "/" + host["roomCode"]
    check(host["joinUrl"] == origin + "/r" + room and client.get(host["joinUrl"]).is_success)
    endpoint = "wss://" + env["CF_IP"] + "/api/rooms" + room + "/ws"
    sessions = [host] + [post(room+"/join", nickname=f"QA{i}") for i in range(1, 4)]
    streams = []
    headers = []
    for person in sessions:
        ws = stack.enter_context(connect(endpoint, ssl=ssl_ctx, proxy=None, origin=origin, open_timeout=8))
        streams.append(ws)
        ws.send(json.dumps({"type":"auth", "token":person["token"]}))
        headers.append({"Authorization":"Bearer "+person["token"]})
        post(room+"/ready", headers[-1], ready=True)
    post(room+"/start", headers[0])
    for ws, person in zip(streams, sessions):
        for _ in range(30):
            frame = json.loads(ws.recv(timeout=10))
            if frame["type"] == "state" and frame["payload"]["room"]["status"] == "RUNNING":
                check(frame["payload"]["you"]["playerId"] == person["playerId"])
                break
        else:
            raise RuntimeError("WS 상태 미도달")
    check(client.get("/api/rooms"+room+"/me/role").status_code == 401)
    roles = [client.get("/api/rooms"+room+"/me/role", headers=h).json()["character"]["id"] for h in headers]
    check(len(set(roles)) == 4)
    print("초대 링크, 4좌석 역할 분리, WSS 게임 시작 동기화 확인", flush=True)
    stack.close()
    check(launch.preflight(data) == key)
    with closing(sqlite3.connect(db)) as con:
        con.execute("UPDATE rooms SET scenario_hash='different'")
        con.commit()
    try:
        launch.preflight(data)
    except ValueError:
        with closing(sqlite3.connect(db)) as con:
            check(con.execute("SELECT status FROM rooms").fetchone()[0] == "RUNNING")
        print("패키지 변경 시 기존 방 쓰기 전 시작 거부 확인")
    else:
        raise RuntimeError("해시 보호 누락")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        with tempfile.TemporaryDirectory(prefix="cf-cloud-") as td, ExitStack() as resources:
            run(Path(td), Path(sys.argv[1]), resources)
    except Exception as exc:
        import traceback
        print("검증 중단", type(exc).__name__, [f.lineno for f in traceback.extract_tb(exc.__traceback__)][-5:])
        sys.exit(1)
