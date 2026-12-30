"""퍼즐형 증거 (docs/PUZZLE_CONTRACT.md) — 합성 4인 시나리오(tools/synthetic/hotspot.py --puzzles)로 검사한다."""
import atexit
import copy
import importlib.util
import json
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.scenario import answers
from app.scenario.loader import load_package
from app.services.refs import hotspot_ref, puzzle_ref

from tests.investigation.helpers import make_env, new_game

_spec = importlib.util.spec_from_file_location("synpuz", Path(__file__).resolve().parents[3] / "tools" / "synthetic" / "hotspot.py")
synpuz = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(synpuz)
ROOT = Path(tempfile.mkdtemp(prefix="cf-synpuz-"))
atexit.register(shutil.rmtree, ROOT, ignore_errors=True)
SYN = synpuz.build(ROOT / "syn-puzzle", puzzles=True)
# 풀기 전(그리고 남에게는 항상) 응답에 없어야 하는 문자열
SECRET = ("ZQALTANSWER", "EXPLAINMARK", "REWARDMARK", "ev-safe", "ev-box", "pz-math", "pz-word", "puzzle-math", '"answers"')


@pytest.fixture
def game(tmp_path):
    app, clock = make_env(tmp_path, ROOT, "puz")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-puzzle", SYN, 4)
        g.goto("r-inv1")
        yield g


def spot(g, location, hid):
    return hotspot_ref(g.ctx, g.room_id, location, hid)


def zref(g, pid="pz-math"):
    return puzzle_ref(g.ctx, g.room_id, pid)


def discover(g, p, location="vault", hid="safe"):
    assert g.post(p, "investigate", {"locationId": location}).status_code == 200
    r = g.post(p, "investigate", {"hotspotRef": spot(g, location, hid)})
    assert r.status_code == 200, r.text


def send(g, p, text, pid="pz-math", request_id=None, round_index=None):
    body = {"roundIndex": g.current_round() if round_index is None else round_index, "answer": text}
    return g.post(p, f"puzzles/{zref(g, pid)}/answer", body, request_id)


def hint(g, p, pid="pz-math", request_id=None):
    return g.post(p, f"puzzles/{zref(g, pid)}/hint", {"roundIndex": g.current_round()}, request_id)


def puzzles(g, p):
    return {x["title"]: x for x in g.state(p).get("puzzles", [])}


def mine(g, p):
    return [e["title"] for e in g.state(p)["evidence"]["mine"]]


def code_of(r):
    return r.json()["error"]["code"]


def obj(g, p, location, hid):
    loc = next(x for x in g.state(p)["investigation"]["locations"] if x["id"] == location)
    return next(o for o in loc["detail"]["objects"] if o["ref"] == spot(g, location, hid))


def used_objects(g, p):
    return len(g.q("SELECT 1 FROM hotspot_checks WHERE player_id = ?", p.id))


def assert_clean(g, p, extra=()):
    text = json.dumps(g.state(p), ensure_ascii=False)
    for marker in SECRET + tuple(extra):
        assert marker not in text, marker


# ───────────── 발견 ─────────────

def test_locked_object_is_indistinguishable_until_checked_then_reveals_only_the_question(game):
    p = game.players[0]
    assert game.post(p, "investigate", {"locationId": "vault"}).status_code == 200
    detail = next(x for x in game.state(p)["investigation"]["locations"] if x["id"] == "vault")["detail"]
    assert {frozenset(o) for o in detail["objects"]} == {frozenset({"ref", "label", "x", "y", "w", "h", "checked", "checkedBefore"})}
    assert "puzzles" not in game.state(p)
    assert_clean(game, p, ("HINTMARK", "이상한 덧셈", "6 + 7"))

    assert game.post(p, "investigate", {"hotspotRef": spot(game, "vault", "safe")}).status_code == 200
    z = puzzles(game, p)["이상한 덧셈"]
    assert z["ref"] == zref(game) and (z["solved"], z["canSolve"], z["viewable"]) == (False, True, True)
    assert z["prompt"][-1] == "6 + 7 = ?" and z["input"] == {"type": "digits", "length": 4}
    assert z["hints"] == [] and z["hintsLeft"] == 2 and z["rewardRefs"] == []
    o = obj(game, p, "vault", "safe")
    assert o["puzzleRef"] == z["ref"] and o["result"]["evidenceRefs"] == []
    assert mine(game, p) == [] and used_objects(game, p) == 1
    assert_clean(game, p, ("HINTMARK",))


def test_others_see_nothing_and_cannot_touch_it(game):
    a, b = game.players[:2]
    discover(game, a)
    assert "puzzles" not in game.state(b)
    for r in (send(game, b, "1342"), hint(game, b)):
        assert r.status_code == 404 and code_of(r) == "not_found"
    assert game.get(b, f"assets/puzzle/{zref(game)}").status_code == 404
    assert game.get(a, f"assets/puzzle/{zref(game)}").status_code == 200
    assert send(game, a, "1342").json()["correct"] is True
    assert "puzzles" not in game.state(b) and mine(game, b) == []
    assert_clean(game, b, ("이상한 덧셈",))
    unknown = game.post(a, "puzzles/z0000000000000000/answer", {"roundIndex": game.current_round(), "answer": "1"})
    assert unknown.status_code == 404


# ───────────── 정답·오답 ─────────────

def test_wrong_then_right_grants_reward_once_without_using_investigation(game):
    p = game.players[0]
    discover(game, p)
    r = send(game, p, "0000")
    assert r.status_code == 200 and r.json()["correct"] is False and mine(game, p) == []
    r = send(game, p, " 1342 ")
    assert r.json()["correct"] is True and mine(game, p) == ["Safe letter"]
    z = puzzles(game, p)["이상한 덧셈"]
    assert z["solved"] and not z["canSolve"] and z["rewardRefs"] == [game.ref("ev-safe-letter")]
    assert send(game, p, "9999").json()["correct"] is True  # 이미 푼 퍼즐: 중복 지급 없음
    assert mine(game, p) == ["Safe letter"] and used_objects(game, p) == 1
    assert game.state(p)["investigation"]["chargesLeft"] == 1
    text = json.dumps(game.state(p), ensure_ascii=False)
    assert "ZQALTANSWER" not in text and "EXPLAINMARK" not in text
    assert obj(game, p, "vault", "safe")["result"]["evidenceRefs"] == [game.ref("ev-safe-letter")]
    assert game.share(p, game.ref("ev-safe-letter")).status_code == 200


def test_answer_rules():
    z = load_package(SYN).variants[4].puzzles[1]
    for ok in ("lantern", "  LanTern ", "ＬＡＮＴＥＲＮ", "zqaltanswer"):
        assert answers.matches(z, ok), ok
    for bad in ("lan tern", "lanter", "lanterns", ""):
        assert not answers.matches(z, bad), bad
    assert answers.matches(z.model_copy(update={"ignoreSpaces": True}), "lan tern")


def test_two_players_solve_independently(game):
    a, b = game.players[:2]
    discover(game, a)
    discover(game, b)
    assert send(game, a, "1342").json()["correct"]
    z = puzzles(game, b)["이상한 덧셈"]
    assert not z["solved"] and z["rewardRefs"] == [] and mine(game, b) == []
    assert send(game, b, "1342").json()["correct"] and mine(game, b) == ["Safe letter"]


def test_duplicate_and_concurrent_submissions(game):
    p = game.players[0]
    discover(game, p)
    first = send(game, p, "1111", request_id="00000000-0000-4000-8000-000000000001")
    again = send(game, p, "1111", request_id="00000000-0000-4000-8000-000000000001")
    assert first.json()["correct"] is False and again.json()["duplicate"] is True
    other = send(game, p, "2222", request_id="00000000-0000-4000-8000-000000000001")
    assert other.status_code == 409
    game.pause()
    replay = send(game, p, "1111", request_id="00000000-0000-4000-8000-000000000001")
    assert replay.status_code == 200 and replay.json()["duplicate"] is True
    game.unpause()
    game.goto("r-inv1")
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(lambda _: send(game, p, "1342"), range(4)))
    assert all(r.status_code == 200 and r.json()["correct"] for r in results)
    assert len(game.q("SELECT 1 FROM investigations WHERE player_id = ?", p.id)) == 1


def test_submitted_answers_are_not_stored(game):
    p = game.players[0]
    discover(game, p)
    send(game, p, "ZQTYPEDVALUE")
    with closing(game.ctx.connect()) as c:
        dump = "\n".join(c.iterdump())
    assert "ZQTYPEDVALUE" not in dump
    import hashlib
    plain = json.dumps({"answer": "ZQTYPEDVALUE", "roundIndex": game.current_round()}, sort_keys=True, separators=(",", ":"))
    path = f"/api/rooms/{game.code}/puzzles/{zref(game)}/answer"
    assert hashlib.sha256(f"POST\n{path}\n{plain}".encode()).hexdigest() not in dump


def test_rate_limit_per_player_and_puzzle(game):
    a, b = game.players[:2]
    discover(game, a)
    discover(game, b)
    for _ in range(5):
        assert send(game, a, "0000").status_code == 200
    r = send(game, a, "1342")
    assert r.status_code == 429 and code_of(r) == "rate_limited" and int(r.headers["Retry-After"]) >= 1
    assert puzzles(game, a)["이상한 덧셈"]["retryAfterSec"] >= 1
    assert send(game, b, "0000").status_code == 200  # 남에게 영향 없음
    game.clock.advance(61_000)
    game.goto("r-inv1")
    assert send(game, a, "1342").json()["correct"]


# ───────────── 힌트 ─────────────

def test_hints_open_one_by_one_and_only_for_me(game):
    a, b = game.players[:2]
    discover(game, a)
    discover(game, b)
    rid = "00000000-0000-4000-8000-000000000002"
    assert hint(game, a, request_id=rid).status_code == 200
    assert hint(game, a, request_id=rid).json()["duplicate"] is True
    z = puzzles(game, a)["이상한 덧셈"]
    assert len(z["hints"]) == 1 and "HINTMARK_ONE" in z["hints"][0] and z["hintsLeft"] == 1
    assert "HINTMARK_TWO" not in json.dumps(game.state(a), ensure_ascii=False)
    assert "HINTMARK" not in json.dumps(game.state(b), ensure_ascii=False)
    assert hint(game, a).status_code == 200
    r = hint(game, a)
    assert r.status_code == 409 and code_of(r) == "no_hints"
    assert used_objects(game, a) == 1


# ───────────── 라운드 ─────────────

def test_solve_rounds_discussion_access_pause_and_stale_round(game):
    p, late = game.players[:2]
    discover(game, p)
    discover(game, p, "garden", "box")
    discover(game, late)
    old = game.current_round()

    game.goto("r-talk1")
    both = puzzles(game, p)
    assert (both["이상한 덧셈"]["viewable"], both["이상한 덧셈"]["canSolve"]) == (True, False)
    assert (both["글자 자물쇠"]["viewable"], both["글자 자물쇠"]["canSolve"]) == (True, True)
    r = send(game, p, "1342")
    assert r.status_code == 409 and code_of(r) == "puzzle_closed"
    assert hint(game, p).status_code == 409
    r = send(game, p, "lantern", pid="pz-word", round_index=old)
    assert r.status_code == 409 and code_of(r) == "stale_round"
    game.pause()
    r = send(game, p, "lantern", pid="pz-word")
    assert r.status_code == 409 and code_of(r) == "paused"
    assert puzzles(game, p)["글자 자물쇠"]["canSolve"] is False
    game.unpause()
    game.goto("r-talk1")
    assert send(game, p, "lantern", pid="pz-word").json()["correct"] and mine(game, p) == ["Box tape"]

    game.goto("r-inv2")  # solveRounds 에 있는 수사 라운드: 장소에 다시 가지 않아도 낼 수 있다
    assert puzzles(game, p)["이상한 덧셈"]["canSolve"] is True
    assert send(game, p, "1342").json()["correct"]

    game.goto("r-vote")
    assert "puzzles" not in game.state(late)
    r = send(game, late, "1342")  # 풀지 못한 채 투표에 들어가면 마감
    assert r.status_code == 409 and code_of(r) == "puzzle_closed" and mine(game, late) == []


def test_discovered_puzzle_costs_nothing_next_round_and_other_round_does_not_discover(game):
    a, b = game.players[:2]
    discover(game, a, "garden", "box")
    game.goto("r-inv2")
    assert game.post(a, "investigate", {"locationId": "garden"}).status_code == 200
    before = used_objects(game, a)
    assert game.post(a, "investigate", {"hotspotRef": spot(game, "garden", "box")}).status_code == 200
    assert used_objects(game, a) == before
    assert obj(game, a, "garden", "box")["puzzleRef"] == zref(game, "pz-word")
    loc = next(x for x in game.state(a)["investigation"]["locations"] if x["id"] == "garden")
    assert loc["detail"]["objectsLeft"] == 3
    # b 는 2차에서 처음 조사: pz-word 는 2차에도 발견된다
    discover(game, b, "garden", "box")
    assert "글자 자물쇠" in puzzles(game, b)


def test_state_is_restored_after_restart(tmp_path):
    app, clock = make_env(tmp_path, ROOT, "puz-restart")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-puzzle", SYN, 4)
        g.goto("r-inv1")
        p = g.players[0]
        discover(g, p)
        hint(g, p)
        before = puzzles(g, p)["이상한 덧셈"]
    app2, clock2 = make_env(tmp_path, ROOT, "puz-restart")
    with TestClient(app2) as client2:
        r = client2.get(f"/api/rooms/{g.code}/state", headers=p.h)
        assert r.status_code == 200
        after = next(x for x in r.json()["puzzles"])
        assert after["ref"] == before["ref"] and after["hints"] == before["hints"] and after["hintsLeft"] == 1


def test_question_image_follows_what_the_state_shows(game):
    p = game.players[0]
    discover(game, p)
    url = f"assets/puzzle/{zref(game)}"
    game.goto("r-talk1")  # view: 다시 보기 가능
    assert game.get(p, url).status_code == 200
    game.goto("r-vote")
    assert game.get(p, url).status_code == 404


# ───────────── 종료 후 ─────────────

def test_record_only_after_the_game_is_finished(game):
    a, b = game.players[:2]
    discover(game, a)
    send(game, a, "1342")
    discover(game, b)
    for status in ("RESULT",):
        game.goto("r-vote", status=status)
        assert_clean(game, b)
    game.goto("r-vote", status="FINISHED")
    truth = game.state(b)["result"]["truth"]
    math, word = truth["puzzles"]
    assert math["answers"] == ["1342"] and "EXPLAINMARK_MATH" in math["explanation"][0]
    assert len(math["discoveredBy"]) == 2 and len(math["solvedBy"]) == 1 and math["rewards"][0]["title"] == "Safe letter"
    assert word["discoveredBy"] == [] and word["solvedBy"] == [] and word["answers"] == ["LANTERN", "ZQALTANSWER"]
    assert game.get(b, math["image"]["url"].split(f"/rooms/{game.code}/")[1]).status_code == 200


def test_scenarios_without_puzzles_are_unchanged():
    hot = synpuz.build(ROOT / "plain" / "syn-hotspot")
    rv = load_package(hot).variants[4]
    assert rv.puzzles == []
    assert "puzzles" not in rv.model_dump(exclude_defaults=True)


# ───────────── 검증기 ─────────────

def _issues(tmp_path, mutate):
    dest = tmp_path / "syn-puzzle"
    shutil.copytree(SYN, dest)
    path = dest / "variants" / "4.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return load_package(dest).issues


@pytest.mark.parametrize("expected,mutate", [
    ("DUP_PUZZLE_ID", lambda v: v["puzzles"][1].update(id="pz-math")),
    ("PUZZLE_HOTSPOT_UNKNOWN", lambda v: v["puzzles"][0].update(hotspotId="nothing")),
    ("PUZZLE_LOCATION_UNKNOWN", lambda v: v["puzzles"][0].update(locationId="nowhere")),
    ("PUZZLE_ROUND_INVALID", lambda v: v["puzzles"][0].update(discoverRounds=["r-talk1"])),
    ("PUZZLE_REWARD_UNKNOWN", lambda v: v["puzzles"][0].update(rewards=["ev-none"])),
    ("PUZZLE_REWARD_MISPLACED", lambda v: v["puzzles"][0].update(rewards=["ev-garden-memo"])),
    ("PUZZLE_REWARD_ROUNDS", lambda v: v["puzzles"][0].update(discoverRounds=["r-inv1", "r-inv2"])),
    ("PUZZLE_REWARD_SHARED", lambda v: v["puzzles"][1].update(rewards=["ev-box-tape", "ev-safe-letter"])),
    ("PUZZLE_OBJECT_HAS_PLAIN_EVIDENCE", lambda v: v["puzzles"][0].update(rewards=["ev-box-tape"])),
    ("PUZZLE_ANSWER_INVALID", lambda v: v["puzzles"][0].update(answers=["abcd"])),
    ("PUZZLE_NEVER_SOLVABLE", lambda v: v["puzzles"][1].update(discoverRounds=["r-inv2"], solveRounds=["r-inv1"], discussionAccess="view")),
    ("PUZZLE_SHORT_ANSWER", lambda v: v["puzzles"][0].update(answers=["12"], input={"type": "digits"})),
    ("PUZZLE_ANSWER_IN_TEXT", lambda v: v["puzzles"][0].update(answers=["1130"])),
    ("PUZZLE_TOO_MANY", lambda v: v.update(puzzles=v["puzzles"] + [copy.deepcopy(v["puzzles"][0]), copy.deepcopy(v["puzzles"][1])])),
    ("SCHEMA", lambda v: v["puzzles"][0].update(hints=["a", "b", "c"])),
])
def test_validator(tmp_path, expected, mutate):
    found = _issues(tmp_path, mutate)
    assert expected in {i.code for i in found}, [(i.code, i.path) for i in found]
    assert all("ZQALTANSWER" not in i.message and "1342" not in i.message for i in found)


def test_synthetic_puzzle_scenario_is_valid():
    pkg = load_package(SYN)
    assert not [i for i in pkg.issues if i.level == "error"], pkg.issues
    assert not [i for i in pkg.issues if i.code.startswith("PUZZLE_")]


def _preview_fixture(data):
    puzzle = data["puzzles"][1]
    puzzle.update(discoverRounds=["r-inv2"], solveRounds=["r-inv2"], previewEvidenceId="preview")
    reward = next(e for e in data["evidence"] if e["id"] == puzzle["rewards"][0])
    reward["availableRounds"] = ["r-inv2"]
    template = next(e for e in data["evidence"] if e["id"] == "ev-clue-card")
    data["evidence"].append(dict(template, id="preview", title="Preview", locationId="garden", hotspotId="box"))


@pytest.mark.parametrize("bad", ["ev-box-tape", "ev-garden-memo", "missing"])
def test_block_invalid_preview(tmp_path, bad):
    def mutate(data):
        _preview_fixture(data)
        data["puzzles"][1]["previewEvidenceId"] = bad

    assert "PUZZLE_PREVIEW_INVALID" in {i.code for i in _issues(tmp_path, mutate)}


def test_preview_is_earned_and_does_not_unlock_reward(tmp_path):
    root = tmp_path / "catalog"
    assert not [i for i in _issues(root, _preview_fixture) if i.level == "error"]
    app, clock = make_env(tmp_path, root, "preview")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-puzzle", root / "syn-puzzle", 4)
        g.goto("r-inv1")
        a, b, other = g.players[:3]
        discover(g, a, "garden", "box")
        assert mine(g, a) == ["Preview"] and not puzzles(g, a)
        assert used_objects(g, a) == 1 and not mine(g, b)
        assert_clean(g, a)
        g.goto("r-inv2")
        for player in (a, b):
            discover(g, player, "garden", "box")
            assert mine(g, player) == ["Preview"]
            assert obj(g, player, "garden", "box")["puzzleRef"] == zref(g, "pz-word")
            assert_clean(g, player)
        assert used_objects(g, a) == 2 and used_objects(g, b) == 1
        assert send(g, a, "lantern", "pz-word").json()["correct"] is True
        assert sorted(mine(g, a)) == ["Box tape", "Preview"]
        assert mine(g, b) == ["Preview"] and not mine(g, other)
        assert_clean(g, b)
        assert send(g, other, "lantern", "pz-word").status_code == 404
