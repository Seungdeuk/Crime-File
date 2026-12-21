"""Windows 소켓 재사용 회귀 검사. Cloudflare에 연결하지 않고 임시 DB와 합성 사건만 사용한다."""
import importlib.util
import json
import logging
import queue
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='Windows 실행기와 수신 소켓 전용')
ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://local.example.test"


def load_runner():
    spec = importlib.util.spec_from_file_location("runner", ROOT / "deploy/windows/quick_tunnel.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


def test_legacy_restart_keeps_tunnel_alive(tmp_path):
    runner = load_runner()
    runner.QA, runner.DATA = False, tmp_path
    runner.CONTROL, runner.STATE = tmp_path / "control.json", tmp_path / "state.json"
    runner.running = lambda: True
    runner.write(runner.STATE, dict(session="legacy", generation=1, status="ready"))
    with pytest.raises(runner.Failure, match="이전 실행기"):
        runner.control("restart")
    assert not runner.CONTROL.exists()


def test_reuse_listener_and_db(monkeypatch, tmp_path):
    runner = load_runner()
    mock = tmp_path / "packages" / "local-demo"
    shutil.copytree(ROOT / "backend/tests/fixtures/scenarios/syn-location", mock)
    package = mock / "scenario.json"
    data = json.loads(package.read_text("utf8"))
    data["id"] = mock.name
    for r in data["rounds"]:
        r["durationSec"] = 240
        if r["type"] != "vote":
            r["advance"] = {"mode": "all_ready"}
    package.write_text(json.dumps(data), "utf8")
    site = tmp_path / "dist"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text("ok", "ascii")
    runner.SITE, runner.DATA, runner.SCENARIOS = site, tmp_path, mock.parent
    runner.DB, runner.KEY = tmp_path / "test.db", tmp_path / "key"
    runner.CONTROL, runner.STATE = tmp_path / "control.json", tmp_path / "state.json"
    runner.QA = False
    runner.binary = lambda: None
    address = []

    class Adapter:
        closed = False

        def poll(self):
            return 0 if self.closed else None

        def terminate(self):
            self.closed = True

        def wait(self, timeout):
            assert self.closed

    def connect(sock):
        address.append(f"http://127.0.0.1:{sock.getsockname()[1]}")
        messages = queue.Queue()
        messages.put(ORIGIN)
        return Adapter(), messages

    headers = {"Host": "local.example.test", "Origin": ORIGIN, "X-Forwarded-Proto": "https"}

    def ready(url):
        try:
            r = httpx.get(address[0] + "/api/config", headers=headers, timeout=2, trust_env=False)
            return r.json()["publicBaseUrl"] == ORIGIN == url
        except httpx.HTTPError:
            return False

    def wait_for(generation):
        end = time.monotonic() + 25
        while time.monotonic() < end:
            state = runner.read(runner.STATE)
            assert state.get("status") != "error", state.get("error")
            if state.get("generation") == generation and state["status"] == "ready":
                assert state["restartSafe"] is True
                return
            time.sleep(.1)
        pytest.fail("기존 수신 소켓에서 응답 없음")

    runner.connect, runner.public_ok = connect, ready
    for name in ("PUBLIC_BASE_URL", "SERVER_SECRET", "DB_PATH", "SCENARIO_DIR", "CRIMEFILE_DIST",
                 "TRUSTED_PROXY", "TRUSTED_PROXY_HOPS", "CORS_ORIGINS", "SHOW_DEV_EPISODES", "CRIMEFILE_DEV", "LOG_LEVEL"):
        monkeypatch.setenv(name, "")
    old_level = logging.root.manager.disable
    instance = uuid.uuid4().hex
    worker = threading.Thread(target=runner.serve, args=(instance,), daemon=True)
    worker.start()
    try:
        wait_for(1)
        with httpx.Client(base_url=address[0], headers=headers, trust_env=False) as c:
            def post(path, auth=None, **kw):
                res = c.post("/api/rooms" + path, headers=auth, json={"requestId": str(uuid.uuid4()), **kw})
                assert res.is_success
                return res.json()

            host = post("", scenarioId=mock.name, players=4, nickname="Host")
            room = "/" + host["roomCode"]
            assert host["joinUrl"] == ORIGIN + "/r" + room
            people = [host] + [post(room + "/join", nickname="Player" + str(i)) for i in range(3)]
            auths = [{"Authorization": "Bearer " + person["token"]} for person in people]
            for h in auths:
                post(room + "/ready", h, ready=True)
            post(room + "/start", auths[0])

            def state(i, tail="state"):
                res = c.get("/api/rooms" + room + "/" + tail, headers=auths[i])
                assert res.status_code == 200
                return res.json()

            for _ in range(3):
                for h in auths:
                    post(room + "/round/ready", h, roundIndex=state(0)["phase"]["roundIndex"])
            before = state(0)
            first = before["investigation"]["locations"][0]["id"]
            post(room + "/investigate", auths[0], roundIndex=before["phase"]["roundIndex"], locationId=first)
            original = [(state(i), state(i, "me/role")) for i in range(4)]
            assert original[0][0]["evidence"]["mine"]
            for generation in (1, 2):
                runner.write(runner.CONTROL, dict(action="restart", session=instance, generation=generation))
                wait_for(generation + 1)
                for i, (prior, role) in enumerate(original):
                    current = state(i)
                    assert current["room"]["status"] == "RUNNING"
                    assert current["you"] == prior["you"]
                    assert current["phase"]["roundIndex"] == prior["phase"]["roundIndex"]
                    assert current["investigation"] == prior["investigation"]
                    assert current["evidence"] == prior["evidence"]
                    assert state(i, "me/role") == role
        assert len(address) == 1
    finally:
        gen = runner.read(runner.STATE).get("generation", 1)
        runner.write(runner.CONTROL, dict(action="stop", session=instance, generation=gen))
        worker.join(15)
        logging.disable(old_level)
    assert not worker.is_alive() and runner.read(runner.STATE)["status"] == "stopped"
