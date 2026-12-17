"""합성 location 시나리오 한 판을 방 생성부터 FINISHED 까지 진행하며 계약 §2·§3·§8 을 단언한다 (오라클 = 시나리오 JSON 파일)."""
import json
import re

from app.services.refs import private_update_ref

from .harness import G

CARD_KEYS = {"ref", "title", "type", "locationId", "locationName", "acquiredRound", "content", "shared"}
CONTENT_KEYS = {"text": {"paragraphs"}, "image": {"image", "caption", "transcript"}, "chat": {"participants", "messages"},
                "record": {"heading", "lines"}}

# 플레이어 인덱스별 장소 선택 계획 (6인은 r-inv1 에서 3곳). 방장 포함 일부는 vault/lab 을 일부러 피한다.
PLAN1 = [["atrium", "lab"], ["atrium", "vault"], ["garden", "vault"], ["lab", "garden"], ["atrium", "garden"],
         ["vault", "lab", "garden"]]
PLAN1_6 = [["atrium", "lab", "garden"], ["atrium", "vault", "garden"], ["garden", "vault", "lab"], ["lab", "garden", "atrium"],
           ["atrium", "garden", "lab"], ["vault", "lab", "garden"]]
PLAN2 = [["atrium", "roof"], ["atrium", "garden"], ["lab", "roof"], ["atrium", "garden"], ["garden", "roof"], ["roof", "atrium"]]


def round_charges(g: G, round_id: str) -> int:
    """오라클: 시나리오 파일의 charges 에 인원판의 roundPatches 를 적용한 값."""
    rnd = next(r for r in g.scen["rounds"] if r["id"] == round_id)
    patched = (g.variant.get("roundPatches") or {}).get(round_id, {}).get("investigation", {}).get("charges")
    return patched if patched is not None else rnd["investigation"]["charges"]


def ev_ids_for(g: G, loc: str, round_id: str) -> list[str]:
    return [e["id"] for e in g.variant["evidence"] if e["locationId"] == loc and round_id in e["availableRounds"]]


def title_of(g: G, eid: str) -> str:
    return next(e["title"] for e in g.variant["evidence"] if e["id"] == eid)


def mine_titles(s: dict) -> list[str]:
    return [c["title"] for c in s["evidence"]["mine"]]


def shared_titles(s: dict) -> list[str]:
    return [c["title"] for c in s["evidence"]["shared"]]


def assert_card_shape(card: dict):
    assert set(card) == CARD_KEYS, card.keys()
    assert set(card["content"]) <= CONTENT_KEYS[card["type"]] | set(), (card["type"], card["content"].keys())
    assert card["content"], "content must not be empty"


def pu_expected(g: G, round_index: int) -> dict[str, set[str]]:
    """캐릭터 -> 지금 열려 있어야 하는 개인 정보 ID (시나리오 JSON 기준)."""
    ids = [r["id"] for r in g.scen["rounds"]]
    out: dict[str, set[str]] = {}
    for cid, role in g.variant["roles"].items():
        out[cid] = {private_update_ref(g.ctx, g.room_id, u["id"]) for u in role.get("privateUpdates", []) if ids.index(u["visibleFromRound"]) <= round_index}
    return out


def check_private_updates(g: G):
    ri = g.row()["round_index"]
    exp = pu_expected(g, ri)
    for p in g.players:
        role = g.role(p)
        got = {u["id"] for u in role["privateUpdates"]}
        assert got == exp[g.char_of[p.id]], (g.char_of[p.id], ri, got)
        for u in role["privateUpdates"]:
            assert set(u) <= {"id", "title", "body", "image"}


def rr_core(s: dict) -> dict:
    """roundReady 에서 members 를 뺀 {you,count,total}. members 는 정확히 {characterId, ready, connected} 만 허용(그 밖의 키는 실패)."""
    d = dict(s["roundReady"])
    members = d.pop("members")
    assert all(set(m) == {"characterId", "ready", "connected"} for m in members), members
    return d


def check_phase(s: dict, round_id: str, rtype: str, mode: str, stage="main"):
    ph = s["phase"]
    assert (ph["roundId"], ph["type"], ph["advanceMode"], ph["stage"]) == (round_id, rtype, mode, stage), ph
    assert ph["paused"] is False and "pausedRemainingMs" not in ph


def check_roles_and_cast(g: G):
    """정확히 한 명이 범인이고 역할 중복이 없다 (API + DB + 시나리오 파일)."""
    v = g.variant
    assert sum(1 for r in v["roles"].values() if r.get("isCulprit")) == 1
    chars = [g.char_of[p.id] for p in g.players]
    assert len(set(chars)) == g.size and set(chars) == set(v["cast"])
    briefs = []
    for p in g.players:
        role = g.role(p)
        assert "isCulprit" not in role
        if "culpritBrief" in role:
            briefs.append(g.char_of[p.id])
    assert briefs == [g.culprit_id]
    rows = g.q("SELECT character_id FROM players WHERE room_id = ?", g.room_id)
    assert len({r["character_id"] for r in rows}) == g.size


def pregame_checks(g: G):
    """LOBBY 단계 (start=False 로 만든 방): 시작 전에는 아무것도 못 한다."""
    p0 = g.players[0]
    assert g.post(p0, "investigate", {"locationId": "atrium"}).status_code == 409
    assert g.post(p0, "vote", {"target": None}).status_code == 409
    assert g.post(p0, "round/ready").status_code == 409
    assert g.post(p0, "pause").status_code == 409
    assert g.get(p0, "me/role").status_code == 409
    assert g.post(g.players[1], "start").status_code in (403, 409)
    assert g.get(p0, "me/board").json()["error"]["code"] == "not_started"
    s = g.state(p0)
    assert s["room"]["status"] == "LOBBY" and "phase" not in s and "evidence" not in s and "vote" not in s
    assert "characterId" not in s["you"]


# ───────────────────────── 투표 계획 ─────────────────────────


def split_plan(g: G, x: str, y: str, *, others_to_x: bool = False) -> dict[str, str | None]:
    """x(캐릭터) 와 y 의 동률을 만드는 투표표 (x 는 y 에게, y 는 x 에게). others_to_x 면 나머지는 모두 x."""
    plan: dict[str, str | None] = {x: y, y: x}
    others = [c for c in g.variant["cast"] if c not in (x, y)]
    k = len(others) // 2
    for i, c in enumerate(others):
        if others_to_x:
            plan[c] = x
        elif i < k:
            plan[c] = x
        elif i < 2 * k:
            plan[c] = y
        else:
            plan[c] = None
    return plan


def tally(plan: dict[str, str | None], candidates: list[str]) -> dict[str, int]:
    return {c: sum(1 for t in plan.values() if t == c) for c in candidates}


def cast_votes(g: G, plan: dict[str, str | None], *, vote_round: int):
    """plan(캐릭터->대상)대로 투표. 마지막 제출 전까지 결과가 새지 않음을 매번 확인. 마지막 제출 응답을 돌려준다."""
    items = list(plan.items())
    last = None
    for i, (voter, target) in enumerate(items):
        p = g.by_char(voter)
        before = g.state(p)["vote"]
        assert before["voteRound"] == vote_round and before["youVoted"] is False and before["votedCount"] == i
        r = g.vote(p, target)
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["duplicate"] is False
        if i < len(items) - 1:
            sv = j["state"]["vote"]
            assert sv["youVoted"] is True and sv["votedCount"] == i + 1 and sv["total"] == g.size
            if target is None:
                assert "youTarget" not in sv
            else:
                assert sv["youTarget"] == target
            assert "result" not in j["state"] and j["state"]["room"]["status"] == "RUNNING"
            assert_no_results(g, j["state"])
            # 다른 사람의 상태에는 내 선택이 없다
            for q in g.players:
                if q.id != p.id:
                    sq = g.state(q)
                    assert "result" not in sq
                    assert sq["vote"].get("youTarget") in (None, plan.get(g.char_of[q.id]))
        last = r
    return last


def assert_no_results(g: G, s: dict):
    keys = set()
    from .harness import walk_keys
    keys = walk_keys(s)
    assert not (keys & {"counts", "ballots", "accusedId", "culpritId", "winner", "truth"}), keys & {"counts", "ballots"}


def check_result_steps(g: G, plan_final: dict, candidates: list[str], accused: str | None, winner: str):
    """RESULT 1~4 단계를 하나씩 올리며 단계 밖의 정보가 없음을 확인하고 FINISHED 의 진상까지 단언한다."""
    n = g.size
    exp_counts = tally(plan_final, candidates)
    for step in (1, 2, 3, 4):
        s0 = g.state(g.players[0])
        assert s0["room"]["status"] == "RESULT"
        res = s0["result"]
        assert res["step"] == step and res["final"] is False
        assert "truth" not in res
        assert {c["characterId"]: c["count"] for c in res["counts"]} == exp_counts
        assert [c["characterId"] for c in res["counts"]] == candidates
        assert {b["voterId"]: b.get("targetId") for b in res["ballots"]} == plan_final
        for b in res["ballots"]:
            assert set(b) <= {"voterId", "targetId"}
        if step >= 2 and accused is not None:
            assert res["accusedId"] == accused
        else:
            assert "accusedId" not in res
        if step >= 3:
            assert res["culpritId"] == g.culprit_id
        else:
            assert "culpritId" not in res
        if step >= 4:
            assert res["winner"] == winner
        else:
            assert "winner" not in res
        # 모든 플레이어에게 같은 결과
        for q in g.players[1:]:
            assert g.state(q)["result"] == res
        # 아직 진상(동기·엔딩)이 어디에도 없다 — Leaks 검사기가 센티널을 검사한다
        assert g.get(g.players[0], "me/board").status_code == 200
        g.step()
    s = g.state(g.players[0])
    assert s["room"]["status"] == "FINISHED"
    res = s["result"]
    assert res["final"] is True and res["step"] == 4 and res["winner"] == winner and res["culpritId"] == g.culprit_id
    truth = res["truth"]
    new_keys = {k for k, on in (("characterSecrets", g.variant["solution"].get("characterReveals")),
                                ("evidenceRecord", g.scen["options"].get("revealAllEvidenceAfterGame"))) if on}
    assert set(truth) <= {"motive", "story", "timeline", "keyEvidence", "endings", "truthImage"} | new_keys
    assert set(truth) & {"characterSecrets", "evidenceRecord"} == new_keys
    assert truth["motive"] == g.variant["solution"]["motive"]
    assert truth["story"] == g.variant["solution"]["truth"]
    assert [t["text"] for t in truth["timeline"]] == [t["text"] for t in g.variant["solution"]["timeline"]]
    assert {e["characterId"] for e in truth["endings"]} == set(g.variant["cast"]) and len(truth["endings"]) == n
    assert len(truth["keyEvidence"]) == len(g.variant["solution"]["keyEvidence"])
    if g.variant["solution"].get("truthImage"):
        assert truth["truthImage"]["url"].endswith("/assets/truth")
    else:
        assert "truthImage" not in truth
    assert s["phase"].get("endsAt") is None
    return s


# ───────────────────────── 한 판 ─────────────────────────

OUTCOMES = ("caught", "escapes", "tie_caught", "tie_tie", "timeout")


def play_syn(g: G, outcome: str):
    size = g.size
    host = g.host
    check_roles_and_cast(g)
    g.connect_all()
    title_ids = {e["title"]: e["id"] for e in g.variant["evidence"]}
    held: dict[str, set[str]] = {p.id: set() for p in g.players}  # 오라클: 플레이어가 가진 증거 ID
    spent: dict[tuple[str, str], int] = {}

    # ── r-read (all_ready) ──
    s = g.state(host)
    check_phase(s, "r-read", "role_read", "all_ready")
    assert rr_core(s) == {"you": False, "count": 0, "total": size}
    assert s["phase"]["durationSec"] == 10 and s["phase"]["endsAt"] == g.clock.now_ms() + 10_000
    check_private_updates(g)
    for p in g.players:  # r-read 에는 열린 개인 정보가 없다
        assert g.role(p)["privateUpdates"] == []
    assert g.ready(g.players[0]).json()["duplicate"] is False
    again = g.ready(g.players[0])  # 새 requestId 로 같은 라운드 재완료 = 중복
    assert again.status_code == 200 and again.json()["duplicate"] is True
    for p in g.players[1:-1]:
        r = g.ready(p)
        assert r.status_code == 200 and r.json()["duplicate"] is False
    s = g.state(g.players[1])
    assert s["phase"]["roundId"] == "r-read" and rr_core(s) == {"you": True, "count": size - 1, "total": size}
    assert rr_core(g.state(g.players[-1])) == {"you": False, "count": size - 1, "total": size}
    t0 = g.clock.now_ms()
    r = g.ready(g.players[-1])
    assert r.status_code == 200
    s = r.json()["state"]
    check_phase(s, "r-brief", "briefing", "timer")  # 마지막 완료와 같은 요청 안에서 조기 진행
    assert s["phase"]["endsAt"] == t0 + 8_000 and "roundReady" not in s
    assert g.clock.now_ms() == t0

    # ── r-brief (timer; 완료 버튼 불가) ──
    r = g.ready(host)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_ready_stage"
    check_private_updates(g)  # bravo 의 개인 정보는 이 라운드 시작부터, bravo 에게만
    bravo = g.by_char("bravo")
    assert len(g.role(bravo)["privateUpdates"]) == 1 and "SENTINEL_PU_V%d_BRAVO" % size in json.dumps(g.role(bravo))
    for p in g.players:
        if p.id != bravo.id:
            assert "pu-bravo-extra" not in json.dumps(g.role(p))
    assert g.state(host)["images"]["rounds"][-1]["roundId"] == "r-brief"
    g.step()

    # ── r-intro (all_ready) ──
    s = g.state(host)
    check_phase(s, "r-intro", "introduction", "all_ready")
    assert s["roundReady"]["total"] == size
    g.ready_all()
    s = g.state(host)
    check_phase(s, "r-inv1", "investigation", "timer")
    check_private_updates(g)

    # ── r-inv1 (location 모드) ──
    ch1 = round_charges(g, "r-inv1")
    inv = s["investigation"]
    assert inv["mode"] == "location" and inv["chargesTotal"] == ch1 and inv["chargesLeft"] == ch1
    assert [l["id"] for l in inv["locations"]] == ["atrium", "lab", "garden", "vault"]
    for l in inv["locations"]:
        assert l["visited"] is False and "cards" not in l
    for p in g.players:
        sp = g.state(p)
        assert sp["evidence"] == {"mine": [], "shared": [], "places": []}
    # 잘못된 요청은 아무것도 소모하지 않는다
    q = g.players[0]
    e1 = g.inv(q, location="roof")
    assert e1.status_code == 404 and e1.json()["error"]["code"] == "not_found"
    assert g.inv(q, location="nowhere").status_code == 404
    for body in ({}, {"locationId": "atrium", "evidenceRef": "e" + "0" * 16}, {"evidenceRef": "e" + "0" * 16}):
        rr = g.post(q, "investigate", body)
        assert rr.status_code == 400 and rr.json()["error"]["code"] == "invalid_request", body
    assert g.state(q)["investigation"]["chargesLeft"] == ch1
    assert g.count("location_visits") == 0 and g.count("investigations") == 0

    plan1 = PLAN1_6 if size == 6 else PLAN1[:size]
    for i, p in enumerate(g.players):
        picks = plan1[i][:ch1]
        for k, loc in enumerate(picks):
            r = g.inv(p, location=loc)
            assert r.status_code == 200, r.text
            j = r.json()
            assert j["duplicate"] is False
            sj = j["state"]
            assert sj["investigation"]["chargesLeft"] == ch1 - (k + 1)
            assert {l["id"] for l in sj["investigation"]["locations"] if l["visited"]} == set(picks[:k + 1])
            held[p.id] |= set(ev_ids_for(g, loc, "r-inv1"))
            assert sorted(mine_titles(sj)) == sorted(title_of(g, e) for e in held[p.id])
            for c in sj["evidence"]["mine"]:
                assert_card_shape(c)
            assert [pl["id"] for pl in sj["evidence"]["places"]] == picks[:k + 1]
            for l in sj["investigation"]["locations"]:
                assert "cards" not in l  # location 모드는 증거 정보 없음
        # 이미 고른 장소의 재열람은 무료
        r = g.inv(p, location=picks[0])
        assert r.status_code == 200 and r.json()["duplicate"] is False
        assert r.json()["state"]["investigation"]["chargesLeft"] == 0
        assert sorted(mine_titles(r.json()["state"])) == sorted(title_of(g, e) for e in held[p.id])
        # 세 번째(횟수 초과) 장소는 거절
        spare = next(l for l in ["atrium", "lab", "garden", "vault"] if l not in picks)
        r = g.inv(p, location=spare)
        assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
        assert g.state(p)["investigation"]["chargesLeft"] == 0
        assert sorted(mine_titles(g.state(p))) == sorted(title_of(g, e) for e in held[p.id])
    # DB: 중복 없음, 플레이어별 방문 수 = 횟수
    for p in g.players:
        assert g.count("location_visits", "AND player_id = ? AND round_id = 'r-inv1'", p.id) == ch1
        rows = g.q("SELECT evidence_id FROM investigations WHERE player_id = ?", p.id)
        assert len(rows) == len({r["evidence_id"] for r in rows}) == len(held[p.id])
    # 남의 증거함은 남의 것: 같은 장소를 고른 두 사람의 ref 는 같지만 고르지 않은 사람은 없다
    p0, p3 = g.players[0], g.players[3]
    atrium_titles = {title_of(g, e) for e in ev_ids_for(g, "atrium", "r-inv1")}
    assert atrium_titles <= set(mine_titles(g.state(p0)))
    if "atrium" not in plan1[3][:ch1]:
        assert not (atrium_titles & set(mine_titles(g.state(p3))))

    # ── 공유(선택) ──
    photo = next(c for c in g.state(p0)["evidence"]["mine"] if c["type"] == "image")
    reader = next(p for i, p in enumerate(g.players) if "atrium" not in plan1[i][:ch1])  # atrium 을 고르지 않은 사람
    assert g.get(reader, f"assets/evidence/{photo['ref']}").status_code == 404
    assert g.share(reader, photo["ref"]).status_code == 404  # 내가 갖지 않은 증거는 공유 불가
    assert g.share(reader, "e" + "0" * 16).status_code == 404
    assert g.share(reader, "not-a-ref").status_code == 404
    r = g.share(p0, photo["ref"])
    assert r.status_code == 200 and r.json()["duplicate"] is False
    assert g.share(p0, photo["ref"]).status_code == 200  # 멱등
    assert g.count("shared_evidence") == 1
    for p in g.players:
        sp = g.state(p)
        assert [c["ref"] for c in sp["evidence"]["shared"]] == [photo["ref"]]
        assert "sharedBy" not in json.dumps(sp)
    assert g.state(p0)["evidence"]["mine"][[c["ref"] for c in g.state(p0)["evidence"]["mine"]].index(photo["ref"])]["shared"] is True
    ra = g.get(reader, f"assets/evidence/{photo['ref']}")
    assert ra.status_code == 200 and ra.headers["content-type"] == "image/png"
    assert ra.headers["cache-control"] == "private, no-store" and ra.headers["x-content-type-options"] == "nosniff"
    assert photo["ref"] in {c["ref"] for c in g.state(reader)["evidence"]["shared"]}

    # ── r-inv1 -> r-talk1 (타이머) ──
    s = g.step()
    check_phase(s, "r-talk1", "discussion", "all_ready")
    check_private_updates(g)  # alpha 의 twist 는 여기부터
    alpha = g.by_char("alpha")
    assert any(u["id"] == private_update_ref(g.ctx, g.room_id, "pu-hidden-twist") for u in g.role(alpha)["privateUpdates"])
    r = g.inv(g.players[0], location="atrium")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_investigation_stage"
    assert g.count("location_visits") == sum(round_charges(g, "r-inv1") for _ in g.players)
    gun_vault = title_of(g, "ev-vault-receipt")
    assert all(gun_vault not in shared_titles(g.state(p)) for p in g.players)  # 필수 증거는 아직 (r-talk1 을 떠날 때)
    # 토론 중에도 내 증거를 공개할 수 있다
    mine = g.state(p0)["evidence"]["mine"]
    other = next(c for c in mine if c["ref"] != photo["ref"])
    assert g.share(p0, other["ref"]).status_code == 200
    never_vault = [p for i, p in enumerate(g.players) if "vault" not in plan1[i][:ch1]]
    assert never_vault
    g.ready_all()
    s = g.state(host)
    check_phase(s, "r-inv2", "investigation", "all_ready")
    check_private_updates(g)  # 범인의 final-push 는 r-inv2 시작부터
    # 필수 증거(영수증)가 모두에게 자동 공개 — 보관함에 없는 사람도, 공개자 표시 없이, 같은 카드 모양
    row = g.q("SELECT * FROM shared_evidence WHERE room_id = ? AND evidence_id = 'ev-vault-receipt'", g.room_id)
    assert len(row) == 1 and row[0]["shared_by_player_id"] is None and row[0]["round_id"] == "r-talk1"
    for p in g.players:
        sp = g.state(p)
        assert gun_vault in shared_titles(sp)
        card = next(c for c in sp["evidence"]["shared"] if c["title"] == gun_vault)
        assert_card_shape(card)
        assert card["acquiredRound"] in ("Discussion 1", "Investigation 1")
    nv = never_vault[0]
    cardv = next(c for c in g.state(nv)["evidence"]["shared"] if c["title"] == gun_vault)
    assert cardv["acquiredRound"] == "Discussion 1" and gun_vault not in mine_titles(g.state(nv))
    assert cardv["shared"] is True

    # ── r-inv2 ──
    ch2 = round_charges(g, "r-inv2")
    assert s["roundReady"]["total"] == size and "investigation" in s  # all_ready 조사 라운드: 완료 현황과 조사 화면이 함께
    inv = s["investigation"]
    assert inv["mode"] == "location" and inv["chargesTotal"] == ch2 and inv["chargesLeft"] == ch2
    assert [l["id"] for l in inv["locations"]] == ["atrium", "lab", "garden", "roof"]
    assert all(l["visited"] is False for l in inv["locations"])  # 횟수·방문은 라운드별 독립
    r = g.inv(g.players[0], location="vault")  # 이 라운드에는 없는 장소
    assert r.status_code == 404
    plan2 = PLAN2[:size]
    for i, p in enumerate(g.players):
        for k, loc in enumerate(plan2[i][:ch2]):
            before = set(held[p.id])
            r = g.inv(p, location=loc)
            assert r.status_code == 200, r.text
            gained = set(ev_ids_for(g, loc, "r-inv2")) - before
            held[p.id] |= set(ev_ids_for(g, loc, "r-inv2"))
            sj = r.json()["state"]
            assert sj["investigation"]["chargesLeft"] == ch2 - (k + 1)
            assert sorted(mine_titles(sj)) == sorted(title_of(g, e) for e in held[p.id])
            # 새로 얻은 것은 이 라운드 증거뿐 (예전 라운드 전용 증거는 다시 얻어지지 않는다)
            new_titles = set(mine_titles(sj)) - {title_of(g, e) for e in before}
            assert new_titles == {title_of(g, e) for e in gained}
            for e in gained:
                assert "r-inv2" in next(x for x in g.variant["evidence"] if x["id"] == e)["availableRounds"]
    # garden: r-inv1 에서 이미 얻은 장소를 다시 골라도 횟수는 1 차감, 증거는 그대로
    gp = next(p for i, p in enumerate(g.players) if "garden" in plan2[i][:ch2] and "garden" in plan1[i][:ch1])
    assert g.state(gp)["investigation"]["chargesLeft"] == 0
    for p in g.players:
        rows = g.q("SELECT evidence_id FROM investigations WHERE player_id = ?", p.id)
        assert len(rows) == len({r["evidence_id"] for r in rows}) == len(held[p.id])
        assert g.count("location_visits", "AND player_id = ? AND round_id = 'r-inv2'", p.id) == ch2
    # 처음 가는 장소 + 늦게 열린 장소 (roof) 는 r-inv2 증거만
    roof_p = next(p for i, p in enumerate(g.players) if "roof" in plan2[i][:ch2])
    assert title_of(g, "ev-roof-trinket") in mine_titles(g.state(roof_p))
    # lab 을 r-inv2 에 고른 사람만 스모킹건 (필수) 을 개인 증거함에 갖는다
    lab2 = [p for i, p in enumerate(g.players) if "lab" in plan2[i][:ch2]]
    no_lab2 = [p for p in g.players if p not in lab2]
    assert lab2 and no_lab2
    gun = title_of(g, "ev-smoking-gun")
    assert all(gun not in shared_titles(g.state(p)) for p in g.players)
    g.ready_all()
    s = g.state(host)
    check_phase(s, "r-talk2", "discussion", "timer")
    check_private_updates(g)
    for p in g.players:  # 최종 토론 전에 필수 증거 전부 공개 (고르지 않은 사람도)
        sp = g.state(p)
        assert gun in shared_titles(sp) and gun_vault in shared_titles(sp)
        assert "investigation" not in sp
    assert g.q("SELECT shared_by_player_id, round_id FROM shared_evidence WHERE evidence_id = 'ev-smoking-gun'")[0] == \
        {"shared_by_player_id": None, "round_id": "r-inv2"}
    r = g.inv(g.players[0], location="atrium")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_investigation_stage"
    for p in g.players:  # 모두 제목이 같은 모양
        for c in g.state(p)["evidence"]["shared"]:
            assert_card_shape(c)
    g.step()

    # ── r-vote ──
    s = g.state(host)
    check_phase(s, "r-vote", "vote", "timer")
    check_private_updates(g)
    cast = g.variant["cast"]
    for p in g.players:
        v = g.state(p)["vote"]
        me = g.char_of[p.id]
        assert v["voteRound"] == 1 and v["total"] == size and v["votedCount"] == 0 and v["youVoted"] is False
        assert sorted(v["candidates"]) == sorted(c for c in cast if c != me)
    final = vote_phase(g, outcome)
    return final


def vote_phase(g: G, outcome: str):
    cul = g.culprit_id
    non = [g.char_of[p.id] for p in g.non_culprits()]
    X = non[0]
    cast = g.variant["cast"]
    if outcome == "caught":
        plan = {c: cul for c in cast if c != cul}
        plan[cul] = X
        cast_votes(g, plan, vote_round=1)
        return check_result_steps(g, plan, cast, cul, "suspects")
    if outcome == "escapes":
        plan = {c: X for c in cast if c not in (X, cul)}
        plan[X] = cul
        plan[cul] = X
        abst = next(c for c in cast if c not in (X, cul))
        plan[abst] = None
        cast_votes(g, plan, vote_round=1)
        return check_result_steps(g, plan, cast, X, "culprit")
    if outcome == "timeout":
        s = g.step()  # 아무도 투표하지 않고 시간 만료 -> 전원 0표 동률
        assert s["room"]["status"] == "RUNNING" and s["phase"]["stage"] == "revote_discussion"
        assert g.count("votes") == 0
        cand = cast
    else:
        plan1 = split_plan(g, cul, X)
        cast_votes(g, plan1, vote_round=1)
        s = g.state(g.players[0])
        assert s["room"]["status"] == "RUNNING" and s["phase"]["stage"] == "revote_discussion"
        assert s["phase"]["type"] == "vote" and s["phase"]["roundId"] == "r-vote"
        assert "vote" not in s and "result" not in s
        cand = [c for c in cast if c in (cul, X)]
    # 재토론: 투표 불가, 공유는 가능
    p0 = g.players[0]
    r = g.vote(p0, None)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_vote_stage"
    mine = g.state(p0)["evidence"]["mine"]
    if mine:
        assert g.share(p0, mine[0]["ref"]).status_code == 200
    s = g.step()
    assert s["phase"]["stage"] == "revote" and s["phase"]["type"] == "vote"
    for p in g.players:
        v = g.state(p)["vote"]
        me = g.char_of[p.id]
        assert v["voteRound"] == 2 and v["votedCount"] == 0 and v["youVoted"] is False
        assert v["candidates"] == [c for c in cand if c != me]
    outsider = next(c for c in cast if c not in cand) if len(cand) < len(cast) else None
    if outsider:
        r = g.vote(g.by_char(cul), outsider)
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_target"
    if outcome == "timeout":
        s = g.step()  # 재투표도 무투표 -> 재투표 동률 = 범인 승리
        assert s["room"]["status"] == "RESULT" and s["result"]["step"] == 1
        plan2 = {c: None for c in cast}
        return check_result_steps(g, plan2, cast, None, "culprit")
    if outcome == "tie_caught":
        plan2 = split_plan(g, cul, X, others_to_x=True)
        cast_votes(g, plan2, vote_round=2)
        return check_result_steps(g, plan2, cand, cul, "suspects")
    # tie_tie
    plan2 = split_plan(g, cul, X)
    cast_votes(g, plan2, vote_round=2)
    return check_result_steps(g, plan2, cand, None, "culprit")


# ───────────────────────── EP.00 (evidence 모드) ─────────────────────────


def round_locations(g: G, round_id: str) -> list[str]:
    return next(r for r in g.scen["rounds"] if r["id"] == round_id)["investigation"]["locations"]


def evidence_in_round(g: G, round_id: str) -> list[dict]:
    locs = round_locations(g, round_id)
    return [e for e in g.variant["evidence"] if round_id in e["availableRounds"] and e["locationId"] in locs]


CARD3 = {"ref", "title", "teaser", "opened"}


def check_cards(g: G, s: dict, round_id: str, held: set[str]):
    inv = s["investigation"]
    assert inv["mode"] == "evidence"
    assert [l["id"] for l in inv["locations"]] == round_locations(g, round_id)
    for l in inv["locations"]:
        exp = {e["title"]: e["id"] for e in evidence_in_round(g, round_id) if e["locationId"] == l["id"]}
        assert {c["title"] for c in l["cards"]} == set(exp), l["id"]
        for c in l["cards"]:
            assert set(c) == CARD3
            assert c["opened"] is (exp[c["title"]] in held), (c["title"], held)


def play_ep(g: G, outcome: str):
    size = g.size
    host = g.host
    check_roles_and_cast(g)
    g.connect_all()
    assert g.state(host)["phase"]["advanceMode"] == "all_ready"
    g.ready_all()  # r-read
    check_phase(g.state(host), "r-brief", "briefing", "all_ready")
    check_private_updates(g)
    g.ready_all()  # r-brief
    s = g.state(host)
    check_phase(s, "r-intro", "introduction", "timer")
    s = g.step()
    check_phase(s, "r-inv1", "investigation", "timer")
    check_private_updates(g)
    held: dict[str, set[str]] = {p.id: set() for p in g.players}

    def run_round(round_id: str):
        ch = round_charges(g, round_id)
        pool = sorted(evidence_in_round(g, round_id), key=lambda e: e["id"])
        by_id = {e["id"]: e for e in pool}
        s0 = g.state(host)
        assert s0["investigation"]["chargesTotal"] == ch and s0["investigation"]["chargesLeft"] == ch
        check_cards(g, s0, round_id, held[host.id])
        # 잘못된 요청
        q = g.players[0]
        r = g.inv(q, location=round_locations(g, round_id)[0])
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"
        r = g.inv(q, ref="e" + "0" * 16)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
        r = g.post(q, "investigate", {"locationId": "x", "evidenceRef": "e" + "0" * 16})
        assert r.status_code == 400
        for i, p in enumerate(g.players):
            sp = g.state(p)
            ref_of = {c["title"]: c["ref"] for l in sp["investigation"]["locations"] for c in l["cards"]}
            order = [e for e in pool]
            # 이미 가진 카드는 무료 재열람, 새 카드는 횟수 차감
            owned_now = [e for e in order if e["id"] in held[p.id]]
            fresh = [e for e in order if e["id"] not in held[p.id]]
            start = (i * 2) % max(1, len(fresh))
            fresh = fresh[start:] + fresh[:start]
            if owned_now:
                r = g.inv(p, ref=ref_of[owned_now[0]["title"]])
                assert r.status_code == 200 and r.json()["duplicate"] is False
                assert r.json()["state"]["investigation"]["chargesLeft"] == ch  # 이미 가진 증거는 무료
            took = []
            for k in range(ch):
                e = fresh[k]
                r = g.inv(p, ref=ref_of[e["title"]])
                assert r.status_code == 200, r.text
                sj = r.json()["state"]
                assert sj["investigation"]["chargesLeft"] == ch - (k + 1)
                held[p.id].add(e["id"])
                took.append(e["id"])
                assert sorted(mine_titles(sj)) == sorted(title_of(g, x) for x in held[p.id])
                for c in sj["evidence"]["mine"]:
                    assert_card_shape(c)
                check_cards(g, sj, round_id, held[p.id])
            if len(fresh) > ch:
                r = g.inv(p, ref=ref_of[fresh[ch]["title"]])
                assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
            assert g.state(p)["investigation"]["chargesLeft"] == 0
            assert g.count("investigations", "AND player_id = ? AND round_id = ?", p.id, round_id) == ch
        for p in g.players:  # 남의 카드는 열린 것으로 보이지 않는다
            check_cards(g, g.state(p), round_id, held[p.id])

    run_round("r-inv1")
    s = g.step()
    check_phase(s, "r-talk1", "discussion", "timer")
    check_private_updates(g)
    glass = title_of(g, "ev-glass-log")
    s = g.step()
    check_phase(s, "r-inv2", "investigation", "timer")
    check_private_updates(g)
    for p in g.players:  # 필수 증거 (r-talk1 마감) 자동 공개
        sp = g.state(p)
        assert glass in shared_titles(sp)
        card = next(c for c in sp["evidence"]["shared"] if c["title"] == glass)
        assert_card_shape(card)
    row = g.q("SELECT shared_by_player_id, round_id FROM shared_evidence WHERE evidence_id = 'ev-glass-log'")
    assert row == [{"shared_by_player_id": None, "round_id": "r-talk1"}]
    run_round("r-inv2")
    g.walk_to("r-vote")
    return vote_phase(g, outcome)
