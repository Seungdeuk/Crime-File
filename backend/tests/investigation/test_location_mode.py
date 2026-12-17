"""location 모드 조사 (계약 §3.2, §3.4): 횟수·재열람·라운드 간 누적·스포일러 차단."""
import json

import pytest

from .helpers import rid


def titles(g, loc, rnd):
    return [e["title"] for e in g.evidence_in(loc, rnd)]


def mine(g, p):
    return g.state(p)["evidence"]["mine"]


def test_state_before_pick_has_no_evidence_info(syn):
    g = syn
    g.goto("r-inv1")
    st = g.state(g.players[0])
    inv = st["investigation"]
    assert inv["mode"] == "location" and inv["chargesTotal"] == 2 and inv["chargesLeft"] == 2
    assert {loc["id"] for loc in inv["locations"]} == {"atrium", "lab", "garden", "vault"}
    for loc in inv["locations"]:
        assert loc["visited"] is False
        assert "cards" not in loc and set(loc) <= {"id", "name", "description", "image", "visited"}
    assert st["evidence"] == {"mine": [], "shared": [], "places": []}
    blob = json.dumps(st, ensure_ascii=False)
    for e in g.variant["evidence"]:
        assert e["title"] not in blob and e["teaser"] not in blob and e["id"] not in blob


def test_pick_gives_all_round_evidence_of_that_location(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    r = g.inv(p, "atrium")
    assert r.status_code == 200 and r.json()["duplicate"] is False
    st = r.json()["state"]
    want = g.evidence_in("atrium", "r-inv1")
    assert len(want) == 4
    assert {c["title"] for c in st["evidence"]["mine"]} == {e["title"] for e in want}
    # 여러 형식(text/chat/record/image)이 한 번에
    assert {c["type"] for c in st["evidence"]["mine"]} == {"text", "chat", "record", "image"}
    assert st["investigation"]["chargesLeft"] == 1
    atrium = next(loc for loc in st["investigation"]["locations"] if loc["id"] == "atrium")
    assert atrium["visited"] is True and "cards" not in atrium
    # 다른 증거(다른 장소·다른 라운드)는 없다
    assert not any(e["title"] in json.dumps(st["evidence"], ensure_ascii=False)
                   for e in g.variant["evidence"] if e["locationId"] != "atrium")
    assert [pl["id"] for pl in st["evidence"]["places"]] == ["atrium"]


def test_card_shapes_are_uniform_and_hide_internals(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    g.inv(p, "atrium")
    g.inv(p, "lab")
    cards = mine(g, p)
    assert cards
    for c in cards:
        assert set(c) == {"ref", "title", "type", "locationId", "locationName", "acquiredRound", "content", "shared"}
        assert c["shared"] is False
        assert c["acquiredRound"] == next(r["title"] for r in g.scen["rounds"] if r["id"] == "r-inv1")
        assert c["ref"].startswith("e") and len(c["ref"]) == 17
    internal = {e["id"] for e in g.variant["evidence"]}
    assert not internal & {c["ref"] for c in cards}
    img = next(c for c in cards if c["type"] == "image")
    assert set(img["content"]) <= {"image", "caption", "transcript"}
    assert img["content"]["image"]["url"] == f"/api/rooms/{g.code}/assets/evidence/{img['ref']}"
    chat = next(c for c in cards if c["type"] == "chat")
    assert all(set(m) <= {"sender", "text", "time"} for m in chat["content"]["messages"])


def test_same_location_twice_is_free(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    first = g.inv(p, "atrium").json()["state"]
    again = g.inv(p, "atrium")
    assert again.status_code == 200 and again.json()["duplicate"] is False
    st = again.json()["state"]
    assert st["investigation"]["chargesLeft"] == 1
    assert st["evidence"]["mine"] == first["evidence"]["mine"]
    assert len(g.q("SELECT 1 FROM location_visits WHERE player_id = ?", p.id)) == 1
    # 무료 재열람 뒤에도 두 번째 장소는 고를 수 있다
    assert g.inv(p, "lab").status_code == 200
    assert g.state(p)["investigation"]["chargesLeft"] == 0


def test_third_location_rejected_nothing_granted(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    assert g.inv(p, "atrium").status_code == 200
    assert g.inv(p, "lab").status_code == 200
    before = (g.my_rows(p), g.q("SELECT * FROM location_visits WHERE player_id = ?", p.id),
              g.q("SELECT version FROM rooms WHERE id = ?", g.room_id))
    r = g.inv(p, "garden")
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
    after = (g.my_rows(p), g.q("SELECT * FROM location_visits WHERE player_id = ?", p.id),
             g.q("SELECT version FROM rooms WHERE id = ?", g.room_id))
    assert before == after
    # 이미 고른 장소는 계속 무료로 볼 수 있다
    assert g.inv(p, "atrium").status_code == 200


def test_choice_cannot_be_undone_or_refunded(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    g.inv(p, "garden")
    assert g.state(p)["investigation"]["chargesLeft"] == 1
    for tail in ("investigate/undo", "investigate/cancel", "me/investigate", "evidence/withdraw", "evidence/unshare"):
        assert g.post(p, tail, {"locationId": "garden"}).status_code in (404, 405)
    assert g.state(p)["investigation"]["chargesLeft"] == 1
    assert len(g.q("SELECT 1 FROM location_visits WHERE player_id = ?", p.id)) == 1


def test_charges_are_per_player(syn):
    g = syn
    g.goto("r-inv1")
    a, b = g.players[0], g.players[1]
    g.inv(a, "atrium")
    g.inv(a, "lab")
    assert g.inv(a, "garden").status_code == 409
    assert g.state(b)["investigation"]["chargesLeft"] == 2
    assert g.inv(b, "garden").status_code == 200
    assert g.state(a)["investigation"]["chargesLeft"] == 0


def test_two_players_same_location_each_get_evidence(syn):
    g = syn
    g.goto("r-inv1")
    a, b, c = g.players[:3]
    g.inv(a, "lab")
    g.inv(b, "lab")
    ta = {x["title"] for x in mine(g, a)}
    tb = {x["title"] for x in mine(g, b)}
    assert ta == tb == set(titles(g, "lab", "r-inv1"))
    assert {x["ref"] for x in mine(g, a)} == {x["ref"] for x in mine(g, b)}  # 같은 방이면 같은 증거는 같은 ref
    assert mine(g, c) == []
    assert g.state(c)["evidence"]["shared"] == []


def test_next_round_repick_costs_one_and_adds_only_new(syn):
    g = syn
    p, other = g.players[0], g.players[1]
    g.goto("r-inv1")
    g.inv(p, "atrium")
    g.inv(p, "garden")
    old = {c["title"] for c in mine(g, p)}
    assert g.state(p)["investigation"]["chargesLeft"] == 0
    g.goto("r-inv2")
    st = g.state(p)
    # 새 라운드: 횟수는 초기화되지만 이번 라운드에 고른 장소는 없다. 이전 증거는 그대로
    assert st["investigation"]["chargesLeft"] == 2
    assert all(not loc["visited"] for loc in st["investigation"]["locations"])
    assert {c["title"] for c in st["evidence"]["mine"]} == old
    # 새 라운드 증거는 조사하기 전에는 없다
    new_titles = set(titles(g, "atrium", "r-inv2"))
    assert new_titles and not new_titles & {c["title"] for c in st["evidence"]["mine"]}
    # 같은 장소 재선택 = 이번 라운드 1회 차감, 새 증거만 추가
    r = g.inv(p, "atrium")
    assert r.status_code == 200
    st = r.json()["state"]
    assert st["investigation"]["chargesLeft"] == 1
    got = [c["title"] for c in st["evidence"]["mine"]]
    assert set(got) == old | new_titles and len(got) == len(set(got))
    assert got[: len(old)] and set(got[: len(old)]) == old  # 이미 가진 증거가 먼저(발견 순서)
    rounds = {c["title"]: c["acquiredRound"] for c in st["evidence"]["mine"]}
    t1 = next(r_["title"] for r_ in g.scen["rounds"] if r_["id"] == "r-inv1")
    t2 = next(r_["title"] for r_ in g.scen["rounds"] if r_["id"] == "r-inv2")
    assert all(rounds[t] == t1 for t in old) and all(rounds[t] == t2 for t in new_titles)
    # 다른 플레이어에게는 영향 없음
    assert g.state(other)["evidence"]["mine"] == []
    # 이전 라운드 전용 장소(vault)는 이번 라운드에 고를 수 없다
    assert g.inv(p, "vault").status_code == 404
    assert g.inv(p, "roof").status_code == 200


def test_unknown_or_out_of_round_location_404(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    for loc in ("roof", "nope", "ATRIUM", "../x", "a" * 64):
        r = g.inv(p, loc)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", loc
    assert g.inv(p, "a" * 65).status_code == 400
    assert g.state(p)["investigation"]["chargesLeft"] == 2
    assert g.my_rows(p) == []


@pytest.mark.parametrize("body", [{}, {"evidenceRef": "e" + "0" * 16}, {"locationId": "atrium", "evidenceRef": "e" + "0" * 16},
                                  {"locationId": None, "evidenceRef": None}])
def test_wrong_mode_or_malformed_body_400(syn, body):
    g = syn
    g.goto("r-inv1")
    r = g.post(g.players[0], "investigate", body)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"
    assert g.state(g.players[0])["investigation"]["chargesLeft"] == 2


def test_bad_types_and_extra_fields_rejected(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    assert g.post(p, "investigate", {"locationId": 5}).status_code == 422
    assert g.post(p, "investigate", {"locationId": "atrium", "extra": 1}).status_code == 422
    assert g.client.post(f"/api/rooms/{g.code}/investigate", json={"locationId": "atrium"}, headers=p.h).status_code == 422
    assert g.my_rows(p) == []


def test_stage_and_membership_gates(syn):
    g = syn
    p = g.players[0]
    # role_read 단계
    r = g.inv(p, "atrium")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_investigation_stage"
    g.goto("r-talk1")
    assert g.inv(p, "atrium").json()["error"]["code"] == "not_investigation_stage"
    g.goto("r-inv1")
    assert g.client.post(f"/api/rooms/{g.code}/investigate", json={"requestId": rid(), "locationId": "atrium"}).status_code == 401
    # revote 하위 단계 / 결과 단계
    g.goto("r-vote", sub="revote")
    assert g.inv(p, "atrium").json()["error"]["code"] == "not_investigation_stage"
    g.goto("r-vote", status="RESULT")
    assert g.inv(p, "atrium").json()["error"]["code"] == "not_investigation_stage"
    assert g.my_rows(p) == []


def test_investigation_dto_only_in_investigation_stage(syn):
    g = syn
    p = g.players[0]
    assert "investigation" not in g.state(p)
    g.goto("r-inv1")
    assert "investigation" in g.state(p)
    g.goto("r-talk1")
    st = g.state(p)
    assert "investigation" not in st and "evidence" in st


def test_paused_blocks_investigate(syn):
    g = syn
    g.goto("r-inv1")
    g.pause()
    p = g.players[0]
    r = g.inv(p, "atrium")
    assert r.status_code == 409 and r.json()["error"]["code"] == "paused"
    assert g.my_rows(p) == [] and g.q("SELECT * FROM location_visits") == []
    g.unpause()
    assert g.inv(p, "atrium").status_code == 200


def test_locdetail_and_preview_urls_only_when_allowed(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    st = g.state(p)
    for loc in st["investigation"]["locations"]:
        if loc["id"] in ("atrium", "lab", "garden"):
            assert loc["image"]["url"] == f"/api/rooms/{g.code}/assets/locprev/{loc['id']}"
            assert loc["image"]["alt"]
        else:
            assert "image" not in loc
    assert st["evidence"]["places"] == []
    g.inv(p, "atrium")
    places = g.state(p)["evidence"]["places"]
    assert [pl["id"] for pl in places] == ["atrium"]
    assert places[0]["detailImage"]["url"] == f"/api/rooms/{g.code}/assets/locdetail/atrium"
    g.inv(p, "garden")  # 상세 이미지가 없는 장소
    places = g.state(p)["evidence"]["places"]
    assert [pl["id"] for pl in places] == ["atrium", "garden"] and "detailImage" not in places[1]
    # 다른 플레이어의 places 에는 없다
    assert g.state(g.players[1])["evidence"]["places"] == []


def test_discovery_order_is_stable_and_not_file_order(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    g.inv(p, "lab")
    g.inv(p, "atrium")
    cards = mine(g, p)
    locs = [c["locationId"] for c in cards]
    assert locs == sorted(locs, key=lambda x: ["lab", "atrium"].index(x))  # 고른 순서대로 묶임
    assert [c["ref"] for c in mine(g, p)] == [c["ref"] for c in cards]  # 재조회해도 같은 순서
