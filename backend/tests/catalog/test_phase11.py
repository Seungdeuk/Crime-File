"""Phase 11 (docs/PHASE11_CONTRACT.md): 에피소드 목록·제작 예정 카드, 방 생성 차단, 방별 해시 고정,
에피소드 간 접근 차단, victim·victimTie·label·met 의 공개 범위. 합성 데이터와 EP.00 만 쓴다.
"""
import importlib.util
import json
import shutil
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.scenario.loader import load_catalog, load_package
from app.settings import Settings

from tests.investigation.helpers import EP00, SYN, make_env, new_game, rid

REPO = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("synhot_p11", REPO / "tools" / "synthetic" / "hotspot.py")
synhot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(synhot)

SUMMARY_KEYS = {"id", "episode", "title", "publicSynopsis", "genres", "difficulty", "estimatedMinutes", "supportedPlayers",
                "props", "rules", "hasPoster", "version", "availability"}


def edit(directory: Path, rel: str, fn) -> None:
    p = directory / rel
    data = json.loads(p.read_text(encoding="utf-8"))
    fn(data)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def card(root: Path, folder: str, **over) -> Path:
    d = root / folder
    d.mkdir(parents=True)
    data = {"id": folder, "episode": 5, "title": "가짜 예정", "publicSynopsis": "PUBLICMARK_CARD 가짜 소개", **over}
    (d / "announcement.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return d


# ───────────────────────── 목록 ─────────────────────────


@pytest.fixture
def catalog_root(tmp_path):
    root = tmp_path / "scen"
    shutil.copytree(EP00, root / "ep00-lost-trophy")
    shutil.copytree(SYN, root / "syn-location")
    synhot.build_announcement(root / "syn-coming-soon")
    card(root, "bare-card", episode=2)
    card(root, "dev-card", episode=0)
    return root


def _create(client, scenario_id, players=4):
    return client.post("/api/rooms", json={"requestId": rid(), "scenarioId": scenario_id, "players": players, "nickname": "방장"})


def test_list_shows_available_and_coming_soon_sorted_and_hides_dev(tmp_path, catalog_root):
    app, _ = make_env(tmp_path, catalog_root)
    with TestClient(app) as c:
        items = c.get("/api/scenarios").json()
        assert [(i["episode"], i["id"], i["availability"]) for i in items] == [
            (2, "bare-card", "coming_soon"), (900, "syn-location", "available"), (903, "syn-coming-soon", "coming_soon")]
        assert all(set(i) == SUMMARY_KEYS for i in items)
        bare, available, soon = items
        assert (bare["version"], bare["difficulty"], bare["estimatedMinutes"], bare["hasPoster"]) == (None, None, None, False)
        assert bare["supportedPlayers"] == bare["genres"] == bare["props"] == bare["rules"] == []
        assert soon["hasPoster"] is True and soon["supportedPlayers"] == [4] and soon["props"] == soon["rules"] == []
        assert available["version"] is None and available["supportedPlayers"] == [4, 5, 6]
        for item in items:
            assert c.get(f"/api/scenarios/{item['id']}").json() == item
        poster = c.get("/api/scenarios/syn-coming-soon/poster")
        assert poster.status_code == 200 and poster.content == (catalog_root / "syn-coming-soon/assets/public/poster.png").read_bytes()
        assert c.get("/api/scenarios/bare-card/poster").status_code == 404
        # 개발용은 목록에만 없다: 상세 조회와 방 생성은 id 로 된다
        assert c.get("/api/scenarios/ep00-lost-trophy").json()["availability"] == "available"
        assert _create(c, "ep00-lost-trophy").status_code == 201


def test_dev_episodes_shown_by_setting(tmp_path, catalog_root):
    app, _ = make_env(tmp_path, catalog_root, show_dev_episodes=True)
    with TestClient(app) as c:
        assert [i["id"] for i in c.get("/api/scenarios").json()][:2] == ["dev-card", "ep00-lost-trophy"]
    env = {"SERVER_SECRET": "x" * 32}
    assert Settings.from_env(env).show_dev_episodes is False
    assert Settings.from_env({**env, "SHOW_DEV_EPISODES": "1"}).show_dev_episodes is True
    assert Settings.from_env({**env, "SHOW_DEV_EPISODES": "true"}).show_dev_episodes is False


def test_list_and_detail_have_no_private_information(tmp_path):
    root = tmp_path / "scen"
    hot = synhot.build(root / "syn-hotspot")
    app, _ = make_env(tmp_path, root)
    with TestClient(app) as c:
        listing = c.get("/api/scenarios")
        text = listing.text + c.get("/api/scenarios/syn-hotspot").text
        assert listing.json()[0]["version"] == "1.0"
    scenario = json.loads((hot / "scenario.json").read_text(encoding="utf-8"))
    hidden = [scenario["victim"]["name"], scenario["victim"]["intro"], *(x["victimTie"] for x in scenario["characters"] if "victimTie" in x),
              *(x["name"] for x in scenario["characters"]), "SENTINEL", "solution", "roles", "private/", "public/", "ev-", "가짜 행적"]
    for marker in hidden:
        assert marker not in text, marker


@pytest.mark.parametrize("bad", [
    {"extra": 1}, {"version": "1.0"}, {"title": ""}, {"episode": -1}, {"supportedPlayers": [3]}, {"supportedPlayers": [4, 4]},
    {"estimatedMinutes": {"min": 9, "max": 1}}, {"difficulty": "nightmare"}, {"poster": "private/x.png"},
    {"poster": "public/missing.png"}, {"poster": "public/../../x.png"},
])
def test_invalid_announcement_is_left_out(tmp_path, bad):
    root = tmp_path / "scen"
    card(root, "bad-card", **bad)
    card(root, "good-card")
    cat = load_catalog([root])
    assert not cat.ok
    app, _ = make_env(tmp_path, root)
    with TestClient(app) as c:
        assert [i["id"] for i in c.get("/api/scenarios").json()] == ["good-card"]
        assert c.get("/api/scenarios/bad-card").status_code == 404
        assert c.get("/api/scenarios/bad-card/poster").status_code == 404
        assert _create(c, "bad-card").status_code == 404


@pytest.mark.parametrize("body", [b"{", b"null", b"[1]", b"\xff\xfe", b'{"id": "x"}'])
def test_broken_announcement_file_does_not_stop_the_server(tmp_path, body):
    root = tmp_path / "scen"
    d = card(root, "broken")
    (d / "announcement.json").write_bytes(body)
    app, _ = make_env(tmp_path, root)
    with TestClient(app) as c:
        assert c.get("/api/scenarios").json() == []


def test_scenario_replaces_announcement(tmp_path):
    """같은 폴더 또는 다른 경로에 같은 ID 의 scenario.json 이 있으면 카드는 무시한다 (검증에 실패해도)."""
    root, other = tmp_path / "scen", tmp_path / "other"
    shutil.copytree(SYN, root / "syn-location")
    (root / "syn-location" / "announcement.json").write_text("{", encoding="utf-8")
    card(other, "syn-location")
    cat = load_catalog([root, other])
    assert cat.ok and cat.announcements == []
    edit(root / "syn-location", "scenario.json", lambda d: d.pop("title"))
    assert load_catalog([root, other]).announcements == []


def test_room_creation_blocked_for_coming_soon_and_unsupported_players(tmp_path, catalog_root):
    app, _ = make_env(tmp_path, catalog_root)
    with TestClient(app) as c:
        for sid in ("syn-coming-soon", "bare-card"):
            for players in (4, 3):
                r = _create(c, sid, players)
                assert (r.status_code, r.json()["error"]["code"]) == (409, "episode_unavailable"), (sid, players)
        r = _create(c, "syn-location", 3)
        assert (r.status_code, r.json()["error"]["code"]) == (400, "unsupported_players")
        assert _create(c, "nope").status_code == 404
        with closing(app.state.ctx.connect()) as conn:
            assert conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 0


# ───────────────────────── 방별 고정 · 에피소드 간 차단 ─────────────────────────


def _twins(tmp_path):
    """내부 ID(장소·증거·오브젝트·인물)가 똑같은 두 에피소드."""
    root = tmp_path / "twins"
    a = synhot.build(root / "syn-hotspot")
    b = root / "syn-twin"
    shutil.copytree(a, b)
    edit(b, "scenario.json", lambda d: d.update(id="syn-twin", episode=905))
    return root, a, b


def test_each_room_is_pinned_to_its_own_episode_hash(tmp_path):
    root, a, b = _twins(tmp_path)
    app, clock = make_env(tmp_path, root, "pin")
    with TestClient(app) as client:
        ga = new_game(client, app, clock, "syn-hotspot", a, 4)
        gb = new_game(client, app, clock, "syn-twin", b, 4)
        sql = "SELECT scenario_id, scenario_hash, status FROM rooms WHERE id = ?"
        ra, rb = ga.q(sql, ga.room_id)[0], gb.q(sql, gb.room_id)[0]
        assert ra["scenario_hash"] == load_package(a).variants[4].hash
        assert rb["scenario_hash"] == load_package(b).variants[4].hash != ra["scenario_hash"]
        edit(a, "scenario.json", lambda d: d["victim"].update(name="바뀐 이름"))  # 실행 중에는 영향 없음
        assert ga.state(ga.players[0])["victim"]["name"] == synhot.VICTIM["name"]
    app2, _ = make_env(tmp_path, root, "pin")  # 재시작: 바뀐 에피소드의 방만 중단
    with closing(app2.state.ctx.connect()) as conn:
        status = dict(conn.execute("SELECT scenario_id, status FROM rooms").fetchall())
    assert status == {"syn-hotspot": "ABORTED", "syn-twin": "RUNNING"}


def test_no_evidence_or_image_access_across_episodes(tmp_path):
    root, a, b = _twins(tmp_path)
    app, clock = make_env(tmp_path, root, "cross")
    with TestClient(app) as client:
        ga = new_game(client, app, clock, "syn-hotspot", a, 4)
        gb = new_game(client, app, clock, "syn-twin", b, 4)
        pa, pb = ga.players[0], gb.players[0]
        for g, p in ((ga, pa), (gb, pb)):
            g.goto("r-inv1")
            assert g.post(p, "investigate", {"locationId": "atrium"}).status_code == 200
        from app.services.refs import hotspot_ref

        spot_b = hotspot_ref(gb.ctx, gb.room_id, "atrium", "frame")
        assert gb.post(pb, "investigate", {"hotspotRef": spot_b}).status_code == 200
        card_b = gb.state(pb)["evidence"]["mine"][0]
        url_b = card_b["content"]["image"]["url"]
        assert client.get(url_b, headers=pb.h).status_code == 200
        # 다른 방(에피소드)의 토큰·ref·URL 은 통하지 않는다
        assert client.get(url_b, headers=pa.h).status_code in (401, 403, 404)
        assert client.get(url_b.replace(gb.code, ga.code), headers=pa.h).status_code == 404
        assert ga.get(pb, "state").status_code in (401, 403, 404)
        assert ga.share(pa, card_b["ref"]).status_code == 404
        assert ga.post(pa, "investigate", {"hotspotRef": spot_b}).status_code == 404
        assert card_b["ref"] not in json.dumps(ga.state(pa))
        assert card_b["ref"] != ga.ref("ev-atrium-photo")  # 같은 내부 ID 라도 방마다 다른 ref


# ───────────────────────── 관계도·행적의 공개 범위 ─────────────────────────


def _marked(tmp_path):
    root = tmp_path / "marked"
    hot = synhot.build(root / "syn-hotspot")

    def mark(d):
        for cid, role in d["roles"].items():
            role["relationToVictim"] = f"TOVICTIM_{cid}_END"
            for r in role["relations"]:
                r["label"] = f"{'PUBLABEL' if r['public'] else 'PRIVLABEL'}_{cid}_END"
            role["timeline"][0]["text"] = f"MYLINE_{cid}_END"

    edit(hot, "variants/4.json", mark)
    return root, hot


def test_relation_map_fields_are_scoped(tmp_path):
    root, hot = _marked(tmp_path)
    scenario = json.loads((hot / "scenario.json").read_text(encoding="utf-8"))
    variant = json.loads((hot / "variants" / "4.json").read_text(encoding="utf-8"))
    app, clock = make_env(tmp_path, root, "scope")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-hotspot", hot, 4, start=False)
        # 시작 전에는 아무것도 없다
        lobby = json.dumps([g.state(p) for p in g.players], ensure_ascii=False)
        lobby += client.get(f"/api/rooms/{g.code}/preview").text
        for marker in (scenario["victim"]["name"], "victim", "victimTie", "publicRelations", "PUBLABEL", "PRIVLABEL",
                       "TOVICTIM", "MYLINE", *synhot.TIES.values()):
            assert marker not in lobby, marker
        assert g.get(g.players[0], "me/role").status_code >= 400
        for p in g.players:
            g.post(p, "ready", {"ready": True})
        assert g.post(g.players[0], "start").status_code == 200

        mine = {p.id: g.state(p)["you"]["characterId"] for p in g.players}
        for p in g.players:
            me = mine[p.id]
            state = g.state(p)
            assert state["victim"] == scenario["victim"]
            for q in state["players"]:
                cid = q["characterId"]
                assert q["victimTie"] == synhot.TIES[cid]
                public = [r for r in variant["roles"][cid]["relations"] if r["public"]]
                assert q["publicRelations"] == [{"to": r["to"], "text": r["text"], "label": r["label"]} for r in public]
            role = g.get(p, "me/role").json()
            assert {r["label"] for r in role["relations"]} == {f"PUBLABEL_{me}_END", f"PRIVLABEL_{me}_END"}
            assert role["relationToVictim"] == f"TOVICTIM_{me}_END"
            assert role["timeline"][0]["met"] == variant["roles"][me]["timeline"][0]["met"]
            assert "met" not in role["timeline"][1]  # 쓰지 않은 칸은 키가 없다
            seen = json.dumps([state, role], ensure_ascii=False)
            assert '"met"' not in json.dumps(state)
            for other in set(mine.values()) - {me}:
                for marker in (f"PRIVLABEL_{other}_END", f"TOVICTIM_{other}_END", f"MYLINE_{other}_END"):
                    assert marker not in seen, (me, marker)


def test_scenario_without_new_fields_sends_no_new_keys(tmp_path):
    app, clock = make_env(tmp_path, SYN.parent, "old")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-location", SYN, 4)
        state = g.state(g.players[0])
        role = g.get(g.players[0], "me/role").json()
    assert "victim" not in state and all("victimTie" not in p for p in state["players"])
    assert all("label" not in r for p in state["players"] for r in p["publicRelations"])
    assert all("label" not in r for r in role["relations"])


# ───────────────────────── 검증·해시 ─────────────────────────


@pytest.fixture
def hot(tmp_path):
    return synhot.build(tmp_path / "syn-hotspot")


def _codes(pkg, level="error"):
    return {i.code for i in pkg.issues if i.level == level}


def test_synthetic_example_uses_new_fields_without_warnings(hot):
    pkg = load_package(hot)
    assert pkg.ok and pkg.scenario.version == "1.0"
    assert not {c for c in _codes(pkg, "warning") if c.startswith(("LINT_VICTIM", "LINT_PUBLIC", "LINT_RELATION", "TIMELINE"))}


@pytest.mark.parametrize("code,met", [("TIMELINE_MET_SELF", ["alpha"]), ("TIMELINE_MET_UNKNOWN", ["echo"]),
                                      ("TIMELINE_MET_UNKNOWN", ["nobody"]), ("TIMELINE_MET_DUPLICATE", ["bravo", "bravo"])])
def test_met_references_are_checked(hot, code, met):
    edit(hot, "variants/4.json", lambda d: d["roles"]["alpha"]["timeline"][0].update(met=met))
    assert code in _codes(load_package(hot))


def test_uneven_relation_map_warns(hot):
    edit(hot, "scenario.json", lambda d: d["characters"][0].pop("victimTie"))

    def uneven(d):
        d["roles"]["alpha"]["relations"][0].pop("label")
        # bravo·charlie 사이의 공개 선만 남긴다
        for cid, role in d["roles"].items():
            for r in role["relations"]:
                if r["public"] and cid not in ("alpha", "bravo"):
                    r["public"] = False

    edit(hot, "variants/4.json", uneven)
    pkg = load_package(hot)
    assert pkg.ok
    assert {"LINT_VICTIM_TIE_PARTIAL", "LINT_PUBLIC_RELATION_UNEVEN", "LINT_RELATION_LABEL_PARTIAL"} <= _codes(pkg, "warning")


def test_victim_tie_patch_and_hash(hot):
    base = load_package(hot).variants[4]
    edit(hot, "scenario.json", lambda d: d.update(version="2.0"))
    assert load_package(hot).variants[4].hash == base.hash  # 판 번호는 해시에 들지 않는다
    edit(hot, "variants/4.json", lambda d: d.update(characterPatches={"alpha": {"victimTie": "덮어쓴 관계"}}))
    patched = load_package(hot).variants[4]
    assert patched.character("alpha").victimTie == "덮어쓴 관계" and patched.hash != base.hash
    edit(hot, "variants/4.json", lambda d: d.update(characterPatches={"alpha": {"victimTie": None}}))
    pkg = load_package(hot)
    assert pkg.ok and pkg.variants[4].character("alpha").victimTie is None
