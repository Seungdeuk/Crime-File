"""Windows Quick Tunnel 실행기. 관리 명령은 이 PC의 파일로만 받는다."""
import argparse
import asyncio
import contextlib
import hashlib
import json
import logging
import msvcrt
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
sys.path.insert(0, str(BACKEND))
ROOT = Path(os.environ["LOCALAPPDATA"]) / "CrimeFile" / "QuickTunnel"
VERSION = "2026.12.0"
SHA256 = "d0e5ea55d46d0d28e5b55029f5a960b08751594634eb75e43652aeeb0082bcba"
DOWNLOAD = f"https://github.com/cloudflare/cloudflared/releases/download/{VERSION}/cloudflared-windows-amd64.exe"
EXE = ROOT / "bin" / f"cloudflared-{VERSION}.exe"
URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")
NO_WINDOW = subprocess.CREATE_NO_WINDOW


class Failure(Exception):
    pass


def read(path):
    try:
        return json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return {}


def write(path, data):
    tmp = path.with_suffix(".tmp-" + secrets.token_hex(5))
    tmp.write_text(json.dumps(data), "utf-8")
    for attempt in range(20):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(.05)


@contextlib.contextmanager
def exclusive(path):
    with path.open("a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise BlockingIOError from exc
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def running():
    try:
        with exclusive(DATA / "run.lock"):
            return False
    except BlockingIOError:
        return True


def binary():
    if not EXE.exists():
        EXE.parent.mkdir(parents=True, exist_ok=True)
        tmp = EXE.with_suffix(".part-" + secrets.token_hex(5))
        with urllib.request.urlopen(DOWNLOAD, timeout=90) as resp, tmp.open("xb") as f:
            shutil.copyfileobj(resp, f)
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != SHA256:
            raise Failure("Cloudflare 다운로드 파일의 검증에 실패했습니다.")
        tmp.replace(EXE)
    if hashlib.sha256(EXE.read_bytes()).hexdigest() != SHA256:
        raise Failure("cloudflared SHA-256 불일치. 실행을 중단했습니다.")


def build():
    npm = shutil.which("npm.cmd")
    if not npm:
        raise Failure("Node.js와 npm.cmd가 필요합니다.")
    # 사용자 지정 출력 경로나 셸 문자열을 받지 않는다.
    subprocess.run([npm, "run", "build", "--", "--outDir", str(SITE)],
                   cwd=REPO / "frontend", check=True, creationflags=NO_WINDOW)


def preflight():
    from app.scenario.loader import load_catalog
    catalog = load_catalog([SCENARIOS])
    if not catalog.ok or not catalog.packages or any(p.scenario.episode == 0 for p in catalog.packages):
        raise Failure("시나리오 검증 실패 또는 비공개 패키지가 없습니다.")
    if QA and {p.scenario.id for p in catalog.packages} != {"syn-location", "syn-puzzle"}:
        raise Failure("합성 전용 경로를 확인하세요.")
    if not QA and any(p.scenario.id.startswith("syn-") for p in catalog.packages):
        raise Failure("친구용 경로에 테스트 자료가 있습니다.")
    # 엔진의 시작 시 복구가 기존 방을 중단시키지 않도록 먼저 고정 해시를 확인한다.
    if DB.exists():
        if not KEY.exists():
            raise Failure("저장된 서버 키가 없습니다. 새 키를 만들지 않고 중단합니다.")
        with contextlib.closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as conn:
            for sid, n, digest in conn.execute(
                "SELECT scenario_id, variant, scenario_hash FROM rooms WHERE status IN ('LOBBY','RUNNING','RESULT')"
            ):
                pkg = catalog.by_id(sid)
                if not pkg or n not in pkg.variants or pkg.variants[n].hash != digest:
                    raise Failure("진행 중인 방의 시나리오가 변경됐습니다. 이전 버전을 복원하세요.")


def connect(sock):
    args = [str(EXE), "tunnel", "--no-autoupdate", "--protocol", "http2",
            "--metrics", "127.0.0.1:0", "--url", f"http://127.0.0.1:{sock.getsockname()[1]}"]
    # 터널에는 앱 비밀키나 다른 서비스의 토큰을 상속하지 않는다.
    keep = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PATH"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    proc = subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    messages = queue.Queue()

    def pump():
        for line in proc.stdout:
            if b"status 429" in line.lower():
                messages.put("limited")
                continue
            found = URL.search(line.decode("utf8", "replace"))
            if found:
                messages.put(found[0])
        messages.put(None)

    threading.Thread(target=pump, daemon=True).start()
    return proc, messages


def public_ok(url):
    try:
        with urllib.request.urlopen(url + "/api/config", timeout=5) as res:
            if res.geturl() != url + "/api/config" or json.load(res).get("publicBaseUrl") != url:
                return False
        with urllib.request.urlopen(url + "/api/health", timeout=5) as res:
            return json.load(res).get("ok") is True
    except (OSError, ValueError):
        return False


def serve(session):
    import uvicorn
    from app.tunnel import create_app

    def report(status, **kw):
        write(STATE, dict(session=session, status=status, restartSafe=True, **kw))

    with exclusive(DATA / "run.lock"):
        report("starting")
        agent = None
        logging.disable(logging.CRITICAL)
        try:
            preflight()
            binary()
            if not KEY.exists():
                with KEY.open("x", encoding="ascii") as file:
                    file.write(secrets.token_urlsafe(48))
            secret = KEY.read_text("ascii").strip()
            if len(secret) < 32:
                raise Failure("서버 키 길이가 잘못됐습니다.")
            # Windows의 중첩 AcceptEx 요청이 복제된 소켓에 남지 않게 select로 수신한다.
            # 원본 소켓은 터널 종료까지 고정하고 Uvicorn에는 회차별 복제본만 넘긴다.
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as loop, socket.socket() as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                listener.bind(("127.0.0.1", 0))
                agent, messages = connect(listener)
                try:
                    url = messages.get(timeout=55)
                except queue.Empty:
                    url = None
                if url == "limited":
                    raise Failure("Cloudflare의 임시 주소 발급 한도에 도달했습니다. 잠시 뒤 다시 시작하세요.")
                if not url:
                    raise Failure("Quick Tunnel 발급 실패. 인터넷 연결과 cloudflared 설정을 확인하세요.")
                os.environ.update(PUBLIC_BASE_URL=url, SERVER_SECRET=secret, DB_PATH=str(DB),
                                  SCENARIO_DIR=str(SCENARIOS), CRIMEFILE_DIST=str(SITE),
                                  TRUSTED_PROXY="1", TRUSTED_PROXY_HOPS="1", CORS_ORIGINS=url,
                                  SHOW_DEV_EPISODES="0", CRIMEFILE_DEV="0", LOG_LEVEL="ERROR")
                generation = 0
                while True:
                    generation += 1
                    report("connecting", url=url, generation=generation)
                    app = create_app()
                    config = uvicorn.Config(app, proxy_headers=False, access_log=False, server_header=False,
                                            ws_max_size=4096, log_config=None, timeout_graceful_shutdown=8)
                    server = uvicorn.Server(config)
                    command = None

                    async def run():
                        nonlocal command
                        with listener.dup() as origin:
                            task = asyncio.create_task(server.serve(sockets=[origin]))
                            ready = False
                            retry = 0
                            probe = None
                            while not task.done():
                                if agent.poll() is not None:
                                    command = "lost"
                                else:
                                    msg = read(CONTROL)
                                    if msg.get("session") == session and msg.get("generation") == generation:
                                        command = msg.get("action")
                                if command in ("stop", "restart", "lost"):
                                    server.should_exit = True
                                    break
                                if server.started and not ready:
                                    if probe is None and time.monotonic() >= retry:
                                        probe = asyncio.create_task(asyncio.to_thread(public_ok, url))
                                    if probe is not None and probe.done():
                                        if probe.result():
                                            ready = True
                                            report("ready", url=url, generation=generation)
                                        probe = None
                                        retry = time.monotonic() + 5
                                await asyncio.sleep(.35)
                            await task

                    loop.run(run())
                    if command == "stop":
                        break
                    if command != "restart":
                        raise Failure("터널 또는 서버가 중단되었습니다.")
                    preflight()
        except Exception as exc:
            report("error", error=str(exc) if isinstance(exc, Failure) else type(exc).__name__)
            return
        finally:
            if agent and agent.poll() is None:
                agent.terminate()
                agent.wait(timeout=10)
        report("stopped")


def show(info):
    status = info.get("status")
    if status == "error":
        raise Failure(info["error"])
    if status == "ready":
        print("합성 시험 전용" if QA else "친구용 접속 주소", info["url"], flush=True)
    elif status == "connecting":
        print("외부 연결 대기 중", info["url"], flush=True)
    elif status == "starting":
        print("시작 중입니다.")
    else:
        print("종료 상태입니다.")


def control(action):
    DATA.mkdir(parents=True, exist_ok=True)
    if action == "status":
        info = read(STATE)
        if running():
            if info.get("status") == "ready" and not public_ok(info["url"]):
                raise Failure("서버는 실행 중이나 현재 외부 HTTPS 확인에 실패했습니다.")
            show(info)
        else:
            show(info if info.get("status") == "error" else {})
        return
    with exclusive(DATA / "command.lock"):
        live = running()
        current = read(STATE)
        if (live and action == "start") or (not live and action == "stop"):
            show(current if live or current.get("status") == "error" else {})
            return
        if action == "start":
            preflight()
            binary()
            build()
            ident = secrets.token_hex(16)
            cmd = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "_serve", "--session", ident]
            if QA:
                cmd.append("--qa")
            proc = subprocess.Popen(cmd, cwd=BACKEND, creationflags=NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # 실행 잠금은 자식이 잡는다. 그 뒤에는 DNS 대기 중에도 Stop을 사용할 수 있다.
            for _ in range(100):
                if running() and read(STATE).get("session") == ident:
                    break
                if proc.poll() is not None:
                    raise Failure("백그라운드 서버를 시작하지 못했습니다.")
                time.sleep(.1)
            goal = 1
        else:
            if not live:
                raise Failure("실행 중인 서버가 없습니다. 먼저 Start를 실행하세요.")
            if action == "restart":
                if not current.get("restartSafe"):
                    raise Failure("이전 실행기로 시작된 세션이라 기존 연결을 유지합니다. 게임 종료 후 Stop과 Start를 사용하세요.")
                preflight()
            ident = current["session"]
            goal = current.get("generation", 1) + 1
            write(CONTROL, dict(session=ident, generation=goal-1, action=action))
    deadline = time.monotonic() + (75 if action == "stop" else 600)
    announced = False
    while time.monotonic() < deadline:
        status = read(STATE)
        if status.get("session") == ident:
            if status["status"] == "error":
                show(status)
            if status["status"] == "stopped" and not running():
                print("서버와 터널이 종료됐습니다.")
                return
            if status.get("generation", 0) >= goal:
                if status["status"] == "ready":
                    show(status)
                    return
                if not announced:
                    show(status)
                    print("외부 HTTPS 연결을 최대 10분간 확인합니다. 창을 닫아도 Status로 확인할 수 있습니다.", flush=True)
                    announced = True
        if action == "start" and proc.poll() is not None:
            raise Failure("백그라운드 서버가 종료됐습니다.")
        time.sleep(.5)
    raise Failure("시간 안에 확인하지 못했습니다. Status로 상태를 확인하거나 Stop으로 종료하세요.")


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "stop", "status", "restart", "_serve"])
    parser.add_argument("--session")
    parser.add_argument("--qa", action="store_true", help="격리된 합성 환경만 실행")
    args = parser.parse_args()
    QA = args.qa
    DATA = ROOT / ("qa" if QA else "play")
    SITE = DATA / "site"
    SCENARIOS = DATA / "scenarios" if QA else REPO / "private_scenarios"
    STATE, CONTROL = DATA / "state.json", DATA / "control.json"
    DB, KEY = DATA / "rooms.db", DATA / "server_secret.txt"
    try:
        if args.action == "_serve":
            if not args.session:
                raise Failure("실행 식별자가 없습니다.")
            serve(args.session)
        else:
            control(args.action)
    except BlockingIOError:
        sys.exit("이미 실행 작업이 진행 중입니다.")
    except Failure as error:
        sys.exit(str(error))
    except Exception as error:
        sys.exit("실행 실패 (" + type(error).__name__ + "). 실행 환경과 권한을 확인하세요.")
