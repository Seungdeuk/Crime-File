"""독립 리뷰·보안 점검에서 나온 지적 사항의 회귀 테스트."""
import os
import sqlite3
import subprocess
import sys

import pytest

from app.db.connection import connect, init_db
from app.engine import machine as m
from app.engine.vote import resolve
from app.scenario.loader import load_package
from tests.conftest import REPO, codes, edit_json

V5 = "variants/5.json"
T0 = 1_000_000


# ── 시나리오 검증기 ──
@pytest.mark.parametrize("field", ["name", "age", "job", "persona", "publicBio"])
def test_character_patch_null_is_error_not_crash(ep00_dir, field):
    edit_json(ep00_dir, V5, lambda d: d.update(characterPatches={"owner": {field: None}}))
    assert "PATCH_FIELD_NULL" in codes(load_package(ep00_dir))


def test_character_patch_portrait_null_allowed(ep00_dir):
    edit_json(ep00_dir, V5, lambda d: d.update(characterPatches={"owner": {"portrait": None}}))
    assert not codes(load_package(ep00_dir))


def test_no_assets_flag_still_enforces_path_rules(ep00_dir):
    def f(d):
        for e in d["evidence"]:
            if e["type"] == "image":
                e["content"]["asset"] = "private/../../x.png"
    edit_json(ep00_dir, V5, f)
    assert codes(load_package(ep00_dir, check_asset_files=False))


@pytest.mark.parametrize("value", ["private//ep00-photo.png", "private/./ep00-photo.png", "private/ep00-photo.png/",
                                   "private/ep00-photo.png.", "private/ep00\x07.png",
                                   "private/EP00-PHOTO.PNG"])
def test_non_canonical_asset_paths_rejected(ep00_dir, value):
    def f(d):
        for e in d["evidence"]:
            if e["type"] == "image":
                e["content"]["asset"] = value
    edit_json(ep00_dir, V5, f)
    assert codes(load_package(ep00_dir))


def test_variant_filename_must_be_canonical_number(ep00_dir):
    (ep00_dir / "variants" / "04.json").write_text((ep00_dir / "variants" / "4.json").read_text(encoding="utf-8"), encoding="utf-8")
    assert "VARIANT_FILE_NAME" in codes(load_package(ep00_dir))


def test_duplicate_checks(ep00_dir):
    def f(d):
        d["solution"]["keyEvidence"].append(dict(d["solution"]["keyEvidence"][0]))
        d["evidence"][0]["availableRounds"].append(d["evidence"][0]["availableRounds"][0])
        rel = d["roles"]["owner"]["relations"]
        rel.append(dict(rel[0]))
    edit_json(ep00_dir, V5, f)
    assert {"DUP_KEY_EVIDENCE", "DUP_AVAILABLE_ROUND", "DUP_RELATION_TARGET"} <= codes(load_package(ep00_dir))


def test_unknown_key_names_not_echoed(ep00_dir):
    edit_json(ep00_dir, V5, lambda d: (d.update(SENTINEL_EXTRA_KEY=1), d["roles"].update(SENTINEL_ROLE_KEY=d["roles"]["owner"])))
    out = " ".join(i.format() for i in load_package(ep00_dir).issues)
    assert "SENTINEL" not in out


def test_culprit_id_value_not_echoed(ep00_dir):
    edit_json(ep00_dir, V5, lambda d: d["solution"].update(culpritId="sentinel-id"))
    assert all("sentinel-id" not in i.format() for i in load_package(ep00_dir).issues)


def test_round_patch_changes_are_applied_exactly(ep00_dir):
    edit_json(ep00_dir, V5, lambda d: d.update(roundPatches={
        "r-inv1": {"durationSec": 77, "mcText": "패치된 안내", "advance": {"mode": "all_ready"},
                   "investigation": {"charges": 4, "locations": ["lane", "counter"]}}}))
    # 장소가 바뀌므로 storage 증거의 availableRounds 는 깨지지만(오류), 병합 값 자체는 확인할 수 있다
    pkg = load_package(ep00_dir)
    assert "EVIDENCE_LOCATION_NOT_IN_ROUND" in codes(pkg)
    from app.scenario.resolve import resolve_variant
    from app.scenario.models import Variant
    import json
    v = Variant.model_validate(json.loads((ep00_dir / V5).read_text(encoding="utf-8")))
    rv, issues = resolve_variant(pkg.scenario, v, V5)
    r = next(x for x in rv.rounds if x.id == "r-inv1")
    assert (r.durationSec, r.mcText, r.advance.mode.value, r.investigation.charges, r.investigation.locations) == \
           (77, "패치된 안내", "all_ready", 4, ["lane", "counter"])
    assert next(x for x in rv.rounds if x.id == "r-talk1").durationSec == 150  # 다른 라운드는 그대로


# ── CLI ──
def _run(*args):
    return subprocess.run([sys.executable, "-m", "app.scenario.validate", *map(str, args)], cwd=REPO / "backend", capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def test_nonexistent_path_exit2(tmp_path):
    assert _run(tmp_path / "typo-folder").returncode == 2


def test_json_output_has_no_absolute_paths(ep00_dir):
    r = _run(ep00_dir, "--json")
    assert str(ep00_dir.parent) not in r.stdout


# ── 상태 머신 ──
@pytest.fixture
def run(rv5):
    return m.start(m.RoomState(), rv5, T0)


def test_advance_blocked_while_paused(rv5, run):
    p = m.pause(run, T0 + 1000)
    with pytest.raises(m.InvalidTransition):
        m.advance(p, rv5, T0 + 2000)
    assert m.resume(p, T0 + 2000).paused is False


def test_close_vote_blocked_while_paused(rv5, run):
    s = run
    while rv5.rounds[s.round_index].id != "r-vote":
        s = m.advance(s, rv5, T0)
    p = m.pause(s, T0)
    with pytest.raises(m.InvalidTransition):
        m.close_vote(p, rv5, resolve({}, rv5.cast, rv5.solution.culpritId, 1), T0)


def test_reveal_due_and_stale_seq(rv5, run):
    s = run
    while rv5.rounds[s.round_index].id != "r-vote":
        s = m.advance(s, rv5, T0)
    cast = rv5.cast
    s = m.close_vote(s, rv5, resolve({c: cast[0] for c in cast[1:]}, cast, rv5.solution.culpritId, 1), T0)
    assert not m.reveal_due(s, s.ends_at - 1) and m.reveal_due(s, s.ends_at)
    with pytest.raises(m.StaleTransition):
        m.advance_reveal(s, rv5, T0, expected_seq=s.phase_seq - 1)


def test_stage2_tie_culprit_wins_through_close_vote(rv5, run):
    s = run
    while rv5.rounds[s.round_index].id != "r-vote":
        s = m.advance(s, rv5, T0)
    cast = rv5.cast
    votes = {cast[0]: cast[1], cast[1]: cast[0], cast[2]: cast[0], cast[3]: cast[1], cast[4]: None}
    s = m.close_vote(s, rv5, resolve(votes, cast, rv5.solution.culpritId, 1), T0)
    s = m.advance(s, rv5, T0)
    cands = list(s.revote_candidates)
    out = resolve({cast[2]: cands[0], cast[3]: cands[1]}, cands, rv5.solution.culpritId, 2)
    s = m.close_vote(s, rv5, out, T0)
    assert s.status == m.Status.RESULT and s.winner == "culprit" and s.accused is None


def test_mandatory_due_last_round_before_vote(rv5):
    from app.engine.rules import mandatory_due
    assert mandatory_due(rv5, len(rv5.rounds) - 2, []) == ["ev-glass-log"]


# ── DB 스키마 ──
@pytest.fixture
def db():
    c = connect()
    init_db(c)
    c.execute("insert into rooms(id, code, scenario_id, scenario_hash, variant, created_at, updated_at) values ('r','ABC123','s','h',5,0,0)")
    return c


def player(db, pid, nick, seat, char=None):
    db.execute("insert into players(id, room_id, token_hash, nickname, seat_no, character_id, joined_at) values (?, 'r', 'h', ?, ?, ?, 0)",
               (pid, nick, seat, char))


@pytest.mark.parametrize("seat", [0, 7, -3, 99])
def test_seat_range(db, seat):
    with pytest.raises(sqlite3.IntegrityError):
        player(db, "p", "n", seat)


def test_player_unique_constraints(db):
    player(db, "p1", "a", 1, "owner")
    for pid, nick, seat, char in (("p2", "a", 2, None), ("p3", "b", 1, None), ("p4", "c", 3, "owner")):
        with pytest.raises(sqlite3.IntegrityError):
            player(db, pid, nick, seat, char)
    player(db, "p5", "d", 4)
    player(db, "p6", "e", 5)  # character_id NULL 은 여러 명 허용


def test_vote_and_investigation_unique(db):
    player(db, "p1", "a", 1)
    db.execute("insert into votes(room_id, vote_round, voter_id, target_character_id, created_at) values ('r',1,'p1','x',0)")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("insert into votes(room_id, vote_round, voter_id, target_character_id, created_at) values ('r',1,'p1','y',0)")
    db.execute("insert into investigations(room_id, player_id, evidence_id, location_id, round_id, created_at) values ('r','p1','e','l','r1',0)")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("insert into investigations(room_id, player_id, evidence_id, location_id, round_id, created_at) values ('r','p1','e','l','r2',0)")


def test_events_seq_unique_and_user_version(db):
    db.execute("insert into events(room_id, seq, type, created_at) values ('r',1,'t',0)")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("insert into events(room_id, seq, type, created_at) values ('r',1,'t',0)")
    assert db.execute("pragma user_version").fetchone()[0] == 3


def test_idempotency_stores_no_response_body(db):
    cols = {r["name"] for r in db.execute("pragma table_info(idempotency)")}
    assert "response_json" not in cols and {"status_code", "fingerprint"} <= cols and "response_hash" not in cols
