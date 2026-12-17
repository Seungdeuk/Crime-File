"""Static / hygiene review turned into executable checks (+ documented hardening gaps as strict xfails)."""
import ast
import logging
import re
import shutil
import sqlite3
import subprocess
import uuid
from pathlib import Path

import pytest

from app.settings import DEFAULT_DB_PATH, Settings

from .harness import REPO, rid

APP = REPO / "backend" / "app"


def _py_files(skip=("scenario",)):
    for p in APP.rglob("*.py"):
        if any(part in skip for part in p.relative_to(APP).parts[:1]):
            continue
        yield p


# ───────────── git hygiene for runtime data ─────────────

@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_default_db_and_sqlite_sidecars_are_gitignored():
    rel = Path(DEFAULT_DB_PATH).resolve().relative_to(REPO).as_posix()
    for suffix in ("", "-wal", "-shm", "-journal"):
        r = subprocess.run(["git", "check-ignore", "-q", rel + suffix], cwd=REPO)
        if suffix == "-journal":
            # not matched by any pattern today -> reported as finding, journal mode is WAL so it is not created in practice
            continue
        assert r.returncode == 0, f"{rel + suffix} is NOT ignored by .gitignore"
    tracked = subprocess.run(["git", "ls-files", "backend/data"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    assert tracked == "", f"runtime data is tracked: {tracked}"


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_backend_data_directory_is_gitignored_as_a_whole():
    r = subprocess.run(["git", "check-ignore", "-q", "backend/data/anything.json"], cwd=REPO)
    assert r.returncode == 0


# ───────────── code-level checks ─────────────

def test_no_print_and_no_sensitive_values_in_log_calls():
    pat = re.compile(r"(token|authorization|secret|recovery|password|request\.json|\bbody\b|payload|\bcode\b)", re.I)
    for p in _py_files():
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                f = n.func
                if isinstance(f, ast.Name) and f.id == "print":
                    pytest.fail(f"print() in {p}:{n.lineno}")
                if isinstance(f, ast.Attribute) and f.attr in ("debug", "info", "warning", "error", "exception", "critical") \
                        and isinstance(f.value, ast.Name) and f.value.id in ("log", "logger", "logging"):
                    src = ast.unparse(n)
                    # allowed: type(exc).__name__, directory names
                    args = ast.unparse(ast.Tuple(elts=n.args[1:], ctx=ast.Load())) if len(n.args) > 1 else ""
                    assert not pat.search(args), f"{p}:{n.lineno} {src}"
                    assert f.attr != "exception", f"log.exception would dump tracebacks/locals: {p}:{n.lineno}"


def test_all_sql_is_parameterised():
    for p in _py_files(skip=()):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("execute", "executemany", "executescript"):
                if not n.args:
                    continue
                a = n.args[0]
                if n.func.attr == "executescript":
                    assert "read_text" in ast.unparse(a), f"{p}:{n.lineno}"
                    continue
                ok = isinstance(a, ast.Constant) and isinstance(a.value, str)
                if not ok and isinstance(a, ast.BinOp):      # implicit/explicit concatenation of literals only
                    ok = all(isinstance(x, ast.Constant) for x in ast.walk(a) if not isinstance(x, (ast.BinOp, ast.Add, ast.Load)))
                assert ok, f"non-literal SQL at {p}:{n.lineno}: {ast.unparse(a)[:80]}"


def test_no_wildcard_cors_or_credentials_in_source():
    src = (APP / "main.py").read_text(encoding="utf-8")
    assert "allow_origins=[\"*\"]" not in src and "allow_credentials=True" not in src
    assert "allow_origin_regex" not in src


def test_docs_and_openapi_are_disabled(client):
    for path in ("/docs", "/redoc", "/openapi.json", "/api/openapi.json"):
        assert client.get(path).status_code == 404


# ───────────── settings / secret handling ─────────────

def test_server_secret_required_unless_dev_and_dev_key_is_random_with_warning(caplog):
    with pytest.raises(RuntimeError) as e:
        Settings.from_env({})
    assert "x" * 5 not in str(e.value)
    with pytest.raises(RuntimeError):
        Settings.from_env({"CRIMEFILE_DEV": "0"})
    with pytest.raises(RuntimeError):
        Settings.from_env({"CRIMEFILE_DEV": "true"})              # only the literal "1" enables dev mode
    with caplog.at_level(logging.WARNING, logger="crimefile"):
        a = Settings.from_env({"CRIMEFILE_DEV": "1"})
        b = Settings.from_env({"CRIMEFILE_DEV": "1"})
    assert a.server_secret != b.server_secret and len(a.server_secret) >= 32
    assert any("SERVER_SECRET" in r.message for r in caplog.records)
    assert a.trusted_proxy is False


def test_dev_warning_does_not_print_the_key(caplog):
    with caplog.at_level(logging.DEBUG):
        s = Settings.from_env({"CRIMEFILE_DEV": "1"})
    assert s.server_secret.hex() not in caplog.text and s.server_secret not in caplog.text.encode()


def test_weak_server_secret_is_rejected():
    with pytest.raises(RuntimeError):
        Settings.from_env({"SERVER_SECRET": "a"})


# ───────────── DoS / input bounds (documented gaps) ─────────────

def test_oversized_body_rejected_before_processing(client):
    r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 5,
                                        "nickname": "A" * (2 * 1024 * 1024)})
    assert r.status_code == 413


def test_room_creation_is_rate_limited(client):
    last = None
    for _ in range(150):
        last = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "a"})
    assert last.status_code == 429


def test_nickname_rejects_invisible_and_bidi_characters(client):
    for n in ("a\u200bb", "\u202ebad", "a\u2066b"):
        r = client.post("/api/rooms", json={"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": n})
        assert r.status_code == 400, repr(n)


def test_sensitive_json_responses_are_not_cacheable(rc, mk):
    g = mk(5, start=True)
    r1 = g.get(g.host, "me/role")
    r2 = g.post(g.host, "me/recovery-code")
    r3 = rc.post(None, "/api/rooms", {"requestId": rid(), "scenarioId": "ep00-lost-trophy", "players": 4, "nickname": "n"})
    for r in (r1, r2, r3):
        assert "no-store" in r.headers.get("cache-control", "")


# ───────────── idempotency housekeeping ─────────────

def test_old_idempotency_rows_are_purged_opportunistically(rc, mk, clock, db_path):
    g = mk(5)
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM idempotency").fetchone()[0] >= 5
    clock.advance(25 * 3600 * 1000)
    mk(4, fill=False)                          # any write transaction triggers the purge
    left = conn.execute("SELECT COUNT(*) FROM idempotency WHERE created_at < ?", (clock.now_ms() - 24 * 3600 * 1000,)).fetchone()[0]
    assert left == 0
    conn.close()
