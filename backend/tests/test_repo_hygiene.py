import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import check_repo_hygiene as h  # noqa: E402

CRLF, LF, BIN = bytes([13, 10]), bytes([10]), bytes([0, 1])
GOOD_IGNORE = "private_scenarios/\n*.zip\n.env\n*.db\n"
GOOD_DOCKERIGNORE = "private_scenarios\n*.zip\n.env\nbackend/scenarios/*\n"


def git(root, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                    "-c", "core.autocrlf=false", *a], cwd=root, check=True, capture_output=True)


def write_bytes(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def put(root, rel, text="{}"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    put(tmp_path, ".gitignore", GOOD_IGNORE)
    put(tmp_path, ".dockerignore", GOOD_DOCKERIGNORE)
    put(tmp_path, "backend/scenarios/ep00/scenario.json")
    put(tmp_path, "backend/scenarios/ep00/variants/4.json")
    put(tmp_path, "backend/scenarios/PUBLIC_ALLOWLIST", "# 주석\nep00\n")
    h.update_manifest(tmp_path, h._files(tmp_path), h._allowlist(tmp_path))
    git(tmp_path, "add", "-A")
    return tmp_path


def test_clean(repo):
    assert h.run_checks(repo) == []


def test_clean_from_subdirectory(repo):
    assert h.run_checks(repo / "backend") == []


@pytest.mark.parametrize("rel", [
    "private_scenarios/ep01/scenario.json",
    "Private_Scenarios/s.json",                  # 대소문자 우회
    "sub/private_scenarios/s.json",
    "scenarios_private/s.json",
    "backend/scenarios/real.json",               # scenarios 바로 아래 파일
    "backend/scenarios/real/scenario.json",      # 허용 목록에 없는 폴더
    "backend/Scenarios/Real/deep/er/x.png",      # 대소문자 + 깊은 경로
    "cases/x/scenario.json",                     # 엉뚱한 위치의 시나리오
    "somewhere/variants/5.json",
    "scenario-authoring-kit.txt", "docs/Scenario-Authoring-Kit/readme.md",
    "x.zip", "x.tar.gz", "x.gz", "backup.bak", "data.sqlite", "app.db", "k.pem",
    ".env", ".env.production", "tools/cloud.env", "prod.env.local", "service-account.json",
    "data.sqlite3-wal", "data.sqlite-shm", "backup.dump", "db.backup", "test-results/result.json",
    "secrets/session", "trace.har", "auth.p12", "application_default_credentials.json",
    "local/direct.dpapi", "key.ppk", "vault.kdbx", "cloud.tfstate.backup", ".pgpass",
    "pgpass.conf", ".pg_service.conf", "state/storageState.json", "auth-state-guest.json",
    ".netrc", ".envrc", "database.pgdump", "profile.trace", "session.webm", "session.mp4",
])
def test_forbidden_paths_detected_even_when_tracked_by_force(repo, rel):
    put(repo, rel)
    git(repo, "add", "-f", "-A")
    assert h.run_checks(repo), rel


def test_untracked_not_ignored_file_is_flagged(repo):
    put(repo, "cases/y/scenario.json")  # git add . 하면 들어갈 파일 (add 하지 않음)
    assert h.run_checks(repo)


def test_env_example_allowed(repo):
    put(repo, ".env.example", "A=1")
    git(repo, "add", "-A")
    assert h.run_checks(repo) == []


def test_ignored_private_dir_not_flagged(repo):
    put(repo, "private_scenarios/ep01/scenario.json")
    assert h.run_checks(repo) == []  # 무시되므로 추적·후보에 없음


def test_missing_ignore_pattern_fails(repo):
    put(repo, ".gitignore", "*.zip\n")
    assert h.run_checks(repo)


def refresh(repo):
    h.update_manifest(repo, h._files(repo), h._allowlist(repo))
    git(repo, "add", "-A")


def test_manifest_added_file_detected(repo):
    put(repo, "backend/scenarios/ep00/variants/5.json")
    git(repo, "add", "-A")
    probs = h.run_checks(repo)
    assert any("5.json" in p and "추가" in p for p in probs)


def test_manifest_missing_file_detected(repo):
    (repo / "backend/scenarios/ep00/variants/4.json").unlink()
    probs = h.run_checks(repo)
    assert any("4.json" in p for p in probs)


def test_manifest_hash_mismatch_detected(repo):
    put(repo, "backend/scenarios/ep00/scenario.json", '{"changed": true}')
    probs = h.run_checks(repo)
    assert any("scenario.json" in p and "해시" in p for p in probs)


def test_manifest_file_missing_detected(repo):
    (repo / h.MANIFEST_FILE).unlink()
    assert any("PUBLIC_MANIFEST" in p for p in h.run_checks(repo))


def test_manifest_entry_outside_allowlist_detected(repo):
    m = repo / h.MANIFEST_FILE
    m.write_text(m.read_text(encoding="utf-8") + "0" * 64 + "  other/x.json" + chr(10), encoding="utf-8")
    assert any("other/x.json" in p for p in h.run_checks(repo))


def test_manifest_crlf_lf_equivalent(repo):
    write_bytes(repo, "backend/scenarios/ep00/scenario.json", b'{' + CRLF + b'  "a": 1' + CRLF + b'}' + CRLF)
    refresh(repo)
    assert h.run_checks(repo) == []
    write_bytes(repo, "backend/scenarios/ep00/scenario.json", b'{' + LF + b'  "a": 1' + LF + b'}' + LF)  # autocrlf 변환을 흉내
    assert h.run_checks(repo) == []


def test_binary_hashed_raw(repo):
    write_bytes(repo, "backend/scenarios/ep00/img.png", b"PNG" + CRLF + BIN + CRLF)
    refresh(repo)
    assert h.run_checks(repo) == []
    write_bytes(repo, "backend/scenarios/ep00/img.png", b"PNG" + LF + BIN + LF)  # 바이너리는 줄바꿈 정규화 안 함
    assert any("img.png" in p for p in h.run_checks(repo))


def test_update_manifest_cli_reports_names_only(repo, capsys):
    put(repo, "backend/scenarios/ep00/scenario.json", '{"SECRET-BODY": 1}')
    put(repo, "backend/scenarios/ep00/variants/9.json", '{"SECRET-BODY": 2}')
    assert h.main(["--root", str(repo), "--update-manifest"]) == 0
    out = capsys.readouterr().out
    assert "scenario.json" in out and "9.json" in out and "SECRET-BODY" not in out
    assert h.run_checks(repo) == []


def test_oversize_scenario_file_fails(repo, monkeypatch):
    monkeypatch.setattr(h, "MAX_SCENARIO_FILE_BYTES", 10)
    put(repo, "backend/scenarios/ep00/big.json", "x" * 50)
    refresh(repo)
    assert any("5 MB" in p for p in h.run_checks(repo))


def test_history_detects_committed_then_deleted_forbidden_file(repo):
    git(repo, "commit", "-q", "-m", "init")
    put(repo, "private_scenarios/ep01/scenario.json")
    git(repo, "add", "-f", "-A")
    git(repo, "commit", "-q", "-m", "oops")
    git(repo, "rm", "-q", "-r", "private_scenarios")
    git(repo, "commit", "-q", "-m", "remove")
    assert h.run_checks(repo) == []  # 현재 트리는 깨끗하지만
    assert any("private_scenarios" in p for p in h.history_problems(repo))
    assert h.main(["--root", str(repo)]) == 0
    assert h.main(["--root", str(repo), "--history"]) == 1


def test_history_clean(repo):
    git(repo, "commit", "-q", "-m", "init")
    assert h.history_problems(repo) == []
    assert h.main(["--root", str(repo), "--history"]) == 0


REAL_ROOT = Path(__file__).resolve().parents[2]


def _real_problems():
    # 매니페스트가 .gitignore 예외 없이 무시되는 상태만 별도 취급한다 (그 외 문제는 모두 실패).
    return h.run_checks(REAL_ROOT)


def test_real_repo_passes():
    assert _real_problems() == []


def test_real_repo_history_passes():
    assert h.history_problems(REAL_ROOT) == []


def test_real_repo_cli_exit_code():
    r = subprocess.run([sys.executable, str(REAL_ROOT / "tools/check_repo_hygiene.py"), "--history"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout


def test_real_repo_policy_files():
    root = Path(__file__).resolve().parents[2]
    gi = (root / ".gitignore").read_text(encoding="utf-8")
    assert "private_scenarios/" in gi and "backend/scenarios/*" in gi
