"""변이(mutation) 테스트: 정상 EP.00 을 한 군데씩 망가뜨리면 검증기가 해당 오류 코드를 낸다."""
import pytest

from app.scenario.loader import load_package
from tests.conftest import codes, edit_json

V5 = "variants/5.json"


def ev(d, eid):
    return next(e for e in d["evidence"] if e["id"] == eid)


CASES = [
    ("cast_count", V5, lambda d: d["cast"].pop(), {"CAST_COUNT_MISMATCH", "ROLE_NOT_IN_CAST"}),
    ("cast_dup", V5, lambda d: d["cast"].__setitem__(1, "owner"), {"CAST_DUPLICATE", "ROLE_NOT_IN_CAST"}),
    ("cast_unknown", V5, lambda d: d["cast"].__setitem__(1, "ghost"), {"CAST_UNKNOWN_CHARACTER", "ROLE_MISSING", "ROLE_NOT_IN_CAST"}),
    ("role_missing", V5, lambda d: d["roles"].pop("staff"), {"ROLE_MISSING"}),
    ("role_extra", V5, lambda d: d["roles"].__setitem__("regular", d["roles"]["staff"]), {"ROLE_NOT_IN_CAST"}),
    ("two_culprits", V5, lambda d: d["roles"]["host"].update(isCulprit=True, culpritBrief="x"), {"CULPRIT_COUNT"}),
    ("no_culprit", V5, lambda d: d["roles"]["runnerup"].update(isCulprit=False, culpritBrief=None), {"CULPRIT_COUNT"}),
    ("culprit_mismatch", V5, lambda d: d["solution"].update(culpritId="host"), {"CULPRIT_MISMATCH"}),
    ("culprit_brief_missing", V5, lambda d: d["roles"]["runnerup"].pop("culpritBrief"), {"CULPRIT_BRIEF_MISSING"}),
    ("innocent_brief", V5, lambda d: d["roles"]["owner"].update(culpritBrief="x"), {"CULPRIT_BRIEF_FORBIDDEN"}),
    ("ending_missing", V5, lambda d: d["solution"]["endings"].pop("host"), {"ENDING_MISSING"}),
    ("ending_unknown", V5, lambda d: d["solution"]["endings"].update(ghost="x"), {"ENDING_UNKNOWN_CHARACTER"}),
    ("key_evidence_unknown", V5, lambda d: d["solution"]["keyEvidence"].append({"evidenceId": "nope", "explanation": "x"}), {"KEY_EVIDENCE_UNKNOWN"}),
    ("dup_evidence", V5, lambda d: d["evidence"].append(dict(d["evidence"][0])), {"DUP_EVIDENCE_ID"}),
    ("evidence_unknown_location", V5, lambda d: ev(d, "ev-key-log").update(locationId="moon"), {"EVIDENCE_LOCATION_UNKNOWN"}),
    ("evidence_unknown_round", V5, lambda d: ev(d, "ev-key-log").update(availableRounds=["r-zzz"]), {"EVIDENCE_ROUND_UNKNOWN"}),
    ("evidence_talk_round", V5, lambda d: ev(d, "ev-key-log").update(availableRounds=["r-talk1"]), {"EVIDENCE_ROUND_NOT_INVESTIGATION"}),
    ("evidence_loc_not_in_round", V5, lambda d: ev(d, "ev-scoresheet").update(availableRounds=["r-inv1"]), {"EVIDENCE_LOCATION_NOT_IN_ROUND"}),
    ("mandatory_no_deadline", V5, lambda d: ev(d, "ev-glass-log").pop("mandatoryRevealBy"), {"MANDATORY_REVEAL_MISSING"}),
    ("mandatory_deadline_after_final", V5, lambda d: ev(d, "ev-glass-log").update(mandatoryRevealBy="r-vote"), {"MANDATORY_REVEAL_AFTER_FINAL_DISCUSSION"}),
    ("mandatory_unknown_round", V5, lambda d: ev(d, "ev-glass-log").update(mandatoryRevealBy="r-none"), {"MANDATORY_REVEAL_UNKNOWN_ROUND"}),
    ("mandatory_before_available", V5, lambda d: ev(d, "ev-glass-log").update(mandatoryRevealBy="r-intro"), {"MANDATORY_REVEAL_BEFORE_AVAILABLE"}),
    ("deadline_without_mandatory", V5, lambda d: ev(d, "ev-key-log").update(mandatoryRevealBy="r-talk1"), {"MANDATORY_REVEAL_UNEXPECTED"}),
    ("tag_unknown", V5, lambda d: ev(d, "ev-key-log")["tags"].update(pointsTo=["ghost"]), {"TAG_UNKNOWN_CHARACTER"}),
    ("relation_self", V5, lambda d: d["roles"]["owner"]["relations"].append({"to": "owner", "text": "x"}), {"RELATION_SELF"}),
    ("relation_target_not_in_cast", V5, lambda d: d["roles"]["owner"]["relations"].append({"to": "regular", "text": "x"}), {"RELATION_UNKNOWN_TARGET"}),
    ("pu_unknown_round", V5, lambda d: d["roles"]["winner"]["privateUpdates"][0].update(visibleFromRound="r-zzz"), {"PRIVATE_UPDATE_UNKNOWN_ROUND"}),
    ("pu_after_vote", V5, lambda d: d["roles"]["winner"]["privateUpdates"][0].update(visibleFromRound="r-vote"), {"PRIVATE_UPDATE_AFTER_VOTE"}),
    ("pu_dup_id", V5, lambda d: d["roles"]["winner"]["privateUpdates"].append(dict(d["roles"]["winner"]["privateUpdates"][0])), {"PRIVATE_UPDATE_DUP_ID"}),
    ("solution_unknown_culprit", V5, lambda d: d["solution"].update(culpritId="ghost"), {"CULPRIT_MISMATCH", "SOLUTION_CULPRIT_UNKNOWN"}),
    # 패치 관련
    ("patch_unknown_field", V5, lambda d: d.update(roundPatches={"r-talk1": {"title": "x"}}), {"SCHEMA"}),
    ("patch_id_field", V5, lambda d: d.update(roundPatches={"r-talk1": {"id": "x"}}), {"SCHEMA"}),
    ("patch_unknown_round", V5, lambda d: d.update(roundPatches={"r-zzz": {"durationSec": 30}}), {"PATCH_UNKNOWN_ROUND"}),
    ("patch_inv_on_talk", V5, lambda d: d.update(roundPatches={"r-talk1": {"investigation": {"charges": 2}}}), {"PATCH_INVESTIGATION_ON_NON_INVESTIGATION"}),
    ("patch_unknown_character", V5, lambda d: d.update(characterPatches={"ghost": {"job": "x"}}), {"PATCH_UNKNOWN_CHARACTER"}),
    ("patch_char_not_in_cast", V5, lambda d: d.update(characterPatches={"regular": {"job": "x"}}), {"PATCH_CHARACTER_NOT_IN_CAST"}),
    ("patch_bad_location", V5, lambda d: d.update(roundPatches={"r-inv1": {"investigation": {"locations": ["moon"]}}}), {"ROUND_LOCATION_UNKNOWN", "EVIDENCE_LOCATION_NOT_IN_ROUND"}),
    ("extra_field", V5, lambda d: d.update(surprise=1), {"SCHEMA"}),
    ("audio_type_rejected", V5, lambda d: d["evidence"].append({"id": "ev-a", "type": "audio", "title": "t", "teaser": "t", "locationId": "lane", "availableRounds": ["r-inv2"], "content": {}}), {"SCHEMA"}),
    ("players_filename", V5, lambda d: d.update(players=4), {"VARIANT_PLAYERS_MISMATCH"}),
    # 공개 정의 쪽
    ("no_vote", "scenario.json", lambda d: d["rounds"].pop(), {"ROUND_VOTE_COUNT"}),
    ("vote_not_last", "scenario.json", lambda d: d["rounds"].insert(3, d["rounds"][-1]), {"ROUND_VOTE_NOT_LAST", "ROUND_VOTE_COUNT", "DUP_ROUND_ID"}),
    ("vote_all_ready", "scenario.json", lambda d: d["rounds"][-1].update(advance={"mode": "all_ready"}), {"ROUND_VOTE_ADVANCE"}),
    ("inv_without_block", "scenario.json", lambda d: d["rounds"][3].pop("investigation"), {"ROUND_INVESTIGATION_REQUIRED"}),
    ("talk_with_block", "scenario.json", lambda d: d["rounds"][4].update(investigation={"charges": 1, "locations": ["lane"]}), {"ROUND_INVESTIGATION_FORBIDDEN"}),
    ("dup_round", "scenario.json", lambda d: d["rounds"][1].update(id="r-read"), {"DUP_ROUND_ID"}),
    ("dup_location", "scenario.json", lambda d: d["locations"][1].update(id="lane"), {"DUP_LOCATION_ID", "ROUND_LOCATION_UNKNOWN"}),
    ("dup_character", "scenario.json", lambda d: d["characters"][1].update(id="owner"), {"DUP_CHARACTER_ID"}),
    ("round_location_unknown", "scenario.json", lambda d: d["rounds"][3]["investigation"].update(locations=["moon"]), {"ROUND_LOCATION_UNKNOWN"}),
    ("bad_id", "scenario.json", lambda d: d.update(id="Bad ID!"), {"SCHEMA"}),
    ("bad_players", "scenario.json", lambda d: d.update(supportedPlayers=[3, 4]), {"SUPPORTED_PLAYERS_INVALID", "VARIANT_FILE_MISSING", "SCHEMA"}),
    ("variant_file_missing", "scenario.json", lambda d: d["supportedPlayers"].append(7), {"SUPPORTED_PLAYERS_INVALID"}),
    ("schema_version", "scenario.json", lambda d: d.update(schemaVersion=2), {"SCHEMA"}),
]


@pytest.mark.parametrize("name,rel,fn,expected", CASES, ids=[c[0] for c in CASES])
def test_mutation_detected(ep00_dir, name, rel, fn, expected):
    edit_json(ep00_dir, rel, fn)
    got = codes(load_package(ep00_dir))
    # 기대한 코드가 나와야 하고, 엉뚱한 원인의 오류는 섞이지 않아야 한다
    assert got and got <= expected, f"{name}: 허용 {expected}, 실제 {got}"


def test_variant_file_missing(ep00_dir):
    (ep00_dir / "variants" / "6.json").unlink()
    assert "VARIANT_FILE_MISSING" in codes(load_package(ep00_dir))


def test_variant_not_supported(ep00_dir):
    edit_json(ep00_dir, "scenario.json", lambda d: d.update(supportedPlayers=[4, 5]))
    assert "VARIANT_NOT_SUPPORTED" in codes(load_package(ep00_dir))


def test_variant_bad_filename(ep00_dir):
    (ep00_dir / "variants" / "five.json").write_text("{}", encoding="utf-8")
    assert "VARIANT_FILE_NAME" in codes(load_package(ep00_dir))


def test_invalid_json(ep00_dir):
    (ep00_dir / "variants" / "4.json").write_text("{ not json", encoding="utf-8")
    assert "JSON_INVALID" in codes(load_package(ep00_dir))


def test_missing_scenario_file(tmp_path):
    (tmp_path / "x").mkdir()
    assert "FILE_MISSING" in codes(load_package(tmp_path / "x"))


def test_error_messages_do_not_echo_values(ep00_dir):
    secret = "SENTINEL-SECRET-VALUE-123"
    edit_json(ep00_dir, "variants/5.json", lambda d: d["roles"]["owner"].update(isCulprit=secret))
    pkg = load_package(ep00_dir)
    assert pkg.issues and all(secret not in i.format() for i in pkg.issues)


def test_lint_warnings_not_errors(ep00_dir):
    edit_json(ep00_dir, "variants/5.json", lambda d: [e.setdefault("tags", {}).update(pointsTo=[]) for e in d["evidence"]])
    pkg = load_package(ep00_dir)
    assert not codes(pkg)
    assert any(i.code == "LINT_NO_CULPRIT_EVIDENCE" for i in pkg.issues)
