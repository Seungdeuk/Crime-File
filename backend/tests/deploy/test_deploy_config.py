"""deploy/ 설정 파일의 필수 항목. Caddy 문법 검사는 CADDY_BIN 환경변수가 있을 때만 한다(없으면 건너뜀)."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
SITE = (DEPLOY / "site.caddy").read_text(encoding="utf-8")


def test_env_example_has_no_values():
    keys = []
    for line in (DEPLOY / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            key, sep, value = line.partition("=")
            assert sep and value == "", f"값이 있는 항목: {key}"
            keys.append(key)
    assert {"SERVER_SECRET", "PUBLIC_BASE_URL", "DB_PATH", "TRUSTED_PROXY", "LOG_LEVEL"} <= set(keys)


@pytest.mark.parametrize("needle", [
    "Strict-Transport-Security", "default-src 'self'", "frame-ancestors 'none'", "object-src 'none'",
    'Referrer-Policy "no-referrer"', 'X-Content-Type-Options "nosniff"', "wss://{http.request.hostport}",
    "header_up X-Forwarded-For {remote_host}", "try_files {path} /index.html", "handle_errors", "roll_keep 14",
    "roll_interval 24h",
    "request>headers delete",
])
def test_site_has_required_directive(needle):
    assert needle in SITE


def test_csp_does_not_allow_inline_or_eval():
    csp = re.search(r'Content-Security-Policy "([^"]+)"', SITE).group(1)
    assert "unsafe" not in csp and "*" not in csp and "data:" not in csp


@pytest.mark.parametrize("path", ["systemd/crimefile.service", "windows/Start-CrimeFile.ps1"])
def test_app_runs_as_single_loopback_process(path):
    text = (DEPLOY / path).read_text(encoding="utf-8-sig")
    command = next(ln for ln in text.splitlines() if "uvicorn app.main:create_app" in ln)
    for flag in ("--host 127.0.0.1", "--ws-max-size 4096", "--no-proxy-headers", "--no-access-log"):
        assert flag in command
    assert re.findall(r"--workers \S+", command) == ["--workers 1"]


def test_lan_config_does_not_touch_trust_store():
    text = (DEPLOY / "Caddyfile.lan").read_text(encoding="utf-8")
    assert re.search(r"^\s*skip_install_trust\s*$", text, re.M) and re.search(r"^\s*admin off\s*$", text, re.M)


@pytest.mark.parametrize("name", ["Caddyfile", "Caddyfile.lan"])
def test_caddy_adapts(name, tmp_path):
    caddy = os.environ.get("CADDY_BIN") or shutil.which("caddy")
    if not caddy:
        pytest.skip("caddy 없음 (CADDY_BIN 으로 지정)")
    tmp_path = tmp_path / "with space"  # Windows 사용자 폴더처럼 공백이 있는 경로
    tmp_path.mkdir()
    env = {**os.environ, "CF_DOMAIN": "game.example.org", "CF_LAN_HOST": "localhost", "CF_WEB_ROOT": tmp_path.as_posix(),
           "CF_LOG_DIR": tmp_path.as_posix(), "XDG_DATA_HOME": str(tmp_path / "d"), "XDG_CONFIG_HOME": str(tmp_path / "c")}
    # adapt 만 한다 (인증서 발급·포트 열기 없음)
    r = subprocess.run([caddy, "adapt", "--config", str(DEPLOY / name), "--adapter", "caddyfile"],
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    assert "Content-Security-Policy" in r.stdout


def test_requirements_lock_pins_runtime_dependencies():
    lines = [ln for ln in (DEPLOY / "requirements.lock").read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    pins = {}
    for line in lines:
        spec, _, marker = line.partition(";")
        name, sep, version = spec.strip().partition("==")
        assert sep and version and not name.startswith("-"), line
        pins[name.lower()] = marker.strip()
    assert {"fastapi", "starlette", "pydantic", "pydantic_core", "uvicorn", "websockets", "h11", "anyio"} <= set(pins)
    assert pins["colorama"] == 'sys_platform == "win32"'


def test_windows_script_hides_secret_from_caddy():
    text = (DEPLOY / "windows/Start-CrimeFile.ps1").read_text(encoding="utf-8-sig")
    started = text.index("$backend = Start-Process")
    cleared = text.index("SetEnvironmentVariable('SERVER_SECRET', $null")
    assert started < cleared < text.index("$caddy = Start-Process")


@pytest.mark.parametrize("value,expected", [(None, "localhost:2019"), ("off", None)])
def test_domain_config_admin_endpoint(value, expected, tmp_path):
    caddy = os.environ.get("CADDY_BIN") or shutil.which("caddy")
    if not caddy:
        pytest.skip("caddy 없음 (CADDY_BIN 으로 지정)")
    env = {**os.environ, "CF_DOMAIN": "game.example.org", "CF_WEB_ROOT": tmp_path.as_posix(), "CF_LOG_DIR": tmp_path.as_posix()}
    env.pop("CF_ADMIN", None)
    if value:
        env["CF_ADMIN"] = value
    r = subprocess.run([caddy, "adapt", "--config", str(DEPLOY / "Caddyfile"), "--adapter", "caddyfile"],
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    admin = json.loads(r.stdout)["admin"]
    assert admin == ({"disabled": True} if expected is None else {"listen": expected})
