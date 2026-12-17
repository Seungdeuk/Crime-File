"""합성 시나리오 4종 × 4·5·6인: 검증기 통과 + API 전체 게임, EP.00 4·5·6인 회귀."""
import pytest

from app.scenario.loader import load_package
from tests.e2e import flows
from tests.e2e.harness import EP_ROOT, G

from . import driver
from .conftest import generate, images

SIZES = [4, 5, 6]
OUTCOME = {4: "caught", 5: "tie_caught", 6: "escapes"}


def _assert_package(root, name):
    pkg = load_package(root / name)
    assert pkg.ok, [i.format() for i in pkg.errors]
    assert sorted(pkg.variants) == SIZES
    # 의도한 경고는 반드시 나와야 하고(장문 대본, 5 MiB 초과 이미지), 그 밖의 경고는 없어야 한다.
    expected = {"syn-bulk": "LINT_LONG_TEXT", "syn-hires": "ASSET_LARGE"}.get(name)
    codes = {i.code for i in pkg.warnings}
    assert codes == ({expected} if expected else set()), codes
    return pkg


@pytest.mark.parametrize("name", ["syn-defense", "syn-noimage", "syn-bulk", "syn-reveal"])
def test_validator_passes(gen_root, name):
    _assert_package(gen_root, name)


def test_validator_passes_hires_and_image_dimensions(hires_root):
    _assert_package(hires_root, "syn-hires")
    files = [f for f in (hires_root / "syn-hires" / "assets").rglob("*") if f.is_file()]
    _, _, planned = generate.build_documents("syn-hires", "normal")
    assert len(files) == len(planned.files) == 34
    formats, shapes = set(), set()
    for rel, (w, h) in planned.files.items():
        info = images.read_info((hires_root / "syn-hires" / "assets" / rel).read_bytes())
        assert info is not None and info[1:] == (w, h), (rel, info)
        assert info[0] == {".png": "png", ".jpg": "jpeg", ".webp": "webp"}[rel[rel.rindex("."):]]
        assert 2000 <= max(w, h) <= 4032
        formats.add(info[0])
        shapes.add("landscape" if w > h else "portrait" if h > w else "square")
    assert formats == {"png", "jpeg", "webp"} and shapes == {"landscape", "portrait", "square"}


@pytest.mark.parametrize("size", SIZES)
def test_full_game_with_final_defense_round(gen_root, make_env, size):
    env = make_env(gen_root)
    g = driver.create(env, "syn-defense", size)
    seen = []

    def on_round(g, rnd, held):
        if rnd["id"] != "r-defense":
            return
        seen.append(rnd["id"])
        s = g.state(g.host)
        assert s["phase"]["title"] == "최종 변론" and s["roundReady"]["total"] == size
        assert "vote" not in s and "result" not in s
        r = g.vote(g.players[0], None)
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_vote_stage"
        # 변론 중에도 내 증거 공개는 가능하고, 변론 라운드부터 열리는 개인 정보·라운드 이미지가 보인다
        mine = g.state(g.players[0])["evidence"]["mine"]
        assert g.share(g.players[0], mine[-1]["ref"]).status_code == 200
        assert all(len(g.role(p)["privateUpdates"]) == 3 for p in g.players)
        assert s["images"]["rounds"][-1]["roundId"] == "r-defense"
        # 한 명이라도 동의하지 않으면 넘어가지 않는다
        for p in g.players[:-1]:
            assert g.ready(p).status_code == 200
        assert g.state(g.host)["phase"]["roundId"] == "r-defense"

    img = driver.ImageCheck(g)
    final, _ = driver.play(g, OUTCOME[size], images=img, on_round=on_round)
    assert seen == ["r-defense"] and final["room"]["status"] == "FINISHED"
    assert img.seen == img.declared - {g.scen["poster"]}
    env.integrity()


def test_final_defense_round_also_ends_by_timer(gen_root, make_env):
    g = driver.create(make_env(gen_root), "syn-defense", 4)
    g.walk_to("r-defense")
    s = g.step()
    assert s["phase"]["roundId"] == "r-vote" and s["vote"]["votedCount"] == 0


@pytest.mark.parametrize("size", SIZES)
def test_full_game_without_any_image(gen_root, make_env, size):
    assert not (gen_root / "syn-noimage" / "assets").exists()
    env = make_env(gen_root)
    summary = next(s for s in env.client.get("/api/scenarios").json() if s["id"] == "syn-noimage")
    assert summary["hasPoster"] is False
    assert env.client.get("/api/scenarios/syn-noimage/poster").status_code == 404
    g = driver.create(env, "syn-noimage", size)
    final, _ = driver.play(g, OUTCOME[size])
    assert final["room"]["status"] == "FINISHED"
    for p in g.players:
        assert not list(driver.image_dtos(g.state(p))) and not list(driver.image_dtos(g.role(p)))
        assert "images" not in g.state(p)
        for tail in ("victim", "briefing", "sitemap", "truth", f"ending/{g.culprit_id}", "locprev/hall", "locdetail/hall"):
            assert g.client.get(f"/api/rooms/{g.code}/assets/{tail}", headers=p.h).status_code == 404, tail
    env.integrity()


@pytest.mark.parametrize("size", SIZES)
def test_full_game_many_evidence_and_long_scripts(gen_root, make_env, size):
    env = make_env(gen_root)
    g = driver.create(env, "syn-bulk", size)
    assert len(g.variant["evidence"]) >= 30
    final, held = driver.play(g, OUTCOME[size], share_per_round=40)
    assert final["room"]["status"] == "FINISHED"
    for p in g.players:
        assert len(g.state(p)["evidence"]["mine"]) == len(held[p.id]) >= 12
        role, src = g.role(p), g.variant["roles"][g.char_of[p.id]]
        # 장문 필드가 잘리지 않고 원문 그대로 온다 (앞뒤 공백 제거만 허용)
        assert role["whereabouts"] == src["whereabouts"].strip() and len(role["whereabouts"]) >= 3000
        assert role["knownFacts"] == [t.strip() for t in src["knownFacts"]]
        assert [u["body"] for u in role["privateUpdates"]] == [u["body"].strip() for u in src["privateUpdates"]]
    assert len(g.state(g.players[0])["evidence"]["shared"]) >= 30
    sizes = driver.biggest(g)
    print(f"\n[bulk {size}p] shared={len(g.state(g.players[0])['evidence']['shared'])} max state={sizes['state']}B role={sizes['role']}B")
    env.integrity()


@pytest.mark.parametrize("size", SIZES)
def test_full_game_high_resolution_images(hires_root, make_env, size):
    env = make_env(hires_root)
    g = driver.create(env, "syn-hires", size)
    poster = env.client.get("/api/scenarios/syn-hires/poster")
    assert poster.status_code == 200 and poster.content == (g.dir / "assets" / g.scen["poster"]).read_bytes()

    def on_round(g, rnd, held):
        p = g.players[0]
        for tail in ("truth", f"ending/{g.culprit_id}"):  # 진상 이미지는 종료 전에는 없다
            assert g.client.get(f"/api/rooms/{g.code}/assets/{tail}", headers=p.h).status_code == 404

    img = driver.ImageCheck(g)
    final, _ = driver.play(g, OUTCOME[size], images=img, on_round=on_round)
    assert final["room"]["status"] == "FINISHED"
    # 이 인원판에 선언된 이미지(포스터 제외, 출연하지 않는 인물 초상화 제외)를 전부 받아 확인했다
    absent = {c["portrait"] for c in g.scen["characters"] if c["id"] not in g.variant["cast"]}
    assert img.declared - img.seen == absent | {g.scen["poster"]}
    env.integrity()


@pytest.mark.parametrize("size", SIZES)
def test_full_game_ep00(make_env, size):
    assert size in load_package(EP_ROOT / "ep00-lost-trophy").scenario.supportedPlayers
    env = make_env(EP_ROOT)
    g = G.create(env, "ep00-lost-trophy", size, start=False)
    g.start()
    flows.play_ep(g, OUTCOME[size])
    assert g.row()["status"] == "FINISHED"
    env.integrity()


@pytest.mark.parametrize("size", SIZES)
def test_full_game_zero_mandatory_round_separation_and_reveal(gen_root, make_env, size):
    """필수 증거 0개 · 라운드별 전용 증거 · 종료 후 전체 증거/인물 해설 공개."""
    env = make_env(gen_root)
    pkg = load_package(gen_root / "syn-reveal")
    assert "LINT_NO_MANDATORY_EVIDENCE" in {i.code for i in pkg.infos}
    g = driver.create(env, "syn-reveal", size)
    assert not any(e.get("mandatory") for e in g.variant["evidence"])
    assert all(len(e["availableRounds"]) == 1 for e in g.variant["evidence"])
    of_round = {r: {e["title"] for e in g.variant["evidence"] if e["availableRounds"] == [r]} for r in ("r-inv1", "r-inv2")}

    def on_round(g, rnd, held):
        for p in g.players:
            s = g.state(p)
            assert "evidenceRecord" not in str(s.get("result"))
            titles = [r["title"] for r in s["caseFile"]["records"]]
            assert len(titles) == (2 if rnd["id"] in ("r-inv2", "r-talk2") else 1)
            assert s["caseFile"]["rounds"][-1]["title"] == rnd["title"]
            mine = {c["title"] for c in s["evidence"]["mine"]}
            if rnd["id"] in ("r-brief", "r-intro", "r-inv1", "r-talk1"):
                assert not mine & of_round["r-inv2"]

    img = driver.ImageCheck(g)
    final, held = driver.play(g, OUTCOME[size], images=img, share_per_round=1, on_round=on_round)
    assert final["room"]["status"] == "FINISHED"
    rec = final["result"]["truth"]["evidenceRecord"]
    found = set().union(*held.values())
    assert rec["total"] == len(g.variant["evidence"]) and rec["autoRevealed"] == 0
    assert rec["found"] == len(found) and rec["missed"] == rec["total"] - len(found)  # 이 구동기는 모든 장소를 나눠 조사한다
    assert len(final["result"]["truth"]["characterSecrets"]) == size
    for p in g.players:  # 남이 찾고 공개하지 않은 증거의 이미지도 종료 후에는 받는다
        img.sweep(p, g.state(p))
    assert img.seen == img.declared
    env.integrity()


@pytest.mark.parametrize("size", SIZES)
def test_nobody_investigates_nothing_is_auto_revealed(gen_root, make_env, size):
    """필수 증거 0개: 아무도 조사하지 않으면 끝까지 공용 증거함이 비어 있고, 종료 후에는 전부 '미발견'으로 보인다."""
    env = make_env(gen_root)
    g = driver.create(env, "syn-reveal", size)
    for _ in range(len(g.scen["rounds"]) - 1):
        s = g.state(g.host)
        assert not s["evidence"]["shared"] and not s["evidence"]["mine"]
        g.step()
    final = flows.vote_phase(g, OUTCOME[size])
    rec = final["result"]["truth"]["evidenceRecord"]
    assert rec["missed"] == rec["total"] == len(g.variant["evidence"]) and rec["found"] == rec["autoRevealed"] == 0
    assert {i["status"] for i in rec["items"]} == {"missed"}
    assert not final["evidence"]["shared"]
    img = driver.ImageCheck(g)
    img.sweep(g.players[1], final)
    assert {r for r in img.seen if r.startswith("private/photo-")} == {r for r in img.declared if r.startswith("private/photo-")}
    env.integrity()
