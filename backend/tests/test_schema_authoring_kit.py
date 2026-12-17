"""tools/build_authoring_kit.py: 키트의 정확한 파일 목록 고정과 누출 검사."""
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
import build_authoring_kit as kit  # noqa: E402

from app.scenario.loader import load_package  # noqa: E402

EXPECTED = [
    "REGISTER_AND_VALIDATE.md",
    "SCENARIO_GUIDE.md",
    "SCHEMA_CHANGELOG.md",
    "examples/ep00-lost-trophy/assets/private/ep00-photo.png",
    "examples/ep00-lost-trophy/scenario.json",
    "examples/ep00-lost-trophy/variants/4.json",
    "examples/ep00-lost-trophy/variants/5.json",
    "examples/ep00-lost-trophy/variants/6.json",
    "hotspot_picker.html",
    "examples/syn-hotspot/assets/private/decisive-photo.png",
    "examples/syn-hotspot/assets/private/ending-alpha.png",
    "examples/syn-hotspot/assets/private/ending-bravo.png",
    "examples/syn-hotspot/assets/private/plain-photo.png",
    "examples/syn-hotspot/assets/private/pu-hidden-twist.png",
    "examples/syn-hotspot/assets/private/room-atrium.png",
    "examples/syn-hotspot/assets/private/room-garden.png",
    "examples/syn-hotspot/assets/private/room-lab.png",
    "examples/syn-hotspot/assets/private/room-roof.png",
    "examples/syn-hotspot/assets/private/room-vault.png",
    "examples/syn-hotspot/assets/private/truth.png",
    "examples/syn-hotspot/assets/private/zoom-garden-box.png",
    "examples/syn-hotspot/assets/public/briefing.png",
    "examples/syn-hotspot/assets/public/loc-atrium.png",
    "examples/syn-hotspot/assets/public/loc-garden.png",
    "examples/syn-hotspot/assets/public/loc-lab.png",
    "examples/syn-hotspot/assets/public/portrait-alpha.png",
    "examples/syn-hotspot/assets/public/poster.png",
    "examples/syn-hotspot/assets/public/round-brief.png",
    "examples/syn-hotspot/assets/public/scene.png",
    "examples/syn-hotspot/assets/public/sitemap.png",
    "examples/syn-hotspot/assets/public/victim.png",
    "examples/syn-hotspot/scenario.json",
    "examples/syn-hotspot/variants/4.json",
    "examples/syn-location/assets/private/decisive-photo.png",
    "examples/syn-location/assets/private/ending-alpha.png",
    "examples/syn-location/assets/private/ending-bravo.png",
    "examples/syn-location/assets/private/loc-atrium-detail.png",
    "examples/syn-location/assets/private/loc-lab-detail.png",
    "examples/syn-location/assets/private/plain-photo.png",
    "examples/syn-location/assets/private/pu-hidden-twist.png",
    "examples/syn-location/assets/private/truth.png",
    "examples/syn-location/assets/public/briefing.png",
    "examples/syn-location/assets/public/loc-atrium.png",
    "examples/syn-location/assets/public/loc-garden.png",
    "examples/syn-location/assets/public/loc-lab.png",
    "examples/syn-location/assets/public/portrait-alpha.png",
    "examples/syn-location/assets/public/poster.png",
    "examples/syn-location/assets/public/round-brief.png",
    "examples/syn-location/assets/public/sitemap.png",
    "examples/syn-location/assets/public/victim.png",
    "examples/syn-location/scenario.json",
    "examples/syn-location/variants/4.json",
    "examples/syn-location/variants/5.json",
    "examples/syn-location/variants/6.json",
    "scenario.schema.json",
    "variant.schema.json",
]
# 퍼즐 예제 = 평면도 예제와 같은 파일 + 문제 그림 1장
EXPECTED += [n.replace("examples/syn-hotspot/", "examples/syn-puzzle/") for n in EXPECTED if n.startswith("examples/syn-hotspot/")]
EXPECTED += ["examples/syn-puzzle/assets/private/puzzle-math.png"]
EXPECTED += ["examples/syn-coming-soon/announcement.json", "examples/syn-coming-soon/assets/public/poster.png"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("kit") / "kit.zip"
    names = kit.build(out)
    return out, names


def test_exact_file_list(built):
    out, names = built
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert sorted(z.namelist()) == sorted(EXPECTED)
    assert sorted(names) == sorted(EXPECTED)


def test_build_is_deterministic(tmp_path):
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    kit.build(a)
    kit.build(b)
    assert a.read_bytes() == b.read_bytes()


def test_schemas_in_kit_are_latest_and_match_docs(built):
    out, _ = built
    from app.scenario.models import Scenario, Variant

    with zipfile.ZipFile(out) as z:
        sc, va = json.loads(z.read("scenario.schema.json")), json.loads(z.read("variant.schema.json"))
    assert {k: v for k, v in sc.items() if k not in ("$schema", "title")} == {k: v for k, v in Scenario.model_json_schema(by_alias=True).items() if k != "title"}
    assert {k: v for k, v in va.items() if k not in ("$schema", "title")} == {k: v for k, v in Variant.model_json_schema(by_alias=True).items() if k != "title"}
    assert "mode" in json.dumps(sc) and "endingImages" in json.dumps(va) and "transcript" in json.dumps(va)
    assert sc == json.loads((REPO / "docs" / "scenario.schema.json").read_text(encoding="utf-8"))
    assert va == json.loads((REPO / "docs" / "variant.schema.json").read_text(encoding="utf-8"))


def test_kit_docs_have_phase3_content(built):
    out, _ = built
    with zipfile.ZipFile(out) as z:
        guide = z.read("SCENARIO_GUIDE.md").decode("utf-8")
        reg = z.read("REGISTER_AND_VALIDATE.md").decode("utf-8")
        log = z.read("SCHEMA_CHANGELOG.md").decode("utf-8")
    for needle in ("6.1 조사 방식", "6.2 이미지 규칙", "11.5 제작 가이드", "mode: \"location\"", "분류도 비율도 강제하지 않습니다",
                   "BEGIN:FIELD_REFERENCE", "`detailImage`", "`endingImages`"):
        assert needle in guide, needle
    for needle in ("private_scenarios", "SCENARIO_DIR", "app.scenario.validate", "--info", "커밋하지"):
        assert needle in reg, needle
    assert "h2:ed4b73e5" in log and "c9f5d76d4b58" in log


def test_no_leaks(built):
    out, _ = built
    repo_str = str(REPO)
    with zipfile.ZipFile(out) as z:
        for name in z.namelist():
            low = name.lower()
            assert "private_scenarios" not in low and ".env" not in low and ".git" not in low and not low.startswith("/") and ".." not in low.split("/")
            data = z.read(name)
            assert repo_str.encode() not in data and repo_str.replace("\\", "/").encode() not in data, name
            assert b"C:\\Users" not in data and b"/home/" not in data and b"SERVER_SECRET=" not in data, name
    assert kit.check_entries(kit.build_entries()) == []


def test_only_public_and_synthetic_scenarios(built):
    out, _ = built
    with zipfile.ZipFile(out) as z:
        ids = {n.split("/")[1]: json.loads(z.read(n))["id"] for n in z.namelist() if n.endswith("/scenario.json")}
    assert ids == {"ep00-lost-trophy": "ep00-lost-trophy", "syn-location": "syn-location", "syn-hotspot": "syn-hotspot",
                   "syn-puzzle": "syn-puzzle"}


def test_extracted_examples_validate(built, tmp_path):
    out, _ = built
    with zipfile.ZipFile(out) as z:
        z.extractall(tmp_path)
    ep = load_package(tmp_path / "examples" / "ep00-lost-trophy")
    assert ep.issues == [] and sorted(ep.variants) == [4, 5, 6]
    syn = load_package(tmp_path / "examples" / "syn-location")
    assert syn.ok and sorted(syn.variants) == [4, 5, 6]


def test_check_entries_rejects_bad_content():
    ok = {"a.md": b"hello"}
    assert kit.check_entries(ok) == []
    bad = [
        {"private_scenarios/x.json": b"{}"},
        {"examples/.env": b"A=1"},
        {"notes.md": b"see C:\\Users\\someone\\file"},
        {"notes.md": b"SERVER_SECRET = abc"},
        {"notes.md": b"path /home/someone/x"},
        {"notes.md": b"token ghp_abcdefghijklmnop123"},
        {"examples/real-case/scenario.json": json.dumps({"id": "real-case"}).encode()},
        {"examples/syn-location/scenario.json": json.dumps({"id": "another"}).encode()},
        {"../escape.md": b"x"},
    ]
    for entries in bad:
        assert kit.check_entries(entries), entries


def test_zip_is_gitignored_and_hygiene_ignores_it():
    r = subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", "scenario-authoring-kit.zip"], capture_output=True)
    assert r.returncode == 0


def test_cli_list_and_output(tmp_path):
    r = subprocess.run([sys.executable, str(REPO / "tools" / "build_authoring_kit.py"), "--list"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and r.stdout.split() == sorted(EXPECTED)
    out = tmp_path / "x.zip"
    r = subprocess.run([sys.executable, str(REPO / "tools" / "build_authoring_kit.py"), "--output", str(out)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and out.is_file()
    assert zipfile.ZipFile(io.BytesIO(out.read_bytes())).namelist().count("scenario.schema.json") == 1
