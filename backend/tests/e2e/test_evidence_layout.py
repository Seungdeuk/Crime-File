"""수락 10 — 증거 배치 지원: 한 장소 다수 증거, 라운드별 조건, 옛 장소 재조사(신규만), 장소별 개수 차이, 필수 증거 자동 공개(표식 없음),
공유/개인 접근 제어(이미지 라우트 포함)."""
import json

import pytest

from . import flows
from .flows import CARD_KEYS, assert_card_shape, ev_ids_for, mine_titles, shared_titles, title_of
from app.services.refs import private_update_ref

from .harness import G, rid


def fresh_visit(g: G, p, loc: str, round_id: str) -> tuple[set[str], int]:
    """p 가 loc 를 고르고 새로 얻은 증거 제목 집합과 남은 횟수."""
    before = set(mine_titles(g.state(p)))
    r = g.inv(p, location=loc)
    assert r.status_code == 200, r.text
    s = r.json()["state"]
    return set(mine_titles(s)) - before, s["investigation"]["chargesLeft"]


def test_one_location_many_evidence_and_counts_vary_by_location_and_round(syn_env):
    g = G.create(syn_env, "syn-location", 6)
    g.walk_to("r-inv1")
    oracle = {(loc, rnd): {title_of(g, e) for e in ev_ids_for(g, loc, rnd)}
              for loc in ("atrium", "lab", "garden", "vault", "roof") for rnd in ("r-inv1", "r-inv2")}
    counts1 = {loc: len(oracle[(loc, "r-inv1")]) for loc in ("atrium", "lab", "garden", "vault")}
    assert counts1 == {"atrium": 4, "lab": 1, "garden": 1, "vault": 2}  # 장소마다 개수가 다르다
    # 서로 다른 플레이어가 각각 한 장소만 골라 그 장소의 전체 증거를 한 번에 받는다
    for p, loc in zip(g.players, ("atrium", "lab", "garden", "vault")):
        gained, left = fresh_visit(g, p, loc, "r-inv1")
        assert gained == oracle[(loc, "r-inv1")] and left == 2
        types = [c["type"] for c in g.state(p)["evidence"]["mine"]]
        assert len(types) == counts1[loc]
    atrium_cards = g.state(g.players[0])["evidence"]["mine"]
    assert {c["type"] for c in atrium_cards} == {"text", "image", "chat", "record"}  # 한 장소에 모든 형식
    assert all(set(c) == CARD_KEYS and c["locationId"] == "atrium" for c in atrium_cards)
    # 방별 고정 섞기: 같은 방에서 같은 장소의 순서는 모든 플레이어에게 같고, 파일 순서와 다를 수 있다
    gained, _ = fresh_visit(g, g.players[4], "atrium", "r-inv1")
    assert gained == oracle[("atrium", "r-inv1")]
    assert [c["title"] for c in g.state(g.players[4])["evidence"]["mine"]] == [c["title"] for c in atrium_cards]
    # 새 증거 없는 재열람 + 신규 장소의 라운드별 조건
    g.walk_to("r-inv2")
    for p, loc in zip(g.players[:4], ("atrium", "lab", "garden", "roof")):
        # 이번 라운드에 처음 가는 사람도 이 라운드 증거만 얻는다
        gained, left = fresh_visit(g, p, loc, "r-inv2")
        held_r1 = oracle[(loc, "r-inv1")] if loc == {0: "atrium", 1: "lab", 2: "garden", 3: "vault"}[g.players.index(p)] else set()
        assert gained == oracle[(loc, "r-inv2")] - held_r1, (loc, gained)
        assert left == 1
    # 옛 장소를 다시 가도 이전 라운드 증거는 다시 얻지 않는다 (신규만): atrium 은 r1 4개 보유 -> r2 에서 1개만 추가
    p0 = g.players[0]
    assert mine_titles(g.state(p0)).count(title_of(g, "ev-atrium-update")) == 1
    assert len(mine_titles(g.state(p0))) == len(set(mine_titles(g.state(p0)))) == 5


def test_old_location_revisit_new_evidence_only_and_costs_a_charge(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-inv1")
    p = g.players[0]
    for loc in ("atrium", "garden"):
        assert g.inv(p, location=loc).status_code == 200
    base = set(mine_titles(g.state(p)))
    assert len(base) == 5
    g.walk_to("r-inv2")
    assert g.state(p)["investigation"]["chargesLeft"] == 2
    # atrium: 신규 1개만
    gained, left = fresh_visit(g, p, "atrium", "r-inv2")
    assert gained == {title_of(g, "ev-atrium-update")} and left == 1
    # garden: 이미 가진 증거뿐이라 얻는 것은 없지만 장소 선택은 확정되어 횟수를 쓴다
    gained, left = fresh_visit(g, p, "garden", "r-inv2")
    assert gained == set() and left == 0
    assert g.inv(p, location="lab").status_code == 409
    assert len(g.q("SELECT 1 FROM investigations WHERE player_id = ?", p.id)) == 6
    # 선택은 환불·취소할 수 없다 (같은 장소 재열람도 횟수를 쓰지 않을 뿐)
    r = g.inv(p, location="garden")
    assert r.status_code == 200 and g.state(p)["investigation"]["chargesLeft"] == 0


def test_first_time_visit_in_late_round_gets_only_that_rounds_evidence(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-inv2")
    p = g.players[0]
    gained, _ = fresh_visit(g, p, "lab", "r-inv2")
    assert gained == {title_of(g, "ev-smoking-gun"), title_of(g, "ev-lab-alibi")}  # r-inv1 전용 보고서는 얻지 못한다
    gained, _ = fresh_visit(g, p, "atrium", "r-inv2")
    assert gained == {title_of(g, "ev-atrium-update")}
    assert title_of(g, "ev-culprit-hint-report") not in mine_titles(g.state(p))
    assert title_of(g, "ev-atrium-note") not in mine_titles(g.state(p))


def test_mandatory_evidence_auto_reveals_with_no_marker_even_if_nobody_found_it(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-inv1")
    # 아무도 vault/lab 을 고르지 않는다
    for p in g.players:
        for loc in ("atrium", "garden"):
            assert g.inv(p, location=loc).status_code == 200
    receipt, gun = title_of(g, "ev-vault-receipt"), title_of(g, "ev-smoking-gun")
    s = g.step()  # r-talk1
    assert receipt not in shared_titles(s)
    s = g.step()  # r-talk1 마감: 영수증 공개 (r-inv2 시작)
    assert s["phase"]["roundId"] == "r-inv2"
    for p in g.players:
        sp = g.state(p)
        assert receipt in shared_titles(sp) and receipt not in mine_titles(sp)
        card = next(c for c in sp["evidence"]["shared"] if c["title"] == receipt)
        assert_card_shape(card)
        assert "mandatory" not in json.dumps(sp) and "importance" not in json.dumps(sp)
    assert gun not in shared_titles(s)
    for p in g.players:
        assert g.inv(p, location="garden").status_code == 200
        assert g.inv(p, location="roof").status_code == 200
    s = g.step()  # r-inv2 타이머 마감 -> 스모킹건 공개
    assert s["phase"]["roundId"] == "r-talk2"
    for p in g.players:
        assert gun in shared_titles(g.state(p)) and gun not in mine_titles(g.state(p))
    rows = g.q("SELECT evidence_id, shared_by_player_id, round_id FROM shared_evidence ORDER BY created_at, rowid")
    assert [(r["evidence_id"], r["shared_by_player_id"], r["round_id"]) for r in rows] == \
        [("ev-vault-receipt", None, "r-talk1"), ("ev-smoking-gun", None, "r-inv2")]
    # 자동 공개된 카드는 플레이어가 공개한 카드와 같은 모양이다 (공개자·사유 표시 없음)
    s = g.state(g.players[0])
    shapes = {frozenset(c) for c in s["evidence"]["shared"]}
    assert shapes == {frozenset(CARD_KEYS)}


def test_player_shared_mandatory_evidence_is_not_duplicated_or_re_attributed(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-inv1")
    p = g.players[1]
    assert g.inv(p, location="vault").status_code == 200
    ref = next(c["ref"] for c in g.state(p)["evidence"]["mine"] if c["title"] == title_of(g, "ev-vault-receipt"))
    assert g.share(p, ref).status_code == 200
    g.step()
    g.step()  # r-talk1 마감: 이미 공개된 필수 증거는 그대로 둔다
    rows = g.q("SELECT shared_by_player_id, round_id FROM shared_evidence WHERE evidence_id = 'ev-vault-receipt'")
    assert rows == [{"shared_by_player_id": p.id, "round_id": "r-inv1"}]
    for q in g.players:
        assert shared_titles(g.state(q)).count(title_of(g, "ev-vault-receipt")) == 1


def test_sharing_rules_and_stage_limits(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    p = g.players[0]
    g.walk_to("r-inv1")
    assert g.inv(p, location="atrium").status_code == 200
    ref = g.state(p)["evidence"]["mine"][0]["ref"]
    g.walk_to("r-talk1")
    assert g.share(p, ref).status_code == 200  # 토론 중 공개 가능
    assert g.share(g.players[1], ref).status_code == 404  # 가지지 않은 사람은 공개 불가 (공개된 증거라도 '내가 조사한 것'만)
    g.walk_to("r-vote")
    cards = g.state(p)["evidence"]["mine"]
    other = next(c["ref"] for c in cards if c["ref"] != ref)
    r = g.share(p, other)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_share_stage"  # 투표 단계에는 공개 불가
    assert g.share(p, ref).status_code == 409  # 이미 공개된 것도 단계가 아니면 같은 오류
    # 공개된 뒤에도 비공개 증거는 그대로 개인 증거함에 남는다
    s = g.state(p)
    assert next(c for c in s["evidence"]["mine"] if c["ref"] == ref)["shared"] is True
    assert next(c for c in s["evidence"]["mine"] if c["ref"] == other)["shared"] is False


# ───────────────────────── 이미지 접근 제어 ─────────────────────────


def asset(g: G, p, url_or_tail, token=None):
    url = url_or_tail if url_or_tail.startswith("/api/") else f"/api/rooms/{g.code}/assets/{url_or_tail}"
    h = {"Authorization": f"Bearer {token}"} if token else (p.h if p else {})
    return g.client.get(url, headers=h)


def png_ok(r):
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content.startswith(b"\x89PNG")
    assert r.headers["cache-control"] == "private, no-store" and r.headers["x-content-type-options"] == "nosniff"


def test_image_routes_follow_the_access_matrix(syn_env):
    g = G.create(syn_env, "syn-location", 5, start=False)
    lobby = g.players[0]
    for tail in ("victim", "briefing", "sitemap", "locprev/atrium", "round/r-brief", "locdetail/atrium", "truth", "ending/alpha"):
        assert asset(g, lobby, tail).status_code == 404, tail  # 시작 전에는 없다
    g.start()
    p = {c: g.by_char(c) for c in g.variant["cast"]}
    host = g.host
    s = g.state(host)
    imgs = s["images"]
    assert set(imgs) <= {"victimPortrait", "briefing", "siteMap", "rounds"}
    for key in ("victimPortrait", "briefing", "siteMap"):
        assert set(imgs[key]) == {"url", "alt"} and imgs[key]["alt"]
        png_ok(asset(g, host, imgs[key]["url"]))
    assert asset(g, None, imgs["victimPortrait"]["url"]).status_code == 401
    # 라운드 이미지: 그 라운드에 도달하기 전에는 404, 도달 후 200
    assert imgs.get("rounds") in (None, [])
    assert asset(g, host, "round/r-brief").status_code == 404
    g.walk_to("r-brief")
    rimgs = g.state(host)["images"]["rounds"]
    assert [r["roundId"] for r in rimgs] == ["r-brief"]
    png_ok(asset(g, host, rimgs[0]["image"]["url"]))
    # 장소 미리보기는 시작 후 누구나, 장소 상세는 조사한 사람만
    g.walk_to("r-inv1")
    png_ok(asset(g, host, "locprev/atrium"))
    visitor, other = g.players[0], g.players[1]
    assert asset(g, visitor, "locdetail/atrium").status_code == 404
    assert g.inv(visitor, location="atrium").status_code == 200
    png_ok(asset(g, visitor, "locdetail/atrium"))
    assert asset(g, other, "locdetail/atrium").status_code == 404
    assert asset(g, visitor, "locdetail/lab").status_code == 404
    # 장소 상세 URL 은 place.detailImage 로만 나온다 (조사한 장소만)
    places = g.state(visitor)["evidence"]["places"]
    assert [pl["id"] for pl in places] == ["atrium"] and set(places[0]["detailImage"]) == {"url", "alt"}
    assert g.state(other)["evidence"]["places"] == []  # 조사하지 않은 사람에게는 장소 상세가 없다
    # 개인 정보 이미지: 본인 + 공개 라운드 도달 후
    alpha = p["alpha"]
    twist_ref = private_update_ref(g.ctx, g.room_id, "pu-hidden-twist")
    assert asset(g, alpha, f"pu/{twist_ref}").status_code == 404  # 아직 r-talk1 전
    g.walk_to("r-talk1")
    role = g.role(alpha)
    assert all(u["id"] != "pu-hidden-twist" for u in role["privateUpdates"])  # 원본 ID 비노출
    pu = next(u for u in role["privateUpdates"] if u["id"] == twist_ref)
    assert twist_ref in pu["image"]["url"] and "pu-hidden-twist" not in pu["image"]["url"]
    assert set(pu["image"]) == {"url", "alt"}
    png_ok(asset(g, alpha, pu["image"]["url"]))
    for c, q in p.items():
        if c != "alpha":
            assert asset(g, q, f"pu/{twist_ref}").status_code == 404
    # 진상·엔딩 이미지는 FINISHED 전에는 404
    assert asset(g, host, "truth").status_code == 404 and asset(g, host, "ending/alpha").status_code == 404
    g.walk_to("r-vote")
    cul = g.culprit_id
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = g.char_of[g.non_culprits()[0].id]
    flows.cast_votes(g, plan, vote_round=1)
    assert asset(g, host, "truth").status_code == 404
    g.walk_to_finished()
    fin = g.state(host)["result"]["truth"]
    png_ok(asset(g, host, fin["truthImage"]["url"]))
    ends = {e["characterId"]: e for e in fin["endings"]}
    png_ok(asset(g, host, ends["alpha"]["image"]["url"]))
    assert set(ends["alpha"]["image"]) == {"url", "alt"}
    assert all(set(e) <= {"characterId", "text", "image"} for e in ends.values())


def test_evidence_image_access_private_then_shared_then_auto_revealed(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-inv1")
    owner, other = g.players[0], g.players[2]
    assert g.inv(owner, location="atrium").status_code == 200
    photo = next(c for c in g.state(owner)["evidence"]["mine"] if c["type"] == "image")
    assert set(photo["content"]["image"]) == {"url", "alt"}
    url = photo["content"]["image"]["url"]
    png_ok(asset(g, owner, url))
    r_no, r_missing = asset(g, other, url), asset(g, other, f"evidence/e{'0' * 16}")
    assert r_no.status_code == 404 and r_missing.status_code == 404
    assert r_no.content == r_missing.content  # 권한 없음과 없는 자산은 같은 응답
    assert asset(g, other, "evidence/ev-atrium-photo").status_code == 404  # 내부 ID 로는 접근 불가
    assert asset(g, owner, "evidence/../../scenario.json").status_code == 404
    assert g.share(owner, photo["ref"]).status_code == 200
    png_ok(asset(g, other, url))  # 공유 후 공용 접근
    # 자동 공개 증거(스모킹건 이미지): 공개 전 비소유자 404, 마감 후 모두 200, 전사(transcript)는 카드에 있다
    g.walk_to("r-inv2")
    finder, nonfinder = g.players[3], g.players[4]
    assert g.inv(finder, location="lab").status_code == 200
    gun = next(c for c in g.state(finder)["evidence"]["mine"] if c["title"] == title_of(g, "ev-smoking-gun"))
    gun_url = gun["content"]["image"]["url"]
    assert gun["content"]["transcript"] and "SENTINEL_EVTRANSCRIPT" in gun["content"]["transcript"]
    png_ok(asset(g, finder, gun_url))
    assert asset(g, nonfinder, gun_url).status_code == 404
    g.step()  # r-inv2 마감 -> 자동 공개
    png_ok(asset(g, nonfinder, gun_url))
    card = next(c for c in g.state(nonfinder)["evidence"]["shared"] if c["title"] == title_of(g, "ev-smoking-gun"))
    assert card["content"]["image"]["url"] == gun_url and card["content"]["transcript"] == gun["content"]["transcript"]


def test_image_alt_text_comes_from_scenario_image_alt(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-inv1")
    s = g.state(g.players[0])
    loc = next(l for l in s["investigation"]["locations"] if l["id"] == "atrium")
    assert loc["image"]["alt"] == "Synthetic atrium preview placeholder"
    assert "image" not in next(l for l in s["investigation"]["locations"] if l["id"] == "vault")  # 이미지 없는 장소
    r = g.inv(g.players[0], location="atrium")
    photo = next(c for c in r.json()["state"]["evidence"]["mine"] if c["type"] == "image")
    assert photo["content"]["image"]["alt"] == "Synthetic plain photo placeholder"
    assert "transcript" not in photo["content"]  # 전사 없는 이미지 증거


def test_card_order_is_room_specific_and_not_scenario_file_order(syn_env):
    """같은 장소의 증거 순서가 시나리오 파일 순서(중요도 암시 가능)를 그대로 따르지 않고, 방마다 다르다."""
    file_order = [title_of(G.create(syn_env, "syn-location", 4, start=False), e) for e in ev_ids_for(
        G.create(syn_env, "syn-location", 4, start=False), "atrium", "r-inv1")]
    seen = set()
    for _ in range(6):
        g = G.create(syn_env, "syn-location", 4)
        g.walk_to("r-inv1")
        assert g.inv(g.players[0], location="atrium").status_code == 200
        seen.add(tuple(mine_titles(g.state(g.players[0]))))
    assert all(sorted(o) == sorted(file_order) for o in seen)
    assert len(seen) > 1 or seen != {tuple(file_order)}
