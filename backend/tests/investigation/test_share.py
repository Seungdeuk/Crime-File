"""증거 공유 (계약 §3.3): 비가역·멱등·내 증거만."""
import json

from .helpers import rid


def pick(g, p, loc="atrium", rnd="r-inv1"):
    g.goto(rnd)
    assert g.inv(p, loc).status_code == 200
    return g.state(p)["evidence"]["mine"]


def test_share_makes_card_visible_to_everyone(syn):
    g = syn
    a, b = g.players[:2]
    mine = pick(g, a)
    ref = mine[0]["ref"]
    r = g.share(a, ref)
    assert r.status_code == 200 and r.json()["duplicate"] is False
    sa = r.json()["state"]
    assert [c["ref"] for c in sa["evidence"]["shared"]] == [ref]
    assert next(c for c in sa["evidence"]["mine"] if c["ref"] == ref)["shared"] is True
    assert all(c["shared"] is False for c in sa["evidence"]["mine"] if c["ref"] != ref)
    sb = g.state(b)
    assert [c["ref"] for c in sb["evidence"]["shared"]] == [ref]
    assert sb["evidence"]["mine"] == []
    c = sb["evidence"]["shared"][0]
    assert set(c) == {"ref", "title", "type", "locationId", "locationName", "acquiredRound", "content", "shared"}
    assert c["shared"] is True
    # 누가 공개했는지 알 수 있는 값은 없다
    blob = json.dumps(sb["evidence"])
    assert a.id not in blob and a.nick not in blob
    assert "sharedBy" not in blob
    # 공유되지 않은 같은 장소의 다른 증거는 b 에게 없다
    assert len(sb["evidence"]["shared"]) == 1


def test_shared_card_acquired_round_for_non_owner_is_shared_round(syn):
    g = syn
    a, b = g.players[:2]
    ref = pick(g, a)[0]["ref"]
    g.goto("r-talk1")
    assert g.share(a, ref).status_code == 200
    t_talk = next(r["title"] for r in g.scen["rounds"] if r["id"] == "r-talk1")
    t_inv = next(r["title"] for r in g.scen["rounds"] if r["id"] == "r-inv1")
    assert g.state(b)["evidence"]["shared"][0]["acquiredRound"] == t_talk
    assert g.state(a)["evidence"]["shared"][0]["acquiredRound"] == t_inv  # 내가 발견한 라운드


def test_share_requires_own_evidence(syn):
    g = syn
    a, b = g.players[:2]
    mine = pick(g, a)
    ref = mine[0]["ref"]
    assert g.share(b, ref).status_code == 404  # 남의 증거
    assert g.share(b, g.ref("ev-lab-alibi")).status_code == 404  # 아직 조사하지 않은 실제 증거
    for bad in ("e" + "0" * 16, "nope", "ev-atrium-note", "", "E" * 17):
        r = g.share(a, bad)
        assert r.status_code in (400, 404) and (r.status_code == 400 or r.json()["error"]["code"] == "not_found"), bad
    # 응답이 같다 (존재 여부 비노출)
    r1 = g.share(b, ref)
    r2 = g.share(b, "e" + "1" * 16)
    assert (r1.status_code, r1.json()) == (r2.status_code, r2.json())
    assert g.q("SELECT * FROM shared_evidence") == []
    # 공유되어도 b 가 직접 공유할 수는 없다 (내가 조사해서 가진 것만)
    assert g.share(a, ref).status_code == 200
    assert g.share(b, ref).status_code == 404


def test_share_idempotent_and_irrevocable(syn):
    g = syn
    a, b = g.players[:2]
    ref = pick(g, a)[0]["ref"]
    rq = rid()
    r1 = g.share(a, ref, request_id=rq)
    r2 = g.share(a, ref, request_id=rq)
    assert r1.status_code == r2.status_code == 200 and r2.json()["duplicate"] is True
    # 다른 requestId 로 다시 공유해도 성공, 행은 하나
    r3 = g.share(a, ref)
    assert r3.status_code == 200 and r3.json()["duplicate"] is False
    rows = g.q("SELECT * FROM shared_evidence")
    assert len(rows) == 1 and rows[0]["shared_by_player_id"] == a.id
    v = g.q("SELECT version FROM rooms WHERE id = ?", g.room_id)[0]["version"]
    assert g.share(a, ref).status_code == 200
    assert g.q("SELECT version FROM rooms WHERE id = ?", g.room_id)[0]["version"] == v  # 변화 없는 재전송은 버전 불변
    # 회수 API 없음
    for tail in ("evidence/unshare", "evidence/withdraw", "evidence/hide", "evidence/delete"):
        assert g.post(a, tail, {"evidenceRef": ref}).status_code in (404, 405)
    for m in ("delete", "put", "patch"):
        assert getattr(g.client, m)(f"/api/rooms/{g.code}/evidence/share", headers=a.h).status_code in (404, 405)
    assert len(g.state(b)["evidence"]["shared"]) == 1


def test_same_request_id_different_ref_conflicts(syn):
    g = syn
    a = g.players[0]
    mine = pick(g, a)
    rq = rid()
    assert g.share(a, mine[0]["ref"], request_id=rq).status_code == 200
    r = g.share(a, mine[1]["ref"], request_id=rq)
    assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_key_reuse"
    assert len(g.q("SELECT * FROM shared_evidence")) == 1


def test_shared_order_is_sharing_order(syn):
    g = syn
    a, b = g.players[:2]
    mine = pick(g, a)
    order = [mine[2]["ref"], mine[0]["ref"], mine[3]["ref"]]
    for ref in order:
        g.clock.advance(10)
        assert g.share(a, ref).status_code == 200
    assert [c["ref"] for c in g.state(b)["evidence"]["shared"]] == order
    assert [c["ref"] for c in g.state(a)["evidence"]["shared"]] == order


def test_share_stage_rules(syn):
    g = syn
    a = g.players[0]
    mine = pick(g, a)
    refs = [c["ref"] for c in mine]
    # 조사 단계 OK, 토론 OK
    assert g.share(a, refs[0]).status_code == 200
    g.goto("r-talk1")
    assert g.share(a, refs[1]).status_code == 200
    # 재토론 OK
    g.goto("r-vote", sub="revote_discussion")
    assert g.share(a, refs[2]).status_code == 200
    # 투표·재투표·결과·다른 단계 거절
    g.goto("r-vote")
    r = g.share(a, refs[3])
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_share_stage"
    g.goto("r-vote", sub="revote")
    assert g.share(a, refs[3]).status_code == 409
    g.goto("r-vote", status="RESULT")
    assert g.share(a, refs[3]).status_code == 409
    g.goto("r-brief")
    assert g.share(a, refs[3]).status_code == 409
    # 일시정지
    g.goto("r-talk1")
    g.pause()
    r = g.share(a, refs[3])
    assert r.status_code == 409 and r.json()["error"]["code"] == "paused"
    assert len(g.q("SELECT * FROM shared_evidence")) == 3


def test_shared_image_card_and_asset_for_others(syn):
    g = syn
    a, b = g.players[:2]
    pick(g, a)
    img = next(c for c in g.state(a)["evidence"]["mine"] if c["type"] == "image")
    url = img["content"]["image"]["url"]
    assert g.client.get(url, headers=b.h).status_code == 404
    g.share(a, img["ref"])
    assert g.client.get(url, headers=b.h).status_code == 200
    assert g.state(b)["evidence"]["shared"][0]["content"]["image"]["url"] == url
