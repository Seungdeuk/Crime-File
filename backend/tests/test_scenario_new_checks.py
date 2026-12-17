"""Phase 3 에서 추가된 검증(이미지 폴더 규칙·imageAlt·location 모드 경고·린트·병합)과 mode 없는 기존 시나리오 불변."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.scenario.loader import load_package
from tests.conftest import EP00, codes, edit_json
from tests.fixtures.syn import copy_syn

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def syn(tmp_path):
    return copy_syn(tmp_path)


def err(pkg):
    return [i for i in pkg.issues if i.level == "error"]


def warn_codes(pkg):
    return {i.code for i in pkg.issues if i.level == "warning"}


def info_codes(pkg):
    return {i.code for i in pkg.infos}


def sc(d, fn):
    edit_json(d, "scenario.json", fn)


def var(d, fn, n=5):
    edit_json(d, f"variants/{n}.json", fn)


def test_baseline(syn):
    pkg = load_package(syn)
    assert pkg.ok


# ── 폴더 규칙 / 정규형 / 존재: scenario.json ──
@pytest.mark.parametrize("field,bad,code", [
    ("victimPortrait", "private/loc-atrium-detail.png", "ASSET_WRONG_FOLDER"),
    ("briefingImage", "private/truth.png", "ASSET_WRONG_FOLDER"),
    ("siteMap", "private/truth.png", "ASSET_WRONG_FOLDER"),
    ("victimPortrait", "public/nope.png", "ASSET_MISSING"),
    ("briefingImage", "public/nope.png", "ASSET_MISSING"),
    ("siteMap", "public/../private/truth.png", "ASSET_PATH_ESCAPE"),
    ("siteMap", "/public/sitemap.png", "ASSET_PATH_INVALID"),
    ("victimPortrait", "public\\victim.png", "ASSET_PATH_INVALID"),
    ("briefingImage", "public//briefing.png", "ASSET_PATH_INVALID"),
    ("poster", "sitemap.png", "ASSET_WRONG_FOLDER"),
])
def test_scenario_level_image_paths(syn, field, bad, code):
    sc(syn, lambda d: d.__setitem__(field, bad))
    assert code in codes(load_package(syn))


def test_case_mismatch_rejected(syn):
    sc(syn, lambda d: d.__setitem__("victimPortrait", "public/Victim.png"))
    assert codes(load_package(syn)) & {"ASSET_PATH_INVALID", "ASSET_MISSING"}  # Windows: 대소문자, Linux: 없음


@pytest.mark.parametrize("edit,code", [
    (lambda d: d["locations"][0].__setitem__("image", "private/loc-atrium-detail.png"), "ASSET_WRONG_FOLDER"),
    (lambda d: d["locations"][0].__setitem__("detailImage", "public/loc-atrium.png"), "ASSET_WRONG_FOLDER"),
    (lambda d: d["locations"][0].__setitem__("image", "public/missing.png"), "ASSET_MISSING"),
    (lambda d: d["locations"][0].__setitem__("detailImage", "private/missing.png"), "ASSET_MISSING"),
    (lambda d: d["rounds"][1].__setitem__("image", "private/truth.png"), "ASSET_WRONG_FOLDER"),
    (lambda d: d["rounds"][1].__setitem__("image", "public/missing.png"), "ASSET_MISSING"),
])
def test_location_and_round_images(syn, edit, code):
    sc(syn, edit)
    assert code in codes(load_package(syn))


# ── Variant 쪽 새 이미지 경로 ──
def _pu_image(d, v):
    d["roles"]["alpha"]["privateUpdates"][0]["image"] = v


@pytest.mark.parametrize("edit,code", [
    (lambda d: _pu_image(d, "public/victim.png"), "ASSET_WRONG_FOLDER"),
    (lambda d: _pu_image(d, "private/missing.png"), "ASSET_MISSING"),
    (lambda d: _pu_image(d, "private/../public/victim.png"), "ASSET_PATH_ESCAPE"),
    (lambda d: d["solution"].__setitem__("truthImage", "public/victim.png"), "ASSET_WRONG_FOLDER"),
    (lambda d: d["solution"].__setitem__("truthImage", "private/missing.png"), "ASSET_MISSING"),
    (lambda d: d["solution"]["endingImages"].__setitem__("alpha", "public/victim.png"), "ASSET_WRONG_FOLDER"),
    (lambda d: d["solution"]["endingImages"].__setitem__("alpha", "private/missing.png"), "ASSET_MISSING"),
])
def test_variant_image_paths(syn, edit, code):
    var(syn, edit)
    assert code in codes(load_package(syn))


def test_ending_image_key_must_be_in_cast(syn):
    var(syn, lambda d: d["solution"]["endingImages"].__setitem__("echo", "private/truth.png"), n=4)  # 4인판 cast 에 echo 없음
    assert "ENDING_IMAGE_UNKNOWN_CHARACTER" in codes(load_package(syn))


def test_private_update_image_errors_use_role_in_path(syn):
    var(syn, lambda d: _pu_image(d, "private/missing.png"))
    bad = [i for i in err(load_package(syn)) if i.code == "ASSET_MISSING"]
    assert bad and "roles.alpha.privateUpdates(pu-hidden-twist).image" in bad[0].path


def test_no_assets_flag_still_checks_folder_rules(syn):
    sc(syn, lambda d: d.__setitem__("siteMap", "private/truth.png"))
    pkg = load_package(syn, check_asset_files=False)
    assert "ASSET_WRONG_FOLDER" in codes(pkg)
    sc(syn, lambda d: d.__setitem__("siteMap", "public/missing.png"))
    assert "ASSET_MISSING" not in codes(load_package(syn, check_asset_files=False))


# ── imageAlt ──
def test_scenario_alt_key_must_be_declared_in_scenario(syn):
    sc(syn, lambda d: d["imageAlt"].__setitem__("public/not-declared.png", "x"))
    assert "IMAGE_ALT_UNKNOWN_PATH" in codes(load_package(syn))


def test_scenario_alt_key_for_variant_image_is_rejected(syn):
    sc(syn, lambda d: d["imageAlt"].__setitem__("private/decisive-photo.png", "x"))  # 이 이미지는 variants 에 선언됨
    assert "IMAGE_ALT_UNKNOWN_PATH" in codes(load_package(syn))


def test_variant_alt_key_must_be_declared_in_variant(syn):
    var(syn, lambda d: d["imageAlt"].__setitem__("public/poster.png", "x"))  # scenario.json 에 선언됨
    assert "IMAGE_ALT_UNKNOWN_PATH" in codes(load_package(syn))
    var(syn, lambda d: d["imageAlt"].__setitem__("private/never-declared.png", "x"))
    assert "IMAGE_ALT_UNKNOWN_PATH" in codes(load_package(syn))


def test_alt_key_is_case_exact(syn):
    var(syn, lambda d: d["imageAlt"].__setitem__("private/Truth.png", "x"))
    assert "IMAGE_ALT_UNKNOWN_PATH" in codes(load_package(syn))


def test_alt_error_does_not_leak_key_or_text(syn):
    sc(syn, lambda d: d["imageAlt"].__setitem__("public/zzz-secret-name.png", "ALT_BODY_TEXT"))
    msgs = " ".join(i.format() for i in err(load_package(syn)))
    assert "zzz-secret-name" not in msgs and "ALT_BODY_TEXT" not in msgs


def test_missing_alt_is_info_only(syn):
    sc(syn, lambda d: d["imageAlt"].pop("public/victim.png"))
    var(syn, lambda d: d["imageAlt"].pop("private/truth.png"))
    pkg = load_package(syn)
    assert pkg.ok and "IMAGE_NO_ALT" in info_codes(pkg)
    assert "IMAGE_NO_ALT" not in {i.code for i in pkg.issues}
    labels = [i.path for i in pkg.infos if i.code == "IMAGE_NO_ALT"]
    assert any(p.endswith("scenario.json:victimPortrait") for p in labels) and any("solution.truthImage" in p for p in labels)


def test_missing_transcript_is_info_only(syn):
    var(syn, lambda d: [e["content"].pop("transcript", None) for e in d["evidence"] if e["type"] == "image"])
    pkg = load_package(syn)
    assert pkg.ok
    paths = [i.path for i in pkg.infos if i.code == "IMAGE_NO_TRANSCRIPT" and i.path.startswith("variants/5.json")]
    assert len(paths) == 2 and any("ev-smoking-gun" in p for p in paths)


# ── location 모드 경고 ──
def test_charges_exceed_locations_warns(syn):
    sc(syn, lambda d: d["rounds"][3]["investigation"].__setitem__("charges", 5))  # r-inv1 장소 4개
    pkg = load_package(syn)
    assert pkg.ok and "LOCATION_CHARGES_EXCEED_LOCATIONS" in warn_codes(pkg)


def test_charges_equal_locations_ok(syn):
    sc(syn, lambda d: d["rounds"][3]["investigation"].__setitem__("charges", 4))
    assert "LOCATION_CHARGES_EXCEED_LOCATIONS" not in warn_codes(load_package(syn))


def test_charges_patch_exceed_warns_per_variant(syn):
    var(syn, lambda d: d.setdefault("roundPatches", {}).__setitem__("r-inv1", {"investigation": {"charges": 6}}), n=5)
    pkg = load_package(syn)
    w = [i for i in pkg.issues if i.code == "LOCATION_CHARGES_EXCEED_LOCATIONS"]
    assert pkg.ok and w and all(i.path.startswith("variants/5.json") for i in w)


def test_location_without_round_evidence_warns(syn):
    sc(syn, lambda d: d["rounds"][5]["investigation"]["locations"].append("vault"))  # vault 에는 r-inv2 증거가 없다
    pkg = load_package(syn)
    w = [i for i in pkg.issues if i.code == "LOCATION_NO_EVIDENCE"]
    assert pkg.ok and w
    assert all("vault" in i.message for i in w)


def test_syn_has_no_location_warnings(syn):
    assert not {"LOCATION_NO_EVIDENCE", "LOCATION_CHARGES_EXCEED_LOCATIONS"} & warn_codes(load_package(syn))


def test_mode_absent_means_unchanged_behaviour(syn):
    """mode 가 없는(= evidence) 라운드는 location 전용 경고를 받지 않는다."""
    def strip(d):
        for r in d["rounds"]:
            if r.get("investigation"):
                r["investigation"].pop("mode")
                r["investigation"]["charges"] = 9
                r["investigation"]["locations"] = r["investigation"]["locations"] + ["roof"]
    sc(syn, strip)
    pkg = load_package(syn)
    assert not {"LOCATION_NO_EVIDENCE", "LOCATION_CHARGES_EXCEED_LOCATIONS"} & warn_codes(pkg)
    assert pkg.scenario.rounds[3].investigation.mode.value == "evidence"


def test_location_mode_does_not_relax_existing_errors(syn):
    var(syn, lambda d: d["evidence"][0].__setitem__("availableRounds", ["r-talk1"]))
    assert "EVIDENCE_ROUND_NOT_INVESTIGATION" in codes(load_package(syn))


# ── 린트 ──
def test_kind_partial_info(syn):
    var(syn, lambda d: d["evidence"][0]["tags"].pop("kind"))
    pkg = load_package(syn)
    assert "LINT_KIND_PARTIAL" in info_codes(pkg) and pkg.ok


def test_no_decisive_info(syn):
    def f(d):
        for e in d["evidence"]:
            if e["tags"]["kind"] == "decisive":
                e["tags"]["kind"] = "connective"
    var(syn, f)
    pkg = load_package(syn)
    assert "LINT_NO_DECISIVE" in info_codes(pkg)
    assert "LINT_NO_DECISIVE" not in {i.code for i in pkg.issues}


def test_kind_infos_absent_for_full_tagging(syn):
    pkg = load_package(syn)
    assert not {"LINT_KIND_PARTIAL", "LINT_NO_DECISIVE"} & info_codes(pkg)


def test_mandatory_red_herring_warns(syn):
    def f(d):
        for e in d["evidence"]:
            if e["id"] == "ev-vault-receipt":
                e["tags"]["kind"] = "red_herring"
    var(syn, f)
    pkg = load_package(syn)
    w = [i for i in pkg.issues if i.code == "LINT_MANDATORY_RED_HERRING"]
    assert pkg.ok and len(w) == 1 and w[0].level == "warning"


def test_non_mandatory_red_herring_is_fine(syn):
    assert "LINT_MANDATORY_RED_HERRING" not in warn_codes(load_package(syn))


def test_no_ratio_enforced(syn):
    """kind 비율·개수는 강제하지 않는다: 전부 narrative 여도 오류·경고(린트 외)는 없다."""
    def f(d):
        for e in d["evidence"]:
            e["tags"]["kind"] = "narrative"
    for n in (4, 5, 6):
        var(syn, f, n=n)
    pkg = load_package(syn)
    assert pkg.ok and "LINT_NO_DECISIVE" in info_codes(pkg)


def test_id_hint_warning_and_neutral_names_pass(syn):
    pkg = load_package(syn)
    assert "LINT_ID_HINT" in warn_codes(pkg)

    def neutral(d):
        for e in d["evidence"]:
            if e["id"] == "ev-culprit-hint-report":
                e["id"] = "ev-lab-report"
        for k in d["solution"]["keyEvidence"]:
            if k["evidenceId"] == "ev-culprit-hint-report":
                k["evidenceId"] = "ev-lab-report"
    for n in (4, 5, 6):
        var(syn, neutral, n=n)
    left = [i for i in load_package(syn).issues if i.code == "LINT_ID_HINT"]
    assert all("smoking-gun" in i.path for i in left)  # 남은 것은 ev-smoking-gun / decisive-photo 뿐


def test_no_lint_flag_hides_lint(syn):
    pkg = load_package(syn, lint=False)
    assert not {"LINT_ID_HINT"} & {i.code for i in pkg.issues}
    assert not {"LINT_KIND_PARTIAL", "LINT_NO_DECISIVE"} & info_codes(pkg)


# ── resolve_variant ──
def test_resolve_fills_image_fields_and_merges_alt(syn):
    # 같은 이미지 경로를 두 파일이 모두 선언하면(장소 상세 이미지 = 증거 이미지) Variant 의 alt 가 우선한다
    shared = "private/loc-atrium-detail.png"
    def v(d):
        for e in d["evidence"]:
            if e["id"] == "ev-atrium-photo":
                e["content"]["asset"] = shared
        d["imageAlt"].pop("private/plain-photo.png")
        d["imageAlt"][shared] = "VARIANT ALT"
    var(syn, v)
    pkg = load_package(syn)
    assert pkg.ok
    rv, rv4 = pkg.variants[5], pkg.variants[4]
    assert rv.imageAlt[shared] == "VARIANT ALT"
    assert rv4.imageAlt[shared] == pkg.scenario.imageAlt[shared]
    assert rv.victimPortrait == "public/victim.png" and rv.briefingImage == "public/briefing.png" and rv.siteMap == "public/sitemap.png"
    assert rv.imageAlt["public/poster.png"] == pkg.scenario.imageAlt["public/poster.png"]


def test_variant_dump_has_no_unknown_fields_and_alt_is_str_dict(syn):
    rv = load_package(syn).variants[6]
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in rv.imageAlt.items())
    json.dumps(rv.model_dump(mode="json"))


# ── EP.00 호환: 같은 결과, 해시만 변경 ──
def test_ep00_results_unchanged():
    pkg = load_package(EP00)
    assert pkg.issues == [] and pkg.ok
    assert sorted(pkg.variants) == [4, 5, 6]
    assert not {"LOCATION_NO_EVIDENCE", "LOCATION_CHARGES_EXCEED_LOCATIONS"} & {i.code for i in pkg.infos}
    assert all(i.level == "info" for i in pkg.infos)
    for rv in pkg.variants.values():
        assert rv.victimPortrait is None and rv.siteMap is None and rv.briefingImage is None and rv.imageAlt == {}
        assert all(r.investigation.mode.value == "evidence" for r in rv.rounds if r.investigation)


def test_cli_info_flag_and_json(tmp_path, syn):
    def run(*a):
        return subprocess.run([sys.executable, "-m", "app.scenario.validate", *a], cwd=BACKEND, capture_output=True, text=True, encoding="utf-8")
    plain = run(str(syn))
    assert plain.returncode == 0 and "[정보]" not in plain.stdout and "경고 9개" in plain.stdout
    withinfo = run(str(syn), "--info")
    assert "[정보] IMAGE_NO_TRANSCRIPT" in withinfo.stdout and withinfo.returncode == 0
    js = json.loads(run(str(syn), "--json").stdout)
    assert js["ok"] is True and {i["code"] for i in js["scenarios"][0]["infos"]} == {"IMAGE_NO_TRANSCRIPT", "LINT_MULTI_ROUND_EVIDENCE"}
    assert all(i["level"] != "info" for i in js["scenarios"][0]["issues"])
    ep = run(str(EP00), "--info")
    assert ep.returncode == 0 and "경고 0개" in ep.stdout and "오류 0개" in ep.stdout
