"""수락 9 — 개인 수사 기록(계약 §4 / DESIGN §22): 14개 항목을 실제 HTTP 흐름으로 검증한다."""
import json
import logging
import re

import pytest

from . import flows
from .harness import G, SYN_ROOT, copy_scenario, rid, run_threads, walk_keys

REF_RE = re.compile(r"^e[0-9a-f]{16}$")
BOARD_KEYS = {"note", "noteRev", "suspectId", "starred", "memos"}
ZERO = "e" + "0" * 16


def setup(env, size=5, round_id="r-inv1", picks=None):
    g = G.create(env, "syn-location", size)
    g.walk_to(round_id)
    picks = picks if picks is not None else {0: ["atrium", "lab"], 1: ["garden", "vault"]}
    for i, locs in picks.items():
        for loc in locs:
            assert g.inv(g.players[i], location=loc).status_code == 200
    return g


def notes(g, p, text, rev):
    return g.post(p, "me/notes", {"text": text, "baseRev": rev})


def star(g, p, ref, on=True):
    return g.post(p, "me/star", {"ref": ref, "starred": on})


def suspect(g, p, cid):
    return g.post(p, "me/suspect", {"suspectId": cid})


def mine_refs(g, p):
    return [c["ref"] for c in g.state(p)["evidence"]["mine"]]


# 1. 접근할 수 없는 비공개 증거 차단 ---------------------------------------------------------


def test_01_cannot_star_evidence_without_access(syn_env):
    g = setup(syn_env)
    p0, p1 = g.players[0], g.players[1]
    foreign = mine_refs(g, p1)[0]  # p1 의 비공개 증거
    r = star(g, p0, foreign)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    for bad in (ZERO, "not-a-ref", "", "e" + "g" * 16, "A" * 70):
        assert star(g, p0, bad).status_code == 404, bad
    assert g.board(p0)["starred"] == []
    # 같은 방이어도 방장도 남의 비공개 증거를 별표할 수 없다
    r = star(g, g.host, foreign) if g.host.id != p1.id else star(g, g.players[2], foreign)
    assert r.status_code == 404
    # 다른 방의 ref 는 이 방에서 무의미
    other = setup(syn_env)
    their = mine_refs(other, other.players[0])[0]
    assert their not in mine_refs(g, p0) and star(g, p0, their).status_code == 404
    assert g.q("SELECT 1 FROM evidence_stars WHERE room_id = ?", g.room_id) == []


# 2. 별표 추가/해제와 별표 목록 필터 --------------------------------------------------------


def test_02_star_add_remove_and_filter(syn_env):
    g = setup(syn_env)
    p0 = g.players[0]
    cards = g.state(p0)["evidence"]["mine"]
    refs = [c["ref"] for c in cards]
    assert len(refs) >= 4
    b = star(g, p0, refs[0]).json()
    assert set(b) <= BOARD_KEYS and b["starred"] == [refs[0]]
    b = star(g, p0, refs[1]).json()
    assert sorted(b["starred"]) == sorted(refs[:2])
    assert sorted(star(g, p0, refs[1]).json()["starred"]) == sorted(refs[:2])  # 집합 의미: 멱등
    # '중요(별표)' 필터 = 상태의 카드를 별표 목록으로 거른 것
    starred = set(g.board(p0)["starred"])
    assert {c["title"] for c in cards if c["ref"] in starred} == {cards[0]["title"], cards[1]["title"]}
    assert "starred" not in walk_keys(g.state(p0))  # 증거 카드 자체에는 별표 표시가 없다
    b = star(g, p0, refs[0], False).json()
    assert b["starred"] == [refs[1]]
    b = star(g, p0, refs[2], False).json()  # 별표 안 된 것의 해제도 정상
    assert b["starred"] == [refs[1]]
    assert g.board(p0)["starred"] == [refs[1]]
    # 다른 사람의 별표와는 독립
    assert g.board(g.players[1])["starred"] == []
    assert len(g.q("SELECT 1 FROM evidence_stars WHERE player_id = ?", p0.id)) == 1
    # 잘못된 본문
    assert g.post(p0, "me/star", {"ref": refs[0], "starred": "yes"}).status_code == 422
    assert g.post(p0, "me/star", {"ref": refs[0]}).status_code == 422
    assert g.post(p0, "me/star", {"ref": refs[0], "starred": True, "playerId": g.players[1].id}).status_code == 422


# 3. 메모 저장/복원 ------------------------------------------------------------------------


def test_03_notes_save_restore_and_validation(syn_env):
    g = setup(syn_env)
    p = g.players[0]
    b0 = g.board(p)
    assert b0 == {"note": "", "noteRev": 0, "starred": [], "memos": []}  # suspectId 는 보류(None) 이면 키 없음
    text = "SENTINEL_NOTE_ONE 한글 😀 <script>alert(1)</script>\n\t탭과 줄바꿈"
    r = notes(g, p, text, 0)
    assert r.status_code == 200 and r.json()["note"] == text and r.json()["noteRev"] == 1
    assert "application/json" in r.headers["content-type"]
    assert g.board(p)["note"] == text
    r = notes(g, p, text, 0)  # 같은 내용 재전송: 리비전 불변 (stale baseRev 여도 충돌 아님)
    assert r.status_code == 200 and r.json()["noteRev"] == 1
    r = notes(g, p, text + " 둘째", 1)
    assert r.json()["noteRev"] == 2
    # 오래된 baseRev -> 409 note_conflict + 현재 보드
    r = notes(g, p, "다른 기기에서 쓴 내용", 1)
    assert r.status_code == 409
    j = r.json()
    assert j["error"]["code"] == "note_conflict" and j["board"]["note"] == text + " 둘째" and j["board"]["noteRev"] == 2
    assert set(j["board"]) <= BOARD_KEYS
    assert g.board(p)["noteRev"] == 2
    # 빈 메모로 지우기
    assert notes(g, p, "", 2).json() == {"note": "", "noteRev": 3, "starred": [], "memos": []}
    # 길이 4000 (경계)
    assert notes(g, p, "가" * 4000, 3).status_code == 200
    r = notes(g, p, "가" * 4001, 4)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_note"
    # 제어 문자(탭·줄바꿈 제외)·NUL·C1 거부
    for bad in ("a\x00b", "a\x07b", "a\x1bb", "a\x7fb", "a\x85b", "a\rb"):
        r = notes(g, p, bad, 4)
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_note", repr(bad)
    # lone surrogate (JSON 이스케이프 \ud800)
    r = g.client.post(f"/api/rooms/{g.code}/me/notes", content=b'{"text":"x\\ud800y","baseRev":4}',
                      headers={**p.h, "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_note", r.text
    assert g.board(p)["noteRev"] == 4
    # 형식 오류
    assert g.post(p, "me/notes", {"text": "x"}).status_code == 422
    assert g.post(p, "me/notes", {"text": "x", "baseRev": "4"}).status_code == 422
    assert g.post(p, "me/notes", {"text": "x", "baseRev": 4, "playerId": "p"}).status_code == 422


def test_03b_note_rate_limit_60_per_minute(syn_env):
    g = setup(syn_env)
    p = g.players[2]
    codes = []
    for i in range(61):
        codes.append(g.post(p, "me/suspect", {"suspectId": None}).status_code)
    assert codes[:60] == [200] * 60 and codes[60] == 429
    r = g.post(p, "me/notes", {"text": "x", "baseRev": 0})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1 and r.json()["error"]["code"] == "rate_limited"
    assert g.get(p, "me/board").status_code == 200  # 읽기는 제한 없음
    syn_env.clock.advance(60_001)
    assert notes(g, p, "x", 0).status_code == 200
    # 다른 플레이어는 영향 없음
    assert notes(g, g.players[3], "y", 0).status_code == 200


# 4. 임시 지목과 최종 투표의 독립 -----------------------------------------------------------


def test_04_tentative_suspect_is_independent_of_the_final_vote(syn_env):
    g = setup(syn_env)
    p = g.players[0]
    me = g.char_of[p.id]
    others = [c for c in g.variant["cast"] if c != me]
    assert suspect(g, p, others[0]).json()["suspectId"] == others[0]
    assert g.board(p)["suspectId"] == others[0]
    assert suspect(g, p, others[1]).json()["suspectId"] == others[1]
    b = suspect(g, p, None).json()
    assert "suspectId" not in b
    for bad in (me, "nobody", "foxtrot" if "foxtrot" not in g.variant["cast"] else "zzz", ""):
        r = suspect(g, p, bad)
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_target", bad
    assert g.post(p, "me/suspect", {}).status_code == 422
    # 진행·횟수·투표·증거에 영향 없음: 서버 상태 전체 불변
    row0 = g.row()
    tables = {t: g.count(t) for t in ("investigations", "location_visits", "shared_evidence", "votes", "events")}
    chg = g.state(p)["investigation"]["chargesLeft"]
    suspect(g, p, others[0])
    star(g, p, mine_refs(g, p)[0])
    notes(g, p, "memo", 0)
    assert g.row() == row0
    assert {t: g.count(t) for t in tables} == tables and g.state(p)["investigation"]["chargesLeft"] == chg
    # 투표: 임시 지목이 투표로 번지지 않고, 투표가 임시 지목을 바꾸지 않는다
    g.walk_to("r-vote")
    assert suspect(g, p, others[0]).status_code == 200
    v = g.state(p)["vote"]
    assert v["youVoted"] is False and v["votedCount"] == 0 and "youTarget" not in v
    assert g.count("votes") == 0
    final = others[1]
    assert g.vote(p, final).status_code == 200
    assert g.board(p)["suspectId"] == others[0]  # 투표와 무관
    assert g.state(p)["vote"]["youTarget"] == final
    # 다른 사람의 임시 지목은 투표 집계·투표 현황에 안 나온다
    q = g.players[1]
    assert suspect(g, q, g.culprit_id if g.char_of[q.id] != g.culprit_id else others[0]).status_code == 200
    assert g.state(q)["vote"]["votedCount"] == 1
    # RESULT 에서는 쓸 수 있고, FINISHED 에서는 쓸 수 없지만 읽을 수 있다
    for voter in g.players[1:]:
        assert g.vote(voter, next(c for c in g.variant["cast"] if c != g.char_of[voter.id])).status_code == 200
    assert g.row()["status"] in ("RESULT", "RUNNING")
    if g.row()["status"] == "RESULT":
        assert suspect(g, p, others[2]).status_code == 200
        assert notes(g, p, "result memo", g.board(p)["noteRev"]).status_code == 200
    g.walk_to_finished()
    r = suspect(g, p, None)
    assert r.status_code == 409 and r.json()["error"]["code"] == "game_finished"
    assert notes(g, p, "late", g.board(p)["noteRev"]).status_code == 409
    assert star(g, p, mine_refs(g, p)[0], False).status_code == 409
    b = g.board(p)
    assert b["suspectId"] == others[2] and b["note"] == "result memo"  # 읽기는 가능, 값은 그대로


# 5. 다른 플레이어·다른 방의 기록 접근 불가 ---------------------------------------------------


def test_05_other_players_and_rooms_records_are_unreachable(syn_env):
    g = setup(syn_env)
    other = setup(syn_env)
    p0, p1 = g.players[0], g.players[1]
    assert notes(g, p0, "SENTINEL_NOTE_PRIVATE_A", 0).status_code == 200
    ref0 = mine_refs(g, p0)[0]
    assert star(g, p0, ref0).status_code == 200
    assert suspect(g, p0, next(c for c in g.variant["cast"] if c != g.char_of[p0.id])).status_code == 200
    b1 = g.board(p1)
    assert b1 == {"note": "", "noteRev": 0, "starred": [], "memos": []}
    # 플레이어 ID 를 받는 경로·필드가 없다
    assert g.get(p1, f"me/board?playerId={p0.id}").json() == b1
    assert g.get(p1, f"players/{p0.id}/board").status_code == 404
    assert g.get(p1, f"{p0.id}/board").status_code == 404
    # 다른 방 토큰은 이 방에서 401, 이 방 토큰은 다른 방에서 401
    xp = other.players[0]
    assert g.get(p1, "me/board", token=xp.token).status_code == 401
    assert other.get(xp, "me/board", token=p0.token).status_code == 401
    assert g.post(p1, "me/notes", {"text": "x", "baseRev": 0}, token=xp.token).status_code == 401
    assert other.board(xp) == {"note": "", "noteRev": 0, "starred": [], "memos": []}
    # 같은 증거를 두 사람이 따로 별표해도 독립
    shared = mine_refs(g, p0)[1]
    assert g.share(p0, shared).status_code == 200
    assert star(g, p1, shared).status_code == 200
    assert g.board(p1)["starred"] == [shared] and g.board(p0)["starred"] == [ref0]


# 6. 방장 우회 불가 ------------------------------------------------------------------------


def test_06_host_has_no_extra_board_access(syn_env):
    g = setup(syn_env)
    host = g.host
    other = next(p for p in g.players if p.id != host.id)
    assert notes(g, other, "SENTINEL_NOTE_HOST_CANT_READ", 0).status_code == 200
    ref = g.state(other)["evidence"]["mine"]
    if ref:
        assert star(g, other, ref[0]["ref"]).status_code == 200
        assert star(g, host, ref[0]["ref"]).status_code == 404
    assert g.board(host) == {"note": "", "noteRev": 0, "starred": [], "memos": []}
    assert g.get(host, f"me/board?playerId={other.id}").json() == g.board(host)
    for p, path, text in g.responses:
        if p == host.id:
            assert "SENTINEL_NOTE_HOST_CANT_READ" not in text, path
    # 방장은 남의 조사 증거함도 보지 못한다 (자기가 조사해 가진 것과 공용 증거함만)
    host_view = {c["ref"] for c in g.state(host)["evidence"]["mine"]} | {c["ref"] for c in g.state(host)["evidence"]["shared"]}
    others_only = {c["ref"] for c in g.state(other)["evidence"]["mine"]} - {c["ref"] for c in g.state(host)["evidence"]["mine"]}
    assert not (host_view & others_only)


# 7. 재접속·복구·재시작 후 유지 --------------------------------------------------------------


def test_07_board_survives_reconnect_recovery_and_restart(syn_env):
    from .harness import close_ws, open_ws, recv_state
    g = setup(syn_env)
    p = g.players[0]
    ref = mine_refs(g, p)[0]
    me = g.char_of[p.id]
    sus = next(c for c in g.variant["cast"] if c != me)
    notes(g, p, "SENTINEL_NOTE_PERSIST", 0)
    star(g, p, ref)
    suspect(g, p, sus)
    snap = g.board(p)
    # 재접속
    cm, ws = open_ws(syn_env, g.code, p.token)
    recv_state(ws)
    close_ws(cm)
    assert g.board(p) == snap
    # 복구 코드 (토큰 회전)
    code = g.post(p, "me/recovery-code").json()["recoveryCode"]
    nt = syn_env.client.post(f"/api/rooms/{g.code}/recover", json={"seatNo": p.seat, "recoveryCode": code}).json()["token"]
    assert g.get(p, "me/board", token=nt).json() == snap
    p.token = nt
    # 서버 재시작 (+2시간)
    syn_env.clock.advance(7_200_000)
    env2 = syn_env.restart()
    g.rebind(env2)
    assert g.board(p) == snap
    assert notes(g, p, "SENTINEL_NOTE_PERSIST 이어쓰기", snap["noteRev"]).json()["noteRev"] == 2


# 8. 공유로 접근 권한이 바뀐 뒤 -------------------------------------------------------------


def test_08_access_changes_after_sharing_and_auto_reveal(syn_env):
    g = setup(syn_env)
    p0, p2 = g.players[0], g.players[2]
    ref = mine_refs(g, p0)[0]
    assert star(g, p2, ref).status_code == 404  # 공유 전: 접근 불가
    assert star(g, p0, ref).status_code == 200
    assert g.share(p0, ref).status_code == 200
    r = star(g, p2, ref)  # 공유 후: 공용 증거함이므로 별표 가능
    assert r.status_code == 200 and r.json()["starred"] == [ref]
    assert g.board(p0)["starred"] == [ref]  # 공개해도 내 별표는 그대로
    # 공개는 회수되지 않으므로 별표가 사라지지 않는다 (재접속·단계 변경 후에도)
    g.step()
    assert g.board(p2)["starred"] == [ref] and g.board(p0)["starred"] == [ref]
    # 필수 증거 자동 공개: 조사하지 않은 사람도 별표할 수 있다
    g.connect_all()
    g.ready_all()  # r-talk1 -> r-inv2 : vault 영수증 자동 공개
    receipt = next(c["ref"] for c in g.state(g.players[0])["evidence"]["shared"] if c["acquiredRound"] == "Discussion 1")
    vault_free = [p for p in g.players if receipt not in mine_refs(g, p)]
    assert vault_free
    assert star(g, vault_free[0], receipt).status_code == 200
    assert receipt in g.board(vault_free[0])["starred"]


# 9. 중복·동시 저장 -----------------------------------------------------------------------


def test_09_duplicate_and_concurrent_saves(syn_env):
    g = setup(syn_env)
    p = g.players[0]
    # 서로 다른 텍스트를 같은 baseRev 로 동시에: 하나만 성공, 나머지는 note_conflict
    out, errs = run_threads(8, lambda i: g.rawpost(p, "me/notes", {"text": f"SENTINEL_NOTE_RACE_{i}", "baseRev": 0}))
    assert not errs, errs
    ok = [r for r in out if r.status_code == 200]
    bad = [r for r in out if r.status_code == 409]
    assert len(ok) == 1 and len(bad) == 7 and all(r.json()["error"]["code"] == "note_conflict" for r in bad)
    b = g.board(p)
    assert b["noteRev"] == 1 and b["note"] == ok[0].json()["note"]
    assert all(r.json()["board"]["noteRev"] == 1 for r in bad)
    # 같은 텍스트 동시 저장: 모두 성공, 리비전 하나
    q = g.players[1]
    out, errs = run_threads(8, lambda i: g.rawpost(q, "me/notes", {"text": "same text", "baseRev": 0}))
    assert not errs and [r.status_code for r in out] == [200] * 8
    assert g.board(q)["noteRev"] == 1
    # 별표 동시: 같은 ref 8번 -> 행 1개, 별표/해제 섞기 -> 오류 없음
    ref = mine_refs(g, p)[0]
    out, errs = run_threads(8, lambda i: g.rawpost(p, "me/star", {"ref": ref, "starred": True}))
    assert not errs and [r.status_code for r in out] == [200] * 8
    assert len(g.q("SELECT 1 FROM evidence_stars WHERE player_id = ?", p.id)) == 1
    out, errs = run_threads(8, lambda i: g.rawpost(p, "me/star", {"ref": ref, "starred": bool(i % 2)}))
    assert not errs and all(r.status_code == 200 for r in out)
    assert g.board(p)["starred"] in ([], [ref])
    g.env.integrity()
    # 개인 기록 쓰기는 방 version 을 올리지 않는다
    assert g.q("SELECT version FROM rooms WHERE id = ?", g.room_id)[0]["version"] == g.row()["version"]


# 10. 다른 상태·WS·로그·이벤트로의 누출 없음 ----------------------------------------------------


def test_10_no_leak_of_notes_stars_suspect(syn_env, caplog):
    caplog.set_level(logging.DEBUG)
    g = setup(syn_env)
    p0 = g.players[0]
    secret = "SENTINEL_NOTE_NOLEAK_ABC"
    me = g.char_of[p0.id]
    sus = next(c for c in g.variant["cast"] if c != me)
    notes(g, p0, secret, 0)
    star(g, p0, mine_refs(g, p0)[0])
    suspect(g, p0, sus)
    g.walk_to("r-talk1")
    for p in g.players:
        g.state(p)
        g.role(p)
    own_paths = ("me/board", "me/notes", "me/star", "me/suspect")
    for pid, path, text in g.responses:
        if secret in text:
            assert pid == p0.id and path in own_paths, (pid == p0.id, path)
        if path in ("state",) or path.startswith("me/role"):
            assert not (walk_keys(json.loads(text)) & BOARD_KEYS), path
    # 이벤트·로그에 메모/지목이 없다
    assert not any(secret in r["meta_json"] for r in g.q("SELECT meta_json FROM events"))
    assert not any(secret in rec.getMessage() for rec in caplog.records)
    # 다른 플레이어의 상태 응답에도 없다 (공유 후에도)
    g.share(p0, mine_refs(g, p0)[0])
    for p in g.players:
        assert secret not in json.dumps(g.state(p), ensure_ascii=False)
    # 메모 길이·존재도 이벤트에 없다: board 관련 이벤트 종류 없음
    types = {r["type"] for r in g.q("SELECT type FROM events")}
    assert not [t for t in types if set(t.split("_")) & {"note", "notes", "star", "stars", "suspect", "board"}]


# 11. 내부 증거 분류·중요도 비노출 ---------------------------------------------------------------


def test_11_board_exposes_no_internal_kind_or_importance(syn_env):
    g = setup(syn_env, picks={0: ["atrium", "lab", "garden", "vault"][:2]})
    p = g.players[0]
    refs = mine_refs(g, p)
    for r in refs:
        star(g, p, r)
    b = g.board(p)
    assert set(b) == {"note", "noteRev", "starred", "memos"} and b["memos"] == []
    assert sorted(b["starred"]) == sorted(refs) and all(REF_RE.match(x) for x in b["starred"])
    assert not (walk_keys(b) & {"kind", "importance", "pointsTo", "mandatory", "decisive"})
    # 별표 목록은 증거 파일 순서(중요도 암시)와 무관하게 방별로 섞인 ref 일 뿐, 내부 ID 가 없다
    text = json.dumps(b)
    for frag in ("ev-", "decisive", "red_herring", "macguffin"):
        assert frag not in text
    # 오류 메시지에도 내부 ID 없음
    r = star(g, p, "ev-smoking-gun")
    assert r.status_code == 404 and "ev-smoking-gun" not in r.text
    # 다른 방의 같은 증거는 ref 가 달라 ref 로 방을 상관지을 수 없다
    h = setup(syn_env, picks={0: ["atrium", "lab"]})
    assert not (set(mine_refs(h, h.players[0])) & set(refs))


# 12. 시작 전·중단 방 ----------------------------------------------------------------------


def test_12_board_blocked_before_start_and_after_abort(syn_env, tmp_path, envs):
    g = G.create(syn_env, "syn-location", 4, start=False)
    p = g.players[0]
    for r in (g.get(p, "me/board"), g.post(p, "me/notes", {"text": "x", "baseRev": 0}),
              g.post(p, "me/star", {"ref": ZERO, "starred": True}), g.post(p, "me/suspect", {"suspectId": None})):
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_started"
    root = copy_scenario(SYN_ROOT / "syn-location", tmp_path, "boardabort")
    env = envs(root, db="boardabort.db")
    a = G.create(env, "syn-location", 4, root=root)
    a.walk_to("r-inv1")
    assert notes(a, a.players[0], "before abort", 0).status_code == 200
    sj = root / "syn-location" / "scenario.json"
    d = json.loads(sj.read_text(encoding="utf-8"))
    d["title"] = d["title"] + " changed"
    d["rounds"][0]["mcText"] = "PUBLICMARK_MC_READ changed"
    sj.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    a.rebind(env.restart())
    assert a.row()["status"] == "ABORTED"
    for r in (a.get(a.players[0], "me/board"), notes(a, a.players[0], "x", 1), star(a, a.players[0], ZERO),
              suspect(a, a.players[0], None)):
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_started"


# 13. 빠른 읽기: 응답 모양과 인증 -----------------------------------------------------------------


def test_13_unauthenticated_and_shape(syn_env):
    g = setup(syn_env)
    p = g.players[0]
    for method, tail, body in (("get", "me/board", None), ("post", "me/notes", {"text": "x", "baseRev": 0}),
                               ("post", "me/star", {"ref": ZERO, "starred": True}), ("post", "me/suspect", {"suspectId": None})):
        if method == "get":
            r = g.client.get(f"/api/rooms/{g.code}/{tail}")
        else:
            r = g.client.post(f"/api/rooms/{g.code}/{tail}", json=body)
        assert r.status_code == 401, tail
    assert g.get(p, "me/board", token="garbage").status_code == 401
    b = g.board(p)
    assert isinstance(b["noteRev"], int) and isinstance(b["starred"], list)


# 14. 다른 보드 쓰기가 공식 상태와 독립 (대량) -------------------------------------------------------


def test_14_board_writes_never_touch_official_state(syn_env):
    g = setup(syn_env)
    p = g.players[0]
    ref = mine_refs(g, p)[0]
    snapshot = {t: g.q(f"SELECT * FROM {t} ORDER BY 1,2,3") for t in ("investigations", "location_visits", "shared_evidence", "votes")}
    row0, ev0, idem0 = g.row(), g.count("events"), len(g.q("SELECT 1 FROM idempotency"))
    me = g.char_of[p.id]
    sus = next(c for c in g.variant["cast"] if c != me)
    for i in range(10):
        notes(g, p, f"memo {i}", i)
        star(g, p, ref, i % 2 == 0)
        suspect(g, p, sus if i % 2 else None)
    assert g.row() == row0 and g.count("events") == ev0 and len(g.q("SELECT 1 FROM idempotency")) == idem0
    for t, rows in snapshot.items():
        assert g.q(f"SELECT * FROM {t} ORDER BY 1,2,3") == rows, t
    # 진행은 정상적으로 계속된다
    g.walk_to("r-vote")
    assert g.state(p)["vote"]["youVoted"] is False
