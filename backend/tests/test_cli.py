import json
import os
import subprocess
import sys

from app.scenario import validate
from tests.conftest import EP00, REPO, edit_json


def run(*args):
    return subprocess.run([sys.executable, "-m", "app.scenario.validate", *map(str, args)], cwd=REPO / "backend",
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def test_ok_exit0():
    r = run(EP00)
    assert r.returncode == 0 and "ep00-lost-trophy" in r.stdout


def test_error_exit1_and_no_secret_leak(ep00_dir):
    sentinel = "SENTINEL-TRUTH-9f3a"
    edit_json(ep00_dir, "variants/5.json", lambda d: (d["solution"]["truth"].append(sentinel), d["roles"].pop("staff")))
    r = run(ep00_dir)
    assert r.returncode == 1
    assert sentinel not in r.stdout and sentinel not in r.stderr


def test_none_found_exit2(tmp_path):
    assert run(tmp_path).returncode == 2


def test_json_output(ep00_dir):
    r = run(ep00_dir, "--json")
    data = json.loads(r.stdout)
    assert data["ok"] is True and data["scenarios"][0]["variants"] == [4, 5, 6]


def test_duplicate_scenario_id_across_roots(ep00_dir, tmp_path):
    import shutil
    other = tmp_path / "other" / "ep00-lost-trophy"
    shutil.copytree(EP00, other)
    r = run(ep00_dir, other)
    assert r.returncode == 1 and "DUP_SCENARIO_ID" in r.stdout


def test_scenario_dir_env(monkeypatch, ep00_dir):
    from app.config import scenario_roots
    assert scenario_roots({"SCENARIO_DIR": str(ep00_dir)}) == [ep00_dir]
    assert validate.main([str(ep00_dir)]) == 0
