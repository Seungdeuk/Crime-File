"""시나리오 해시 정책 (DESIGN §21.3): 기본값 생략 정규 JSON + `h2:` 접두사."""
import hashlib
import json

import pytest

from app.scenario import models as m
from app.scenario.loader import load_package
from app.scenario.resolve import HASH_PREFIX, compute_hash
from tests.conftest import EP00, edit_json

# EP.00 의 해시 (구 방식 64자 hex → 신 방식 h2:). EP.00 은 동결이므로 값이 바뀌면 해시 정책이 깨진 것이다.
EP00_OLD = {
    4: "c9f5d76d4b58b54818ef7e290accfddaa8a4064a742fd8b9f2f55cb1e51e0274",
    5: "4b4ff9e1ae810f54a2f20b37778cd3cd782e4d9237cd05eac827791d7f89b8b9",
    6: "9dccc48ccc9e8ddd97e6eaf1efdbcdb982a44f56f453274522200b4d2a629a7b",
}
EP00_NEW = {
    4: "h2:ed4b73e5dd84ba91b802df699f339ff38a76cce43adc6780e50274f1f72ff5c8",
    5: "h2:9747969717f99313e4f8e903fb6487f541ba92a6c5df77a631b0ab7ef9b8ac6f",
    6: "h2:1a7168b6b9fbf1ee7f730ba2f5e31e065543ffc90e5d27a7b0d3ccf0bee9180e",
}

# "기존 필드의 기본값은 바꾸지 않는다" 규칙을 고정하는 스냅숏. 기본값을 바꾸면 해시가 변경을 못 잡으므로
# 바꾸지 말고 새 필드를 추가해야 한다. 새 필드를 추가하면 여기에도 행을 추가한다 (기존 행 수정 금지).
KNOWN_DEFAULTS = [
    (m.Options, "revealVoters", True), (m.Options, "revoteDiscussionSec", 90), (m.Options, "revoteSec", 60), (m.Options, "revealStepSec", 5),
    (m.Location, "image", None), (m.Location, "detailImage", None),
    (m.Character, "portrait", None),
    (m.Advance, "mode", m.AdvanceMode.timer),
    (m.Investigation, "mode", m.InvestigationMode.evidence),
    (m.Investigation, "charges", None),  # location 모드에서 생략하면 검증 후 2 가 된다 (evidence 모드는 필수)
    (m.Round, "image", None), (m.Round, "investigation", None),
    (m.Scenario, "props", []), (m.Scenario, "poster", None), (m.Scenario, "victimPortrait", None), (m.Scenario, "briefingImage", None),
    (m.Scenario, "siteMap", None), (m.Scenario, "imageAlt", {}),
    (m.Relation, "public", False), (m.Role, "relations", []), (m.Role, "knownFacts", []), (m.Role, "secrets", []),
    (m.Role, "firstLine", None), (m.Role, "actionGuide", None),
    (m.Role, "publicAlibi", None), (m.Role, "culpritTip", None),
    (m.Role, "actingNotes", ""), (m.Role, "culpritBrief", None), (m.Role, "privateUpdates", []),
    (m.PrivateUpdate, "image", None),
    (m.EvidenceTags, "pointsTo", []), (m.EvidenceTags, "kind", None),
    (m.TextEvidence, "mandatory", False), (m.TextEvidence, "mandatoryRevealBy", None),
    (m.ImageContent, "interaction", None), (m.ImageContent, "assemblyHint", None),
    (m.ImageContent, "listenOnly", None), (m.ImageContent, "audio", None),
    (m.ImageContent, "audioCaption", None),
    (m.ImageContent, "transcript", None), (m.ChatMessage, "time", None),
    (m.Solution, "truthImage", None), (m.Solution, "endingImages", {}),
    (m.Variant, "characterPatches", {}), (m.Variant, "roundPatches", {}), (m.Variant, "imageAlt", {}),
    (m.ResolvedVariant, "victimPortrait", None), (m.ResolvedVariant, "briefingImage", None), (m.ResolvedVariant, "siteMap", None),
    (m.ResolvedVariant, "imageAlt", {}),
    # Phase 6 선택 필드
    (m.Options, "revealAllEvidenceAfterGame", False), (m.CaseRecord, "visibleFromRound", None),
    (m.Scenario, "caseRecords", []), (m.Variant, "caseRecords", []), (m.ResolvedVariant, "caseRecords", []),
    (m.Solution, "evidenceNotes", {}), (m.Solution, "characterReveals", {}),
    (m.EvidenceNote, "links", []), (m.EvidenceNote, "category", None),
    (m.CharacterReveal, "secrets", []), (m.CharacterReveal, "relationships", []), (m.CharacterReveal, "motive", None),
    (m.CharacterReveal, "notes", []),
    # Phase 7 선택 필드
    (m.Role, "summary", []), (m.Role, "timeline", []), (m.Role, "heard", []), (m.Role, "guesses", []), (m.Role, "unknowns", []),
    (m.Role, "answerGuide", ""), (m.Role, "fullScript", []), (m.RoleTimelineEntry, "place", None),
    (m.TextEvidence, "presentation", None),
    # Phase 8 선택 필드 (평면도·오브젝트 수사)
    (m.Location, "mapArea", None), (m.Location, "hotspots", []), (m.Investigation, "objectsPerLocation", None),
    (m.Hotspot, "note", None), (m.Hotspot, "zoomImage", None), (m.TextEvidence, "hotspotId", None),
    # Phase 11 선택 필드 (에피소드 목록·관계도·행적)
    (m.Scenario, "version", None), (m.Scenario, "victim", None), (m.Character, "victimTie", None), (m.Relation, "label", None),
    (m.RoleTimelineEntry, "met", []), (m.Victim, "intro", None), (m.ResolvedVariant, "victim", None),
]


@pytest.mark.parametrize("model,field,expected", KNOWN_DEFAULTS, ids=lambda v: getattr(v, "__name__", None) or repr(v))
def test_known_defaults_never_change(model, field, expected):
    assert model.model_fields[field].get_default(call_default_factory=True) == expected


def test_default_factory_models_pinned():
    assert m.Round.model_fields["advance"].get_default(call_default_factory=True) == m.Advance()
    assert m.Scenario.model_fields["options"].get_default(call_default_factory=True) == m.Options()
    assert m.TextEvidence.model_fields["tags"].get_default(call_default_factory=True) == m.EvidenceTags()


def test_every_model_default_is_pinned_or_new():
    """스키마의 모든 기본값 필드가 위 스냅숏에 있어야 한다 → 새 선택 필드를 추가하면 이 테스트가 알려 준다."""
    pinned = {(mod.__name__, f) for mod, f, _ in KNOWN_DEFAULTS}
    for mod in (m.Options, m.Location, m.Character, m.Advance, m.Investigation, m.Round, m.Scenario, m.Relation, m.Role,
                m.PrivateUpdate, m.EvidenceTags, m.ImageContent, m.ChatMessage, m.Solution, m.Variant,
                m.CaseRecord, m.EvidenceNote, m.CharacterReveal,
                m.RoleTimelineEntry, m.Hotspot, m.Victim):
        for name, f in mod.model_fields.items():
            if not f.is_required() and f.default_factory is None:
                assert (mod.__name__, name) in pinned, f"{mod.__name__}.{name} 의 기본값을 KNOWN_DEFAULTS 에 추가하세요"


def test_ep00_hash_old_vs_new_pinned(pkg_ep00):
    new = {n: rv.hash for n, rv in pkg_ep00.variants.items()}
    assert new == EP00_NEW
    for n in (4, 5, 6):
        assert new[n].startswith(HASH_PREFIX) and EP00_OLD[n] not in new[n]
        assert len(new[n]) == len(HASH_PREFIX) + 64


def test_hash_matches_documented_formula(pkg_ep00):
    rv = pkg_ep00.variants[4]
    data = rv.model_dump(mode="json", by_alias=True, exclude={"hash"}, exclude_defaults=True)
    canon = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert rv.hash == "h2:" + hashlib.sha256(canon.encode("utf-8")).hexdigest()
    assert compute_hash(rv) == rv.hash


def test_hash_excludes_hash_field_and_defaults(pkg_ep00):
    rv = pkg_ep00.variants[4]
    data = rv.model_dump(mode="json", by_alias=True, exclude={"hash"}, exclude_defaults=True)
    assert "hash" not in data
    # 기본값(None/빈 값)인 신규 필드는 직렬화에 없다
    for key in ("victimPortrait", "briefingImage", "siteMap", "imageAlt"):
        assert key not in data
    assert "mode" not in data["rounds"][3]["investigation"]


def test_explicit_defaults_do_not_change_hash(ep00_dir):
    """필드를 기본값과 같은 값으로 명시해도 해시는 같다 (미사용 선택 필드 추가 = 해시 불변)."""
    def add_defaults_scenario(d):
        d["imageAlt"] = {}
        d["options"]["revealVoters"] = True
        for r in d["rounds"]:
            r["advance"] = {"mode": r.get("advance", {}).get("mode", "timer")}
            if r.get("investigation"):
                r["investigation"]["mode"] = "evidence"
        d["locations"][0]["image"] = None
        d["locations"][0]["detailImage"] = None
        d["victimPortrait"] = None
        d["siteMap"] = None

    def add_defaults_variant(d):
        d["imageAlt"] = {}
        d["solution"]["endingImages"] = {}
        d["solution"]["truthImage"] = None
        for e in d["evidence"]:
            e["tags"] = {**e.get("tags", {}), "kind": None}
            if e["type"] == "image":
                e["content"]["transcript"] = None
        for role in d["roles"].values():
            role["privateUpdates"] = role.get("privateUpdates", [])

    edit_json(ep00_dir, "scenario.json", add_defaults_scenario)
    for n in (4, 5, 6):
        edit_json(ep00_dir, f"variants/{n}.json", add_defaults_variant)
    pkg = load_package(ep00_dir)
    assert pkg.issues == []
    assert {n: rv.hash for n, rv in pkg.variants.items()} == EP00_NEW


def test_content_change_changes_hash(ep00_dir):
    base = load_package(ep00_dir).variants[5].hash

    def change(rel, fn):
        edit_json(ep00_dir, rel, fn)
        return load_package(ep00_dir).variants[5].hash

    h1 = change("variants/5.json", lambda d: d["solution"].__setitem__("motive", d["solution"]["motive"] + "!"))
    assert h1 != base
    h2 = change("scenario.json", lambda d: d["rounds"][3].__setitem__("durationSec", d["rounds"][3]["durationSec"] + 1))
    assert h2 != h1
    h3 = change("scenario.json", lambda d: d["rounds"][3]["investigation"].__setitem__("mode", "location"))
    assert h3 != h2  # 기본값이 아닌 값은 해시에 반영된다
    h4 = change("variants/5.json", lambda d: d.__setitem__("imageAlt", {"private/ep00-photo.png": "alt"}))
    assert h4 != h3  # 대체 텍스트도 내용이다


def test_image_path_in_hash_but_not_bytes(ep00_dir):
    base = load_package(ep00_dir).variants[4].hash
    # 같은 경로의 파일 바이트가 바뀌어도 해시는 같다 (DESIGN §21.3)
    p = ep00_dir / "assets/private/ep00-photo.png"
    p.write_bytes(p.read_bytes() + b"x")
    assert load_package(ep00_dir, check_asset_files=False).variants[4].hash == base


def test_hash_stable_across_loads_and_distinct_per_variant():
    a, b = load_package(EP00), load_package(EP00)
    assert {n: v.hash for n, v in a.variants.items()} == {n: v.hash for n, v in b.variants.items()}
    assert len({v.hash for v in a.variants.values()}) == 3
