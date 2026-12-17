"""evidence 모드(EP.00 호환): 봉인 카드·횟수·무료 재열람·ref 불투명성."""
import json

from app.services.refs import display_order_key

from .helpers import rid


def cards_of(st, loc):
    return next(x for x in st["investigation"]["locations"] if x["id"] == loc)["cards"]


def test_sealed_cards_shape_and_scope(ep):
    g = ep
    g.goto("r-inv1")
    p = g.players[0]
    st = g.state(p)
    inv = st["investigation"]
    assert inv["mode"] == "evidence" and inv["chargesTotal"] == 2 and inv["chargesLeft"] == 2
    assert [x["id"] for x in inv["locations"]] == ["counter", "storage"]
    shown = []
    for loc in inv["locations"]:
        assert loc["visited"] is False
        for c in loc["cards"]:
            assert set(c) == {"ref", "title", "teaser", "opened"} and c["opened"] is False
            shown.append(c["title"])
    want = {e["title"] for e in g.variant["evidence"] if "r-inv1" in e["availableRounds"]}
    assert set(shown) == want  # 이번 라운드 대상만 (r-inv2 전용 증거 없음)
    blob = json.dumps(st, ensure_ascii=False)
    for e in g.variant["evidence"]:
        assert e["id"] not in blob
        if "r-inv1" not in e["availableRounds"]:
            assert e["title"] not in blob
    assert st["evidence"] == {"mine": [], "shared": [], "places": []}


def test_card_order_is_room_specific_shuffle(ep):
    g = ep
    g.goto("r-inv2")
    st = g.state(g.players[0])
    for loc in st["investigation"]["locations"]:
        refs = [c["ref"] for c in loc["cards"]]
        ids = [e["id"] for e in sorted(g.evidence_in(loc["id"], "r-inv2"), key=lambda e: display_order_key(g.ctx, g.room_id, e["id"]))]
        assert refs == [g.ref(i) for i in ids]
    # 두 플레이어가 같은 순서를 본다(방 고정) 
    st2 = g.state(g.players[1])
    assert st["investigation"] == st2["investigation"]


def test_refs_are_opaque_and_room_specific(mk_ep):
    g1, g2 = mk_ep(), mk_ep()
    g1.goto("r-inv1")
    g2.goto("r-inv1")
    r1 = {c["ref"] for loc in g1.state(g1.players[0])["investigation"]["locations"] for c in loc["cards"]}
    r2 = {c["ref"] for loc in g2.state(g2.players[0])["investigation"]["locations"] for c in loc["cards"]}
    assert r1 and not r1 & r2
    ids = {e["id"] for e in g1.variant["evidence"]}
    assert not (r1 | r2) & ids
    # 다른 방의 ref 는 쓸 수 없다
    some = next(iter(r2))
    r = g1.inv(g1.players[0], ref=some)
    assert r.status_code == 404
    assert g1.my_rows(g1.players[0]) == []


def test_open_charges_and_free_reopen(ep):
    g = ep
    g.goto("r-inv1")
    p = g.players[0]
    k = g.ref("ev-key-log")
    r = g.inv(p, ref=k)
    assert r.status_code == 200 and r.json()["duplicate"] is False
    st = r.json()["state"]
    assert st["investigation"]["chargesLeft"] == 1
    assert [c["title"] for c in st["evidence"]["mine"]] == [g.ev("ev-key-log")["title"]]
    assert next(c for c in cards_of(st, "counter") if c["ref"] == k)["opened"] is True
    # 다시 열기는 무료
    r = g.inv(p, ref=k)
    assert r.status_code == 200 and r.json()["state"]["investigation"]["chargesLeft"] == 1
    assert len(g.my_rows(p)) == 1
    assert g.inv(p, ref=g.ref("ev-glass-log")).status_code == 200
    assert g.state(p)["investigation"]["chargesLeft"] == 0
    # 3번째는 거절, 아무것도 추가되지 않음
    for_ = [e for e in g.variant["evidence"] if "r-inv1" in e["availableRounds"] and e["id"] not in ("ev-key-log", "ev-glass-log")]
    assert for_
    r = g.inv(p, ref=g.ref(for_[0]["id"]))
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
    assert len(g.my_rows(p)) == 2
    # 이미 연 것은 계속 무료
    assert g.inv(p, ref=k).status_code == 200


def test_charges_per_player_and_round(ep):
    g = ep
    a, b = g.players[:2]
    g.goto("r-inv1")
    g.inv(a, ref=g.ref("ev-key-log"))
    g.inv(a, ref=g.ref("ev-glass-log"))
    assert g.state(b)["investigation"]["chargesLeft"] == 2
    assert g.inv(b, ref=g.ref("ev-key-log")).status_code == 200
    assert g.state(b)["evidence"]["mine"][0]["title"] == g.ev("ev-key-log")["title"]
    g.goto("r-inv2")
    st = g.state(a)
    assert st["investigation"]["chargesLeft"] == 2
    cards = [c for loc in st["investigation"]["locations"] for c in loc["cards"]]
    assert next(c for c in cards if c["ref"] == g.ref("ev-key-log"))["opened"] is True  # 이전 라운드에 연 카드는 열린 채
    # 이전 라운드에 연 카드는 이번 라운드에서도 무료
    assert g.inv(a, ref=g.ref("ev-key-log")).status_code == 200
    assert g.state(a)["investigation"]["chargesLeft"] == 2
    # 새 카드 2장 가능, 3번째 거절
    assert g.inv(a, ref=g.ref("ev-scoresheet")).status_code == 200
    assert g.inv(a, ref=g.ref("ev-chat-runner")).status_code == 200
    assert g.inv(a, ref=g.ref("ev-host-script")).json()["error"]["code"] == "no_charges"
    assert len(g.state(a)["evidence"]["mine"]) == 4


def test_not_available_this_round_is_404_without_charge(ep):
    g = ep
    g.goto("r-inv1")
    p = g.players[0]
    for eid in ("ev-scoresheet", "ev-chat-runner", "ev-photo-shelf", "ev-host-script"):  # r-inv2 전용
        r = g.inv(p, ref=g.ref(eid))
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", eid
    for bad in ("", "x", "e" + "0" * 16, "E" + "0" * 16, "ev-key-log", "e" + "0" * 15, "e" + "0" * 17):
        assert g.inv(p, ref=bad).status_code in (400, 404), bad
    assert g.state(p)["investigation"]["chargesLeft"] == 2 and g.my_rows(p) == []


def test_wrong_mode_body_400(ep):
    g = ep
    g.goto("r-inv1")
    p = g.players[0]
    for body in ({"locationId": "counter"}, {}, {"locationId": "counter", "evidenceRef": g.ref("ev-key-log")}):
        r = g.post(p, "investigate", body)
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"
    assert g.my_rows(p) == [] and g.state(p)["investigation"]["chargesLeft"] == 2


def test_image_evidence_url_and_places(ep):
    g = ep
    g.goto("r-inv2")
    p = g.players[0]
    ref = g.ref("ev-photo-shelf")
    st = g.inv(p, ref=ref).json()["state"]
    card = st["evidence"]["mine"][0]
    assert card["type"] == "image"
    assert card["content"]["image"]["url"] == f"/api/rooms/{g.code}/assets/evidence/{ref}"
    assert "private/" not in json.dumps(st) and "ep00-photo" not in json.dumps(st)
    assert [pl["id"] for pl in st["evidence"]["places"]] == ["storage"]  # 증거를 연 장소
    assert g.state(g.players[1])["evidence"]["places"] == []


def test_ep00_other_players_never_see_my_cards(ep):
    g = ep
    g.goto("r-inv1")
    a, b = g.players[:2]
    g.inv(a, ref=g.ref("ev-key-log"))
    sb = g.state(b)
    assert sb["evidence"]["mine"] == [] and sb["evidence"]["shared"] == []
    cards = [c for loc in sb["investigation"]["locations"] for c in loc["cards"]]
    assert all(c["opened"] is False for c in cards)
    host_state = g.state(g.host if hasattr(g, "host") else g.players[0])
    assert len(host_state["evidence"]["mine"]) == 1
    # 같은 방의 호스트(=players[0])도 남의 것은 못 본다
    g.inv(b, ref=g.ref("ev-glass-log"))
    assert [c["title"] for c in g.state(a)["evidence"]["mine"]] == [g.ev("ev-key-log")["title"]]
