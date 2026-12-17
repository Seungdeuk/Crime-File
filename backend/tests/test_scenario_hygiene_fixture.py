"""위생 도구가 합성 픽스처 경로만 명시적으로 허용하고, 그 밖의 시나리오처럼 보이는 파일은 계속 거부하는지."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import check_repo_hygiene as h  # noqa: E402
from tests.test_repo_hygiene import GOOD_DOCKERIGNORE, GOOD_IGNORE, git, put  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
FX = "backend/tests/fixtures/scenarios/syn-location"


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    put(tmp_path, ".gitignore", GOOD_IGNORE)
    put(tmp_path, ".dockerignore", GOOD_DOCKERIGNORE)
    put(tmp_path, "backend/scenarios/ep00/scenario.json")
    put(tmp_path, "backend/scenarios/PUBLIC_ALLOWLIST", "ep00\n")
    h.update_manifest(tmp_path, h._files(tmp_path), h._allowlist(tmp_path))
    git(tmp_path, "add", "-A")
    return tmp_path


def test_allowlist_is_explicit_and_single():
    assert h.SYNTHETIC_FIXTURE_ROOTS == (FX,)


def test_real_fixture_files_pass_path_check():
    files = sorted(p.relative_to(REPO).as_posix() for p in (REPO / FX).rglob("*") if p.is_file())
    assert f"{FX}/scenario.json" in files and f"{FX}/variants/5.json" in files
    assert h.check_paths(files, {"ep00-lost-trophy"}) == []


@pytest.mark.parametrize("rel", ["scenario.json", "variants/4.json", "variants/6.json", "assets/private/x.png", "SENTINELS.md"])
def test_fixture_files_allowed_tracked_and_untracked(repo, rel):
    put(repo, f"{FX}/{rel}")
    assert h.run_checks(repo) == []  # 미추적 (git add . 하면 들어갈 파일)
    git(repo, "add", "-A")
    assert h.run_checks(repo) == []


@pytest.mark.parametrize("rel", [
    "backend/tests/fixtures/scenarios/other/scenario.json",                 # 다른 합성 폴더 이름
    "backend/tests/fixtures/scenarios/syn-location-real/scenario.json",     # 접두사만 같은 폴더
    "backend/tests/fixtures/scenarios/syn-locationx/variants/4.json",
    "backend/tests/fixtures/scenario.json",                                 # 픽스처 루트 바로 아래
    "backend/tests/fixtures/scenarios/scenario.json",
    "backend/tests/scenario.json",
    "backend/tests/fixtures/scenarios/syn/variants/5.json",
    "cases/syn-location/scenario.json",
    "tests/fixtures/scenarios/syn-location/scenario.json",                  # backend/ 없는 경로
    "backend/scenarios/syn-location/scenario.json",                         # 허용 목록 밖의 공개 영역
])
def test_real_looking_scenario_files_elsewhere_still_rejected(repo, rel):
    put(repo, rel)
    git(repo, "add", "-A")
    assert h.run_checks(repo), rel


@pytest.mark.parametrize("rel", [
    "private_scenarios/s.json",             # 픽스처 아래에 숨겨도 비공개 경로 규칙이 먼저 걸린다
    "x.zip", "k.pem", ".env", "kit.bak",
])
def test_forbidden_stuff_inside_fixture_still_rejected(repo, rel):
    put(repo, f"{FX}/{rel}")
    git(repo, "add", "-f", "-A")
    assert h.run_checks(repo), rel


def test_oversized_fixture_file_rejected(repo):
    p = repo / FX / "assets" / "public" / "big.png"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"0" * (h.MAX_SCENARIO_FILE_BYTES + 1))
    git(repo, "add", "-A")
    assert any("big.png" in x for x in h.run_checks(repo))


def test_authoring_kit_name_still_rejected_inside_fixture(repo):
    put(repo, f"{FX}/scenario-authoring-kit.txt")
    assert h.run_checks(repo)


def test_repo_tools_script_still_passes_on_this_repo():
    problems = h.check_paths(h._files(h._toplevel(REPO)), h._allowlist(h._toplevel(REPO)))
    assert [p for p in problems if "syn-location" in p] == []
