"""합성 location 시나리오(syn-location) 픽스처의 구조와 검증기 통과를 고정한다."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app.scenario.loader import load_package
from app.scenario.models import InvestigationMode, RoundType
from tests.fixtures import syn
from tests.fixtures.syn import SYN_DIR

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pkg():
    return load_package(SYN_DIR)


def test_validates_without_errors(pkg):
    assert pkg.ok and pkg.errors == []
    assert sorted(pkg.variants) == [4, 5, 6]


def test_cli_passes_and_prints_no_body():
    r = subprocess.run([sys.executable, "-m", "app.scenario.validate", str(SYN_DIR)], cwd=BACKEND, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SENTINEL_" not in r.stdout + r.stderr  # 본문은 출력하지 않는다


def test_only_expected_warnings(pkg):
    """정답을 암시하는 ID·파일명은 의도적이므로 LINT_ID_HINT 경고만 있어야 한다."""
    assert {w.code for w in pkg.warnings} == {"LINT_ID_HINT"}
    assert {i.code for i in pkg.infos} == {"IMAGE_NO_TRANSCRIPT", "LINT_MULTI_ROUND_EVIDENCE"}


def test_location_mode_rounds(pkg):
    rounds = pkg.scenario.rounds
    inv = [r for r in rounds if r.type == RoundType.investigation]
    assert len(inv) >= 2
    for r in inv:
        assert r.investigation.mode == InvestigationMode.location and r.investigation.charges == 2
    modes = {r.advance.mode.value for r in rounds}
    assert modes == {"timer", "all_ready"}
    assert all(r.durationSec <= 30 for r in rounds)


@pytest.mark.parametrize("n", [4, 5, 6])
def test_one_culprit_per_variant_and_whole_cast_endings(pkg, n):
    rv = pkg.variants[n]
    assert [c.id for c in rv.characters if c.role.isCulprit] == [syn.CULPRITS[n]] == [rv.solution.culpritId]
    assert set(rv.solution.endings) == set(rv.cast)
    assert len(rv.cast) == n


def test_culprits_differ_across_variants():
    assert len(set(syn.CULPRITS.values())) == 3


@pytest.mark.parametrize("n", [4, 5, 6])
def test_evidence_layout(pkg, n):
    rv = pkg.variants[n]
    by_loc: dict[str, list] = {}
    for e in rv.evidence:
        by_loc.setdefault(e.locationId, []).append(e)
    assert len(by_loc) >= 4
    assert len({len(v) for v in by_loc.values()}) >= 3  # 장소마다 증거 수가 다르다
    # 한 장소에 3개 이상, 서로 다른 종류 (text/chat/record/image)
    assert any(len({e.type for e in v}) >= 4 for v in by_loc.values())
    # 같은 장소에 라운드별로 다른 증거 (availableRounds 가 다름)
    assert any(len({tuple(e.availableRounds) for e in v}) >= 2 for v in by_loc.values())
    # kind 가 여러 가지
    assert {e.tags.kind.value for e in rv.evidence} == {"decisive", "connective", "alibi", "red_herring", "macguffin", "narrative"}
    assert [e.id for e in rv.evidence if e.id == "ev-smoking-gun"] == ["ev-smoking-gun"]
    assert tuple(e.id for e in rv.evidence) == syn.EVIDENCE_IDS


@pytest.mark.parametrize("n", [4, 5, 6])
def test_mandatory_before_final_discussion(pkg, n):
    rv = pkg.variants[n]
    ids = [r.id for r in rv.rounds]
    mand = {e.id: e.mandatoryRevealBy for e in rv.evidence if e.mandatory}
    assert mand == {"ev-vault-receipt": "r-talk1", "ev-smoking-gun": "r-inv2"}
    assert all(ids.index(b) < ids.index("r-talk2") for b in mand.values())


@pytest.mark.parametrize("n", [4, 5, 6])
def test_private_updates(pkg, n):
    rv = pkg.variants[n]
    ups = {c.id: c.role.privateUpdates for c in rv.characters if c.role.privateUpdates}
    assert "alpha" in ups and any(u.image for u in ups["alpha"])
    assert rv.solution.culpritId in ups
    assert len(ups) >= 3


def test_all_image_fields_populated(pkg):
    sc = pkg.scenario
    assert sc.poster and sc.victimPortrait and sc.briefingImage and sc.siteMap and sc.imageAlt
    assert any(loc.image for loc in sc.locations) and any(loc.detailImage for loc in sc.locations)
    assert any(r.image for r in sc.rounds)
    assert any(c.portrait for c in sc.characters)
    for n, rv in pkg.variants.items():
        assert rv.victimPortrait == sc.victimPortrait and rv.briefingImage == sc.briefingImage and rv.siteMap == sc.siteMap
        assert rv.solution.truthImage and rv.solution.endingImages
        assert any(u.image for c in rv.characters for u in c.role.privateUpdates)
        assert any(e.type == "image" and e.content.transcript for e in rv.evidence)
        # scenario.json alt + 이 인원판 alt 가 합쳐진다
        assert set(sc.imageAlt) <= set(rv.imageAlt) and "private/decisive-photo.png" in rv.imageAlt


def test_assets_exist_and_are_tiny_synthetic_pngs():
    files = sorted((SYN_DIR / "assets").rglob("*.png"))
    assert len(files) >= 10
    for f in files:
        data = f.read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) < 2000
        marker = b"SENTINEL_IMG_" if f.parent.name == "private" else b"PUBLICMARK_IMG_"
        assert marker in data


def test_sentinels_documented_and_unique_per_variant():
    doc = (SYN_DIR / "SENTINELS.md").read_text(encoding="utf-8")
    assert "합성" in doc and "ev-smoking-gun" in doc and "decisive-photo.png" in doc
    for prefix in {re.match(r"SENTINEL_([A-Z]+)_", s).group(1) for s in syn.collect_sentinels()}:
        assert f"SENTINEL_{prefix}" in doc, prefix  # 모든 센티널 종류가 문서에 있다
    v4, v5, v6 = (syn.collect_sentinels(variant=n) for n in (4, 5, 6))
    assert not (v4 & v5) and not (v5 & v6)
    assert len(v5) > 60


def test_sentinels_not_in_public_fields(pkg):
    """scenario.json 공통 정의에는 비밀 센티널이 없다 (공개 정보만)."""
    assert syn.SECRET_PATTERN.findall((SYN_DIR / "scenario.json").read_text(encoding="utf-8")) == []
    assert syn.PUBLIC_PATTERN.findall((SYN_DIR / "scenario.json").read_text(encoding="utf-8"))


def test_fixture_contains_no_real_content_markers():
    for f in SYN_DIR.rglob("*.json"):
        text = f.read_text(encoding="utf-8")
        assert "private_scenarios" not in text and "SERVER_SECRET" not in text
