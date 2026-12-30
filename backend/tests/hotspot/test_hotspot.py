"""평면도·오브젝트 수사(`hotspot`) — 합성 4인 시나리오(tools/synthetic/hotspot.py 가 임시 폴더에 만든다)로 검사한다."""
import atexit
import importlib.util
import json
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.scenario.loader import load_package
from app.services.refs import hotspot_ref

from tests.investigation.helpers import SYN, SYN_ROOT, make_env, new_game

_spec = importlib.util.spec_from_file_location("synhot", Path(__file__).resolve().parents[3] / "tools" / "synthetic" / "hotspot.py")
synhot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(synhot)
HOT_ROOT = Path(tempfile.mkdtemp(prefix="cf-synhot-"))
atexit.register(shutil.rmtree, HOT_ROOT, ignore_errors=True)
HOT = synhot.build(HOT_ROOT / "syn-hotspot")
SECRETS = ("ev-", "NOTEMARK", "zoom-garden", "room-", "젖지 않은", "pointsTo", "hotspotId")


@pytest.fixture
def game(tmp_path):
    app, clock = make_env(tmp_path, HOT_ROOT, "hot")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-hotspot", HOT, 4)
        g.goto("r-inv1")
        yield g


def enter(g, p, location, **kw):
    return g.post(p, "investigate", {"locationId": location}, **kw)


def check(g, p, location, hid, **kw):
    return g.post(p, "investigate", {"hotspotRef": spot(g, location, hid)}, **kw)


def spot(g, location, hid):
    return hotspot_ref(g.ctx, g.room_id, location, hid)


def loc_dto(g, p, location):
    return next(x for x in g.state(p)["investigation"]["locations"] if x["id"] == location)


def obj(g, p, location, hid):
    return next(o for o in loc_dto(g, p, location)["detail"]["objects"] if o["ref"] == spot(g, location, hid))


def assert_ok(r):
    assert r.status_code == 200, r.text


def code_of(r):
    return r.json()["error"]["code"]


# ───────────── 정보 노출 ─────────────

def test_before_entering_nothing_about_objects_or_evidence_is_sent(game):
    p = game.players[0]
    state = game.state(p)
    inv = state["investigation"]
    assert (inv["mode"], inv["chargesTotal"], inv["chargesLeft"], inv["objectsPerLocation"], inv["roundNo"]) == ("hotspot", 2, 2, 3, 1)
    assert inv["siteMap"]["url"].endswith("/assets/sitemap")
    assert all("detail" not in x and "cards" not in x and set(x["mapArea"]) == {"x", "y", "w", "h"} for x in inv["locations"])
    text = json.dumps(state, ensure_ascii=False)
    for marker in SECRETS + ("안내 책상", "휴대전화"):
        assert marker not in text, marker


def test_entering_grants_nothing_and_unchecked_objects_look_identical(game):
    p = game.players[0]
    assert_ok(enter(game, p, "atrium"))
    assert game.my_rows(p) == []
    detail = loc_dto(game, p, "atrium")["detail"]
    assert detail["objectsLeft"] == 3 and len(detail["objects"]) == 5
    assert {frozenset(o) for o in detail["objects"]} == {frozenset({"ref", "label", "x", "y", "w", "h", "checked", "checkedBefore"})}
    assert all(o["checked"] is False and o["ref"].startswith("h") for o in detail["objects"])
    text = json.dumps(game.state(p), ensure_ascii=False)
    for marker in SECRETS:
        assert marker not in text, marker
    assert game.state(p)["investigation"]["chargesLeft"] == 1


# ───────────── 조사·횟수 ─────────────

def test_check_results_evidence_note_zoom_and_nothing(game):
    p = game.players[0]
    assert_ok(enter(game, p, "atrium"))
    assert_ok(check(game, p, "atrium", "desk"))
    assert game.my_rows(p) == ["ev-atrium-note"]
    assert obj(game, p, "atrium", "desk")["result"] == {"evidenceRefs": [game.ref("ev-atrium-note")]}
    assert_ok(check(game, p, "atrium", "umbrella"))
    result = obj(game, p, "atrium", "umbrella")["result"]
    assert result["evidenceRefs"] == [] and result["note"].startswith("젖지 않은")
    assert_ok(enter(game, p, "garden"))
    assert_ok(check(game, p, "garden", "box"))
    assert obj(game, p, "garden", "box")["result"]["zoomImage"]["url"].endswith(f"/assets/hotzoom/{spot(game, 'garden', 'box')}")
    assert_ok(check(game, p, "garden", "lamp"))
    assert obj(game, p, "garden", "lamp")["result"] == {"evidenceRefs": []}


def test_limits_free_recheck_and_other_errors(game):
    p = game.players[0]
    assert check(game, p, "atrium", "desk").status_code == 404  # 들어가지 않은 장소
    assert_ok(enter(game, p, "atrium"))
    for hid in ("desk", "phone", "shelf"):
        assert_ok(check(game, p, "atrium", hid))
    r = check(game, p, "atrium", "frame")
    assert (r.status_code, code_of(r)) == (409, "no_object_charges")
    assert_ok(check(game, p, "atrium", "desk"))  # 같은 라운드 재확인은 무료
    assert_ok(enter(game, p, "atrium"))  # 재입장 무료
    assert loc_dto(game, p, "atrium")["detail"]["objectsLeft"] == 0
    assert_ok(enter(game, p, "lab"))
    assert loc_dto(game, p, "lab")["detail"]["objectsLeft"] == 3  # 장소마다 따로
    r = enter(game, p, "garden")
    assert (r.status_code, code_of(r)) == (409, "no_charges")
    assert enter(game, p, "roof").status_code == 404  # 이 라운드의 장소가 아님
    for bad in ("h" + "0" * 16, "desk", "atrium/desk"):
        assert game.post(p, "investigate", {"hotspotRef": bad}).status_code == 404
    assert game.post(p, "investigate", {"hotspotRef": spot(game, "atrium", "desk"), "locationId": "atrium"}).status_code == 400
    assert game.post(p, "investigate", {"evidenceRef": game.ref("ev-atrium-photo")}).status_code == 400
    assert game.post(p, "investigate", {}).status_code == 400
    assert game.my_rows(p) == ["ev-atrium-note", "ev-atrium-chat", "ev-atrium-ledger"]


def test_ref_of_another_room_is_unknown(game):
    other = new_game(game.client, game.app, game.clock, "syn-hotspot", HOT, 4)
    other.goto("r-inv1")
    p = game.players[0]
    assert_ok(enter(game, p, "atrium"))
    assert game.post(p, "investigate", {"hotspotRef": spot(other, "atrium", "desk")}).status_code == 404


def test_duplicate_concurrent_and_delayed_requests(game):
    p = game.players[0]
    for _ in range(2):
        assert_ok(enter(game, p, "atrium", request_id="3b6f1f5e-9a0e-4a55-8a53-000000000001"))
    assert game.state(p)["investigation"]["chargesLeft"] == 1
    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(pool.map(lambda h: check(game, p, "atrium", h).status_code, ["desk", "phone", "shelf", "frame", "umbrella"]))
    assert sorted(codes) == [200, 200, 200, 409, 409]
    assert len(game.q("SELECT 1 FROM hotspot_checks WHERE player_id = ?", p.id)) == 3
    old = game.current_round()
    game.goto("r-inv2")
    r = game.post(p, "investigate", {"hotspotRef": spot(game, "atrium", "desk"), "roundIndex": old})
    assert (r.status_code, code_of(r)) == (409, "stale_round")
    assert loc_dto(game, p, "atrium")["visited"] is False


def test_paused_game_does_not_spend(game):
    p = game.players[0]
    assert_ok(enter(game, p, "atrium"))
    game.pause()
    r = check(game, p, "atrium", "desk")
    assert (r.status_code, code_of(r)) == (409, "paused")
    game.unpause()
    assert loc_dto(game, p, "atrium")["detail"]["objectsLeft"] == 3


def test_rounds_reset_and_round_availability(game):
    a, b = game.players[0], game.players[1]
    for p in (a, b):  # 여러 사람이 같은 증거를 각자 얻는다
        assert_ok(enter(game, p, "atrium"))
        assert_ok(check(game, p, "atrium", "desk"))
        assert game.my_rows(p) == ["ev-atrium-note"]
    assert_ok(enter(game, b, "garden"))
    assert_ok(check(game, b, "garden", "pot"))
    game.goto("r-inv2")
    assert game.state(a)["investigation"]["chargesLeft"] == 2 and game.state(a)["investigation"]["roundNo"] == 2
    assert_ok(enter(game, a, "atrium"))
    desk = obj(game, a, "atrium", "desk")
    assert (desk["checked"], desk["checkedBefore"], "result" in desk) == (False, True, False)
    assert_ok(check(game, a, "atrium", "desk"))  # 2차에만 있는 증거 + 이전에 찾은 것도 함께 보인다
    assert set(obj(game, a, "atrium", "desk")["result"]["evidenceRefs"]) == {game.ref("ev-atrium-note"), game.ref("ev-atrium-update")}
    assert_ok(check(game, a, "atrium", "phone"))  # 1차에만 있는 증거는 2차에 나오지 않는다
    assert obj(game, a, "atrium", "phone")["result"]["evidenceRefs"] == []
    assert_ok(enter(game, a, "garden"))  # 두 라운드 모두 얻을 수 있는 증거
    assert_ok(check(game, a, "garden", "pot"))
    assert "ev-garden-memo" in game.my_rows(a) and "ev-garden-memo" in game.my_rows(b)


# ───────────── 격리·이미지·기록 ─────────────

def test_private_records_are_isolated_and_images_are_gated(game):
    a, b = game.players[0], game.players[1]
    detail, zoom = "assets/locdetail/garden", f"assets/hotzoom/{spot(game, 'garden', 'box')}"
    assert game.get(a, detail).status_code == 404 and game.get(a, zoom).status_code == 404
    assert_ok(enter(game, a, "garden"))
    assert game.get(a, detail).status_code == 200 and game.get(a, zoom).status_code == 404
    assert_ok(check(game, a, "garden", "box"))
    assert_ok(check(game, a, "garden", "pot"))
    assert game.get(a, zoom).status_code == 200
    for tail in (detail, zoom):
        assert game.get(b, tail).status_code == 404 and game.get(None, tail).status_code in (401, 404)
    assert game.get(a, "assets/hotzoom/box").status_code == 404
    assert_ok(enter(game, b, "garden"))
    assert game.get(b, zoom).status_code == 404
    state = game.state(b)
    assert state["evidence"]["mine"] == [] and "investigationLog" not in state
    assert all(not o["checked"] and "result" not in o for o in loc_dto(game, b, "garden")["detail"]["objects"])
    assert game.ref("ev-garden-memo") not in json.dumps(state)


def test_log_appears_after_the_round_with_places_only(game):
    a, b = game.players[0], game.players[1]
    assert_ok(enter(game, a, "garden"))
    assert_ok(enter(game, a, "atrium"))
    assert_ok(check(game, a, "atrium", "desk"))
    assert "investigationLog" not in game.state(b)
    game.goto("r-talk1")
    log = game.state(b)["investigationLog"]
    assert len(log) == 1 and log[0]["roundTitle"] == "Investigation 1"
    mine = next(e for e in log[0]["entries"] if e["playerId"] == a.id)
    assert set(mine) == {"playerId", "name", "locations"} and mine["locations"] == ["Test Atrium", "Test Garden"]
    assert len(log[0]["entries"]) == 4
    assert next(e for e in log[0]["entries"] if e["playerId"] == b.id)["locations"] == []
    text = json.dumps(log, ensure_ascii=False)
    assert "안내 책상" not in text and game.ref("ev-atrium-note") not in text
    game.goto("r-inv2")
    assert_ok(enter(game, a, "lab"))
    assert len(game.state(b)["investigationLog"]) == 1  # 진행 중인 라운드는 넣지 않는다


def test_location_mode_has_no_log_and_rejects_object_refs(tmp_path):
    app, clock = make_env(tmp_path, SYN_ROOT, "loc")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-location", SYN, 4)
        g.goto("r-inv1")
        p = g.players[0]
        assert g.post(p, "investigate", {"hotspotRef": "h" + "0" * 16}).status_code == 400
        assert_ok(g.inv(p, location="atrium"))
        g.goto("r-talk1")
        state = g.state(p)
        assert "investigationLog" not in state and len(state["evidence"]["mine"]) == 4


def test_full_game_and_post_game_record(tmp_path):
    """DB 를 건드리지 않고 시간·동의·투표로 처음부터 끝까지."""
    app, clock = make_env(tmp_path, HOT_ROOT, "full")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-hotspot", HOT, 4)
        a, b = g.players[0], g.players[1]
        durations = [r["durationSec"] for r in g.scen["rounds"]]
        seen = []
        for _ in range(40):
            state = g.state(a)
            if state["room"]["status"] != "RUNNING":
                break
            phase = state["phase"]
            seen.append(phase["type"])
            if phase["roundId"] == "r-inv1":
                assert_ok(enter(g, a, "atrium"))
                assert_ok(check(g, a, "atrium", "desk"))
                assert_ok(enter(g, b, "atrium"))
                assert_ok(check(g, b, "atrium", "desk"))
                assert_ok(check(g, b, "atrium", "phone"))
                assert_ok(g.share(a, g.ref("ev-atrium-note")))
                assert "objectName" not in json.dumps(g.state(a)["evidence"])
            if phase["type"] == "vote":
                for p in g.players:
                    target = g.state(p)["vote"]["candidates"][0]
                    assert_ok(g.post(p, "vote", {"target": target}))
                continue
            clock.advance((phase.get("durationSec") or max(durations)) * 1000 + 1000)
        assert "scene" in seen and seen.count("investigation") == 2
        for _ in range(10):
            clock.advance(20_000)
            state = g.state(a)
            if state["room"]["status"] == "FINISHED":
                break
        assert state["room"]["status"] == "FINISHED"
        record = state["result"]["truth"]["evidenceRecord"]
        items = {i["ref"]: i for i in record["items"]}
        note, chat, trinket = (items[g.ref(x)] for x in ("ev-atrium-note", "ev-atrium-chat", "ev-roof-trinket"))
        assert note["status"] == "shared" and len(note["foundBy"]) == 2 and note["objectName"] == "안내 책상"
        assert chat["status"] == "unshared" and chat["foundBy"] == [f"참가자1({g.state(b)['players'][1]['publicName']})"]
        assert trinket["status"] == "missed" and trinket["foundBy"] == [] and trinket["objectName"] == "환풍구"
        assert record["total"] == 12 and len(state["investigationLog"]) == 2
        assert g.post(a, "investigate", {"hotspotRef": spot(g, "atrium", "desk")}).status_code == 409


# ───────────── 검증기 ─────────────

def _broken(tmp_path, mutate):
    dest = tmp_path / "syn-hotspot"
    shutil.copytree(HOT, dest)
    scen = json.loads((dest / "scenario.json").read_text(encoding="utf-8"))
    var = json.loads((dest / "variants" / "4.json").read_text(encoding="utf-8"))
    mutate(scen, var)
    (dest / "scenario.json").write_text(json.dumps(scen, ensure_ascii=False), encoding="utf-8")
    (dest / "variants" / "4.json").write_text(json.dumps(var, ensure_ascii=False), encoding="utf-8")
    pkg = load_package(dest)
    return {i.code for i in pkg.errors + pkg.warnings}


def _inv(scen):
    return next(r for r in scen["rounds"] if r["id"] == "r-inv1")["investigation"]


@pytest.mark.parametrize("code,mutate", [
    ("EVIDENCE_HOTSPOT_MISSING", lambda s, v: v["evidence"][0].pop("hotspotId")),
    ("EVIDENCE_HOTSPOT_UNKNOWN", lambda s, v: v["evidence"][0].update(hotspotId="nowhere")),
    ("AREA_OUT_OF_BOUNDS", lambda s, v: s["locations"][0]["hotspots"][0].update(x=0.9, w=0.2)),
    ("AREA_OUT_OF_BOUNDS", lambda s, v: s["locations"][0]["mapArea"].update(y=0.8, h=0.5)),
    ("DUP_HOTSPOT_ID", lambda s, v: s["locations"][0]["hotspots"][1].update(id="desk")),
    ("HOTSPOT_NO_SITEMAP", lambda s, v: (s.pop("siteMap"), s["imageAlt"].pop("public/sitemap.png"))),
    ("HOTSPOT_NO_MAP_AREA", lambda s, v: s["locations"][0].pop("mapArea")),
    ("HOTSPOT_NO_DETAIL_IMAGE", lambda s, v: (s["locations"][0].pop("detailImage"), s["imageAlt"].pop("private/room-atrium.png"))),
    ("HOTSPOT_NO_OBJECTS", lambda s, v: s["locations"][4].update(hotspots=[])),
    ("HOTSPOT_SMALL", lambda s, v: s["locations"][0]["hotspots"][0].update(w=0.05)),
    ("HOTSPOT_OVERLAP", lambda s, v: s["locations"][0]["hotspots"][1].update(x=0.06, y=0.12)),
    ("HOTSPOT_FEW_OBJECTS", lambda s, v: _inv(s).update(objectsPerLocation=5)),
    ("LINT_HOTSPOT_HINT", lambda s, v: s["locations"][0]["hotspots"][0].update(label="수상한 책상")),
    ("SCHEMA", lambda s, v: _inv(s).update(mode="location")),  # location 모드에는 objectsPerLocation 을 쓸 수 없다
    ("ASSET_MISSING", lambda s, v: s["locations"][2]["hotspots"][0].update(zoomImage="private/none.png")),
])
def test_validator_reports_hotspot_problems(tmp_path, code, mutate):
    assert code in _broken(tmp_path, mutate)


def test_generator_is_deterministic_and_valid(tmp_path):
    assert load_package(HOT).errors == []
    fresh = synhot.build(tmp_path / "syn-hotspot")
    files = sorted(f.relative_to(HOT).as_posix() for f in HOT.rglob("*") if f.is_file())
    assert files == sorted(f.relative_to(fresh).as_posix() for f in fresh.rglob("*") if f.is_file())
    for rel in files:
        assert (fresh / rel).read_bytes() == (HOT / rel).read_bytes(), rel
    with pytest.raises(SystemExit):
        synhot.build(fresh)  # 이미 있는 폴더는 지우지 않는다


@pytest.fixture
def consent_game(tmp_path):
    root = tmp_path / "cases"
    package = synhot.build(root / "syn-hotspot")
    path = package / "scenario.json"
    scenario = json.loads(path.read_text("utf8"))
    next(r for r in scenario["rounds"] if r["id"] == "r-inv1")["advance"] = {"mode": "all_ready"}
    path.write_text(json.dumps(scenario, ensure_ascii=False), encoding="utf8")
    app, clock = make_env(tmp_path, root, "consent")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-hotspot", package, 4)
        g.goto("r-inv1")
        yield g


def test_skip_consent_withdraws_only_for_new_investigation(consent_game):
    game = consent_game
    p, q = game.players[:2]
    idx = game.state(p)["phase"]["roundIndex"]
    def agree(player):
        assert_ok(game.post(player, "round/ready", {"roundIndex": idx}))
    agree(q)
    agree(p)
    assert_ok(enter(game, p, "atrium"))
    assert not game.state(p)["roundReady"]["you"]
    assert game.state(q)["roundReady"]["you"]
    agree(p)
    assert_ok(enter(game, p, "atrium"))
    assert game.state(p)["roundReady"]["you"]
    assert_ok(check(game, p, "atrium", "desk"))
    assert not game.state(p)["roundReady"]["you"]
    agree(p)
    assert_ok(check(game, p, "atrium", "desk"))
    assert game.state(p)["roundReady"]["you"]
