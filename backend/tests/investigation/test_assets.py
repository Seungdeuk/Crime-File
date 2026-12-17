"""이미지 접근 (계약 §3.5): 종류별 열람 조건, 균일 404, 헤더, 경로 재검증, 방/플레이어 격리."""
import json
from contextlib import closing

import pytest

from app.services.asset_access import can_view_asset
from app.services.refs import private_update_ref

from .helpers import PNG, rid


def url(g, kind, key=None):
    return f"/api/rooms/{g.code}/assets/{kind}" + (f"/{key}" if key else "")


def fetch(g, p, kind, key=None):
    return g.client.get(url(g, kind, key), headers=p.h if p else {})


def sig(r):
    return (r.status_code, r.text, r.headers.get("content-type"), r.headers.get("cache-control"))


def who_is(g, char):
    return next(p for p in g.players if g.state(p)["you"]["characterId"] == char)


def ok(r):
    assert r.status_code == 200, (r.status_code, r.text)
    assert r.content[:8] == PNG
    assert r.headers["content-type"] == "image/png"
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "content-disposition" not in r.headers
    return r


def assert_404(r, ref):
    assert sig(r) == sig(ref), (r.status_code, r.text)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


@pytest.fixture
def nf(syn):
    """균일한 404 의 기준 응답 (존재하지 않는 kind)."""
    return fetch(syn, syn.players[0], "nothing", "x")


def test_lobby_denies_everything(mk_syn):
    g = mk_syn(5, start=False)
    for kind, key in (("victim", None), ("briefing", None), ("sitemap", None), ("round", "r-brief"), ("locprev", "atrium")):
        assert fetch(g, g.players[0], kind, key).status_code == 404, kind


def test_public_start_images(syn, nf):
    g = syn
    p = g.players[1]
    for kind in ("victim", "briefing", "sitemap"):
        ok(fetch(g, p, kind))
        ok(fetch(g, g.players[0], kind))
    for loc in ("atrium", "lab", "garden"):
        ok(fetch(g, p, "locprev", loc))
    assert_404(fetch(g, p, "locprev", "vault"), nf)  # 이미지가 없는 장소
    assert_404(fetch(g, p, "locprev", "nope"), nf)
    assert_404(fetch(g, p, "victim", "x"), nf)  # key 가 필요 없는 종류에 key
    assert fetch(g, None, "victim").status_code == 401


def test_round_image_requires_reaching_round(syn, nf):
    g = syn
    p = g.players[0]
    assert_404(fetch(g, p, "round", "r-brief"), nf)  # 아직 role_read
    g.goto("r-brief")
    ok(fetch(g, p, "round", "r-brief"))
    g.goto("r-inv1")
    ok(fetch(g, p, "round", "r-brief"))  # 지난 라운드도 계속 열람
    assert_404(fetch(g, p, "round", "r-inv1"), nf)  # 이미지가 없는 라운드
    assert_404(fetch(g, p, "round", "nope"), nf)


def test_locdetail_requires_own_visit(syn, nf):
    g = syn
    g.goto("r-inv1")
    a, b, c = g.players[:3]
    assert_404(fetch(g, a, "locdetail", "atrium"), nf)
    g.inv(a, "atrium")
    ok(fetch(g, a, "locdetail", "atrium"))
    assert_404(fetch(g, b, "locdetail", "atrium"), nf)
    assert_404(fetch(g, a, "locdetail", "lab"), nf)  # 고르지 않은 장소
    # 같은 장소를 고른 b 도 자신의 선택 뒤에는 열람
    g.inv(b, "atrium")
    ok(fetch(g, b, "locdetail", "atrium"))
    assert_404(fetch(g, c, "locdetail", "atrium"), nf)
    # 상세 이미지가 없는 장소는 골라도 404
    g.inv(a, "garden")
    assert_404(fetch(g, a, "locdetail", "garden"), nf)
    # 다음 라운드에도 유지
    g.goto("r-inv2")
    ok(fetch(g, a, "locdetail", "atrium"))


def test_locdetail_via_held_evidence_only(syn, nf):
    """location_visits 행이 없어도 그 장소의 증거를 가지면 열람 (계약 표)."""
    g = syn
    g.goto("r-inv1")
    a = g.players[0]
    ev = g.evidence_in("lab", "r-inv1")[0]
    with closing(g.ctx.connect()) as c:
        c.execute("INSERT INTO investigations (room_id, player_id, evidence_id, location_id, round_id, created_at) VALUES (?,?,?,?,?,?)",
                  (g.room_id, a.id, ev["id"], "lab", "r-inv1", 1))
    ok(fetch(g, a, "locdetail", "lab"))
    assert_404(fetch(g, g.players[1], "locdetail", "lab"), nf)
    # 공용 증거함에만 있는 증거는 장소 상세를 열어주지 않는다
    with closing(g.ctx.connect()) as c:
        other = g.evidence_in("atrium", "r-inv1")[0]
        c.execute("INSERT INTO shared_evidence (room_id, evidence_id, shared_by_player_id, round_id, created_at) VALUES (?,?,?,?,?)",
                  (g.room_id, other["id"], None, "r-inv1", 1))
    assert_404(fetch(g, a, "locdetail", "atrium"), nf)


def test_private_update_image_owner_and_round(syn, nf):
    g = syn
    alpha = who_is(g, "alpha")
    pu = lambda uid: private_update_ref(g.ctx, g.room_id, uid)  # 개인 정보 URL 키는 방별 불투명 ref
    others = [p for p in g.players if p.id != alpha.id]
    g.goto("r-inv1")
    assert_404(fetch(g, alpha, "pu", pu("pu-hidden-twist")), nf)  # 아직 r-talk1 에 도달 전
    g.goto("r-talk1")
    ok(fetch(g, alpha, "pu", pu("pu-hidden-twist")))
    for p in others:
        assert_404(fetch(g, p, "pu", pu("pu-hidden-twist")), nf)
    assert_404(fetch(g, alpha, "pu", pu("pu-bravo-extra")), nf)  # 다른 역할의 것 / 이미지 없음
    g.goto("r-vote")
    ok(fetch(g, alpha, "pu", pu("pu-hidden-twist")))

    # 원본 시나리오 ID 로는 열리지 않는다 (소유자도)
    assert_404(fetch(g, alpha, "pu", "pu-hidden-twist"), nf)

def test_evidence_image_owner_shared_and_opaque(syn, nf):
    g = syn
    g.goto("r-inv1")
    a, b = g.players[:2]
    g.inv(a, "atrium")
    img = next(c for c in g.state(a)["evidence"]["mine"] if c["type"] == "image")
    ref = img["ref"]
    ok(fetch(g, a, "evidence", ref))
    assert_404(fetch(g, b, "evidence", ref), nf)
    assert_404(fetch(g, a, "evidence", "ev-atrium-photo"), nf)  # 내부 ID 로는 불가
    # 이미지가 아닌 증거의 ref
    txt = next(c for c in g.state(a)["evidence"]["mine"] if c["type"] == "text")
    assert_404(fetch(g, a, "evidence", txt["ref"]), nf)
    # 조사하지 않은 이미지 증거(ref 를 알아도) / 아직 없는 증거
    assert_404(fetch(g, a, "evidence", g.ref("ev-smoking-gun")), nf)
    assert_404(fetch(g, a, "evidence", "e" + "0" * 16), nf)
    g.share(a, ref)
    for p in g.players:
        ok(fetch(g, p, "evidence", ref))


def test_truth_and_ending_only_when_finished(syn, nf):
    g = syn
    p = g.players[0]
    for st in ("RUNNING", "RESULT"):
        g.goto("r-vote", status=st)
        for kind, key in (("truth", None), ("truth", "alpha"), ("ending", "alpha")):
            assert_404(fetch(g, p, kind, key), nf)
    g.goto("r-vote", status="FINISHED")
    for q in g.players:
        ok(fetch(g, q, "truth"))
        ok(fetch(g, q, "truth", "alpha"))
        ok(fetch(g, q, "ending", "alpha"))
        ok(fetch(g, q, "ending", "bravo"))
        assert_404(fetch(g, q, "ending", "charlie"), nf)  # 엔딩 이미지가 없는 캐릭터
        assert_404(fetch(g, q, "ending", "zulu"), nf)
        assert_404(fetch(g, q, "truth", "zulu"), nf)


def test_host_has_no_extra_access(syn, nf):
    g = syn
    host, b = g.players[0], g.players[1]
    g.goto("r-inv1")
    g.inv(b, "atrium")
    img = next(c for c in g.state(b)["evidence"]["mine"] if c["type"] == "image")
    assert_404(fetch(g, host, "evidence", img["ref"]), nf)
    assert_404(fetch(g, host, "locdetail", "atrium"), nf)
    assert_404(fetch(g, host, "truth"), nf)
    g.goto("r-talk1")
    for p in g.players:
        if g.state(p)["you"]["characterId"] != "alpha":
            assert_404(fetch(g, p, "pu", "pu-hidden-twist"), nf)


def test_room_and_auth_isolation(mk_syn):
    g1, g2 = mk_syn(), mk_syn()
    g1.goto("r-inv1")
    g2.goto("r-inv1")
    a1, a2 = g1.players[0], g2.players[0]
    g1.inv(a1, "atrium")
    img = next(c for c in g1.state(a1)["evidence"]["mine"] if c["type"] == "image")
    g1.share(a1, img["ref"])
    ok(fetch(g1, g1.players[1], "evidence", img["ref"]))
    assert fetch(g1, a2, "victim").status_code == 401  # 다른 방 토큰
    assert fetch(g2, a1, "victim").status_code == 401
    assert fetch(g1, None, "evidence", img["ref"]).status_code == 401
    bad = g1.client.get(url(g1, "victim"), headers={"Authorization": "Bearer nonsense"})
    assert bad.status_code == 401
    # 같은 증거라도 방마다 ref 가 달라서 다른 방에서는 열리지 않는다
    for p in g2.players:
        assert fetch(g2, p, "evidence", img["ref"]).status_code == 404


TRAVERSAL = ["..", "../..", "%2e%2e", "..%2f..%2fscenario.json", "..%5cscenario.json", "%252e%252e%252f", "x%00", "x%0a",
             "private/truth.png", "private%2Ftruth.png", "a" * 300, "%E2%80%AE", "~", "*", "x;y=1", "x y", "ATRIUM", "atrium."]


@pytest.mark.parametrize("kind", ["locprev", "locdetail", "evidence", "pu", "round", "ending", "truth"])
def test_odd_keys_are_uniform_404(syn, nf, kind):
    g = syn
    g.goto("r-inv1")
    a = g.players[0]
    g.inv(a, "atrium")
    for key in TRAVERSAL:
        r = g.client.get(f"/api/rooms/{g.code}/assets/{kind}/{key}", headers=a.h)
        assert r.status_code == 404, (kind, key, r.status_code)
        assert r.content[:4] != PNG[:4]
        assert "image" not in r.headers.get("content-type", "")
    for tail in ("", "/", "//", "/a/b/c", "/victim/x/y", f"/{kind}/", f"/{kind}//"):
        r = g.client.get(f"/api/rooms/{g.code}/assets{tail}", headers=a.h)
        assert r.status_code in (404, 405), (tail, r.status_code)
        assert "image" not in r.headers.get("content-type", "")


def test_old_evidence_image_route_is_gone(syn):
    g = syn
    g.goto("r-inv1")
    a = g.players[0]
    g.inv(a, "atrium")
    for eid in ("ev-atrium-photo", g.ref("ev-atrium-photo")):
        r = g.client.get(f"/api/rooms/{g.code}/evidence/{eid}/image", headers=a.h)
        assert r.status_code == 404 and "image" not in r.headers.get("content-type", "")


def test_only_get_is_allowed(syn):
    g = syn
    a = g.players[0]
    for m in ("post", "put", "delete", "patch"):
        r = getattr(g.client, m)(url(g, "victim"), headers=a.h)
        assert r.status_code in (404, 405)
        assert "image" not in r.headers.get("content-type", "")


def test_content_type_allowlist_and_path_revalidation(syn, monkeypatch, nf):
    import app.api.assets as api_assets
    g = syn
    a = g.players[0]
    ok(fetch(g, a, "victim"))
    monkeypatch.setattr(api_assets, "_IMAGE_TYPES", {".jpg": "image/jpeg"})
    assert_404(fetch(g, a, "victim"), nf)  # 허용 목록에 없는 확장자는 읽지 않는다
    monkeypatch.undo()
    calls = []
    from app.scenario.issues import error
    monkeypatch.setattr(api_assets, "check_asset_ref",
                        lambda base, rel, folder, label: calls.append((rel, folder)) or error("ASSET_PATH_ESCAPE", label, "x"))
    assert_404(fetch(g, a, "victim"), nf)  # 경로 재검증이 실패하면 읽지 않는다
    assert calls == [("public/victim.png", "public")]
    monkeypatch.undo()
    g.goto("r-inv1")
    g.inv(a, "atrium")
    calls.clear()
    monkeypatch.setattr(api_assets, "check_asset_ref", lambda base, rel, folder, label: calls.append((rel, folder)) or None)
    ok(fetch(g, a, "locdetail", "atrium"))
    ref = next(c for c in g.state(a)["evidence"]["mine"] if c["type"] == "image")["ref"]
    ok(fetch(g, a, "evidence", ref))
    assert ("private/loc-atrium-detail.png", "private") in calls
    assert all(folder == ("public" if rel.startswith("public/") else "private") for rel, folder in calls)


def test_route_reads_only_after_can_view_asset(syn, monkeypatch, nf):
    import app.api.assets as api_assets
    g = syn
    a = g.players[0]
    ok(fetch(g, a, "victim"))
    monkeypatch.setattr(api_assets, "can_view_asset", lambda *args, **kw: False)
    assert_404(fetch(g, a, "victim"), nf)


def test_can_view_asset_unit_cases(syn):
    g = syn
    a = g.players[0]
    with closing(g.ctx.connect()) as c:
        f = lambda ref, p=a.id: can_view_asset(c, g.ctx, p, g.room_id, ref)  # noqa: E731
        assert f("victim") and f("victim:") and f("sitemap:") and f("locprev:atrium")
        for bad in ("", ":", "victim:x", "poster", "portrait:alpha", "evidence", "evidence:", "evidence:ev-atrium-photo",
                    "locprev:", "round:", "private/victim.png", "VICTIM:", "victim: ", "truth:zulu", "x" * 100,
                    "evidence-x:ev-atrium-photo", "locdetail:atrium"):
            assert f(bad) is False, bad
        assert f("victim", "nobody") is False
        assert can_view_asset(c, g.ctx, a.id, "no-such-room", "victim") is False
        assert can_view_asset(c, g.ctx, a.id, g.room_id, None) is False  # type: ignore[arg-type]


def collect_urls(o, out=None):
    out = [] if out is None else out
    if isinstance(o, dict):
        if "url" in o and isinstance(o["url"], str):
            out.append(o["url"])
        for v in o.values():
            collect_urls(v, out)
    elif isinstance(o, list):
        for v in o:
            collect_urls(v, out)
    return out


def test_every_emitted_image_url_is_viewable_by_that_viewer(syn):
    g = syn
    steps = [("r-read", None), ("r-brief", None), ("r-inv1", "atrium"), ("r-inv1", "lab"), ("r-talk1", None), ("r-inv2", "roof"),
             ("r-vote", None)]
    seen_kinds = set()
    for rnd, loc in steps:
        g.goto(rnd)
        if loc:
            g.inv(g.players[0], loc)
        for p in g.players:
            st = g.state(p)
            for u in collect_urls(st):
                assert u.startswith(f"/api/rooms/{g.code}/assets/"), u
                r = g.client.get(u, headers=p.h)
                assert r.status_code == 200, (rnd, u)
                seen_kinds.add(u.split("/assets/")[1].split("/")[0])
    assert {"victim", "briefing", "sitemap", "round", "locprev", "locdetail", "evidence"} <= seen_kinds


def test_images_dto_content_and_visibility(syn):
    g = syn
    p = g.players[0]
    st = g.state(p)
    im = st["images"]
    assert set(im) == {"victimPortrait", "briefing", "siteMap"}  # r-read 에는 라운드 이미지가 없다
    assert im["victimPortrait"] == {"url": f"/api/rooms/{g.code}/assets/victim", "alt": "Synthetic victim portrait placeholder"}
    g.goto("r-brief")
    assert g.state(p)["images"]["rounds"] == [{"roundId": "r-brief", "image": {
        "url": f"/api/rooms/{g.code}/assets/round/r-brief", "alt": "Synthetic round image placeholder"}}]
    blob = json.dumps(g.state(p))
    assert "public/" not in blob and "private/" not in blob and ".png" not in blob


def test_images_dto_absent_in_lobby(mk_syn):
    g = mk_syn(5, start=False)
    assert "images" not in g.state(g.players[0])


def test_suspect_portrait_kind(mk_syn):
    """Phase 4: 공개 players[].portrait. 시작 전 404·필드 없음, 시작 후 참가자만, 타 방·무인증 404, 경로/ID 비노출."""
    g = mk_syn(5, start=False)
    h = g.players[0]
    assert all("portrait" not in p for p in g.state(h)["players"])
    for p in g.players:
        assert g.post(p, "ready", {"ready": True}).status_code == 200
    assert g.post(h, "start").status_code == 200
    nf = fetch(g, h, "nothing", "x")
    with_portrait = [p for p in g.state(h)["players"] if "portrait" in p]
    assert len(with_portrait) == 1  # syn 시나리오는 alpha 만 초상화가 있다
    pt = with_portrait[0]["portrait"]
    assert set(pt) <= {"url", "alt"} and "/assets/portrait/" in pt["url"]
    assert "alpha" not in pt["url"] and "portrait-alpha" not in pt["url"] and ".png" not in pt["url"]
    for p in g.players:  # 방 참가자 모두 열람
        ok(g.client.get(pt["url"], headers=p.h))
    assert g.client.get(pt["url"]).status_code == 401
    key = pt["url"].rsplit("/", 1)[1]
    assert_404(fetch(g, h, "portrait", "alpha"), nf)  # 캐릭터 ID 로는 열리지 않는다
    assert_404(fetch(g, h, "portrait", "c" + "0" * 16), nf)
    assert_404(fetch(g, h, "portrait", "../" + key), nf)
    # 다른 방 참가자는 같은 URL(키)로 열 수 없다 (ref 는 방별)
    g2 = mk_syn(5)
    other = g2.client.get(f"/api/rooms/{g2.code}/assets/portrait/{key}", headers=g2.players[0].h)
    assert other.status_code == 404
    # 로비 상태 방에서는 404
    g3 = mk_syn(5, start=False)
    assert fetch(g3, g3.players[0], "portrait", key).status_code == 404
