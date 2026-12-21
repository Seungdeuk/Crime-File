"""실서버(uvicorn 서브프로세스) HTTP + WebSocket E2E. 합성 시나리오의 짧은 타이머 변형만 쓴다."""
from __future__ import annotations

import concurrent.futures as cf
import time
import uuid

import httpx
import pytest

from .conftest import CULPRITS, Recorder, Room, Server, leaks, wait_until

pytestmark = pytest.mark.realserver


def _vote_plan(size: int, tie: bool):
    """(투표자 cid -> 대상 cid). tie=True 면 전원이 서로 다른 사람을 지목해 동률(재투표)을 만든다."""
    cast = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"][:size]
    culprit = CULPRITS[size]
    if tie:
        return {c: cast[(cast.index(c) + 1) % size] for c in cast}
    return {c: (culprit if c != culprit else cast[0]) for c in cast}


def play_full_game(server: Server, size: int, tie: bool = False) -> dict:
    """한 방을 끝까지: 타이머 만료와 전원 동의를 섞어 쓴다. 최종 FINISHED 상태 dict 를 돌려준다."""
    rec = Recorder()
    room = Room(server, rec, size, "syn-location")
    try:
        h = room.host
        wait_until(lambda: all(p.view() and len(p.view()["players"]) == size for p in room.players), msg="lobby push")
        room.start()
        wait_until(lambda: all(p.view() and p.view()["room"]["status"] == "RUNNING" for p in room.players), msg="running push")
        # r-read: 전원 동의로 조기 진행 (5초 타이머보다 먼저)
        assert room.phase() == "r-read"
        for p in room.players:
            assert p.get("me/role").status_code == 200
        t0 = time.monotonic()
        room.consent_all()
        room.wait_round("r-brief", timeout=4)
        assert time.monotonic() - t0 < 4.5
        # r-brief: 동의 모드가 없다 → 실제 ticker 가 5초 만료로 전환
        t1 = time.monotonic()
        room.wait_round("r-intro", timeout=12)
        assert 2.5 < time.monotonic() - t1 < 11, "timer expiry transition time off"
        room.consent_all()
        room.wait_round("r-inv1", timeout=5)
        # r-inv1: 장소 조사 (인원마다 다른 장소) 후 타이머 만료
        locs = ["atrium", "lab", "garden", "vault"]
        for i, p in enumerate(room.players):
            r = p.post("investigate", {"locationId": locs[i % 4]})
            assert r.status_code == 200, r.text
        room.wait_round("r-talk1", timeout=12)
        room.consent_all()
        room.wait_round("r-inv2", timeout=5)
        for i, p in enumerate(room.players):
            r = p.post("investigate", {"locationId": ["atrium", "lab", "garden", "roof"][i % 4]})
            assert r.status_code == 200, r.text
        room.consent_all()
        room.wait_round("r-talk2", timeout=5)
        room.wait_round("r-vote", timeout=12)
        # 비밀 투표: 득표 현황은 제출 수뿐
        plan = _vote_plan(size, tie)
        for p in room.players:
            v = p.state()["vote"]
            assert v["youVoted"] is False and "counts" not in str(v) and p.state().get("result") is None
        first = room.players[0]
        tgt = plan[first.cid]
        assert first.post("vote", {"target": tgt}).status_code == 200
        r = first.post("vote", {"target": [c for c in plan if c not in (tgt, first.cid)][0]})  # 투표 변경 불가
        assert r.status_code == 409 and r.json()["error"]["code"] == "already_voted"
        assert first.post("vote", {"target": tgt}).json()["duplicate"] is True  # 같은 선택 재전송
        for p in room.players[1:]:
            assert p.post("vote", {"target": plan[p.cid]}).status_code == 200
            others = [q for q in room.players if q is not p]
            for q in others:  # 다른 사람의 선택은 어떤 응답에도 없다 (youTarget 은 본인뿐)
                v = q.state().get("vote")  # 마지막 표로 투표가 닫히면 vote 자체가 없다
                assert v is None or v.get("youTarget") in (None, plan[q.cid])
        if tie:
            # 동률 → 재토론 → 재투표 (실제 타이머 10초) → 이번엔 합의
            wait_until(lambda: h.state()["phase"]["stage"] == "revote_discussion", timeout=6, msg="revote discussion")
            wait_until(lambda: h.state()["phase"]["stage"] == "revote", timeout=15, msg="revote")
            cands = h.state()["vote"]["candidates"]
            culprit = CULPRITS[size]
            for p in room.players:
                target = culprit if p.cid != culprit else next(c for c in p.state()["vote"]["candidates"] if c != p.cid)
                assert p.post("vote", {"target": target}).status_code == 200, (p.cid, target, cands)
        # 결과 공개 단계 → FINISHED
        wait_until(lambda: h.state()["room"]["status"] in ("RESULT", "FINISHED"), timeout=8, msg="result")
        pre = [leaks(rec, CULPRITS[size])]
        assert pre == [[]], pre
        wait_until(lambda: h.state()["room"]["status"] == "FINISHED", timeout=15, msg="finished")
        final = h.state()
        assert final["result"]["final"] is True and final["result"]["winner"] == "suspects"
        assert final["result"]["culpritId"] == CULPRITS[size] and final["result"]["truth"]["motive"]
        # FINISHED 푸시가 WS 로도 온다
        wait_until(lambda: all(p.view() and p.view()["room"]["status"] == "FINISHED" for p in room.players), msg="finished push")
        # 진상 이미지: 종료 후 열람, 종료 전(다른 방) 404 는 단위 테스트가 담당
        img = h.get("assets/truth")
        assert img.status_code == 200 and img.headers["content-type"] == "image/png"
        rec2 = Recorder()
        rec2.items = [it for it in rec.items]
        return {"final": final, "leaks": leaks(rec, CULPRITS[size], finished_ok=True), "ws_frames": [p.ws.frames for p in room.players]}
    finally:
        room.close()


def test_full_games_4_5_6_players_concurrently_from_one_ip(server):
    """4/5/6인 전체 게임 + 동률 재투표 게임이 한 서버·한 IP(127.0.0.1)에서 동시에 끝까지 진행된다."""
    jobs = [(4, False), (5, False), (6, False), (4, True)]
    with cf.ThreadPoolExecutor(len(jobs)) as ex:
        futs = [ex.submit(play_full_game, server, n, tie) for n, tie in jobs]
        results = [f.result(timeout=150) for f in futs]
    for res in results:
        assert res["leaks"] == [], res["leaks"]
        assert all(n >= 3 for n in res["ws_frames"])
    assert "Traceback" not in server.log_text()


# ───────────────────────── 조작 중 타이머가 끼어들지 않는 느린 시나리오 ─────────────────────────


@pytest.fixture(scope="module")
def inv_room(server):
    """6인(같은 IP, WS 6개) 방을 r-inv1(조사 라운드)까지."""
    rec = Recorder()
    room = Room(server, rec, 6, "syn-slow")
    room.start()
    room.consent_all()
    room.wait_round("r-brief", timeout=5)
    room.wait_round("r-intro", timeout=12)
    room.consent_all()
    room.wait_round("r-inv1", timeout=5)
    yield room
    room.close()


def test_six_players_same_ip_all_have_live_ws(inv_room):
    room = inv_room
    assert len(room.players) == 6 and all(p.ws.closed is None for p in room.players)
    f0 = [p.ws.frames for p in room.players]
    r = room.players[0].post("investigate", {"locationId": "vault"})
    assert r.status_code == 200
    wait_until(lambda: all(p.ws.frames > f for p, f in zip(room.players, f0)), timeout=5, msg="push to all 6 sockets")
    # 연결 상태: 6명 모두 connected
    wait_until(lambda: all(pl["connected"] for pl in room.host.ws.state["players"]), msg="presence")


def test_location_charge_limit_and_one_location_once(inv_room):
    p = inv_room.players[1]
    assert p.post("investigate", {"locationId": "atrium"}).status_code == 200
    again = p.post("investigate", {"locationId": "atrium"})
    assert again.status_code in (200, 409)  # 같은 장소 재선택은 충전을 쓰지 않는다 (정책은 서비스 테스트가 보장)
    assert p.post("investigate", {"locationId": "lab"}).status_code == 200
    state = p.state()
    assert state["investigation"]["chargesLeft"] == state["investigation"]["chargesTotal"] - 2
    if state["investigation"]["chargesLeft"] == 0:
        r = p.post("investigate", {"locationId": "garden"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
    bad = p.post("investigate", {"locationId": "roof"})  # 이번 라운드 목록에 없는 장소
    assert bad.status_code in (400, 404, 409)


def test_evidence_box_and_image_access(inv_room, rec):
    room = inv_room
    a, b = room.players[2], room.players[3]
    assert a.post("investigate", {"locationId": "atrium"}).status_code == 200
    st = a.state()
    mine = st["evidence"]["mine"]
    assert mine and all(c["ref"].startswith("e") and "id" not in c for c in mine)
    assert b.state()["evidence"]["mine"] == [] or all(c["ref"] not in {m["ref"] for m in mine} for c in b.state()["evidence"]["mine"])
    # 장소 상세 이미지: 조사한 사람만
    place = st["evidence"]["places"][0]
    url = place["detailImage"]["url"]
    ok = a.http.get(url, headers=a.h)
    assert ok.status_code == 200 and ok.content[:4] == b"\x89PNG" and ok.headers["cache-control"] == "private, no-store"
    assert b.http.get(url, headers=b.h).status_code == 404
    assert a.http.get(url).status_code == 401
    # 이미지 증거(ev-atrium-photo)가 있으면 그 이미지는 보유자만 (ref 기반 URL)
    for c in mine:
        img = c["content"].get("image")
        if img:
            assert a.http.get(img["url"], headers=a.h).status_code == 200
            assert b.http.get(img["url"], headers=b.h).status_code == 404
            assert "ev-" not in img["url"] and ".png" not in img["url"]
    # 경로·원본 ID 로는 열리지 않는다
    for tail in ("assets/private/truth.png", "assets/pu/pu-hidden-twist", "assets/evidence/ev-atrium-photo", "assets/truth"):
        assert a.http.get(f"/api/rooms/{a.code}/{tail}", headers=a.h).status_code == 404, tail
    # 개인 정보 ref 는 불투명
    role = a.get("me/role").json()
    assert all(u["id"].startswith("u") and "pu-" not in u["id"] for u in role["privateUpdates"])
    # 다른 사람이 보는 내 증거함 내용은 공유 전에는 없다 (센티널 누출 검사)
    assert leaks(room.rec, CULPRITS[6]) == []


def test_reconnect_and_polling_fallback(inv_room):
    room = inv_room
    a = room.players[4]
    other = room.players[5]
    pid = a.pid
    old_ws = a.ws
    old_ws.close()  # 연결이 끊김
    wait_until(lambda: not any(pl["connected"] for pl in other.ws.state["players"] if pl["playerId"] == pid), msg="presence off")
    v_before = other.state()["version"]
    assert room.players[0].post("investigate", {"locationId": "garden"}).status_code in (200, 409)
    # 끊긴 동안 폴링으로도 상태를 읽을 수 있다 (WS 없이)
    poll = a.state()
    assert poll["you"]["playerId"] == pid
    ws2 = a.open_ws()  # 재접속: 첫 프레임이 최신 상태
    wait_until(lambda: ws2.state is not None, msg="reconnect state")
    assert ws2.state["you"]["playerId"] == pid and ws2.state["version"] >= v_before
    wait_until(lambda: any(pl["connected"] for pl in other.ws.state["players"] if pl["playerId"] == pid), msg="presence on")
    # 같은 플레이어의 소켓을 여러 개 열어도(탭 여러 개) 정상, 한도 초과는 4429 로 거절
    extra = []
    try:
        for _ in range(6):
            from .conftest import WsClient
            extra.append(WsClient(room.server, a.code, a.token))
        wait_until(lambda: any(w.closed == 4429 for w in extra), timeout=5, msg="per-player ws limit")
    finally:
        for w in extra:
            w.close()
    # 잘못된 토큰은 4401
    from .conftest import WsClient
    bad = WsClient(room.server, a.code, "x" * 40)
    wait_until(lambda: bad.closed is not None, timeout=8, msg="bad token close")
    assert bad.closed == 4401 and bad.state is None


def test_oversize_ws_frame_closed_and_server_survives(inv_room):
    room = inv_room
    a = room.players[0]
    from .conftest import WsClient
    w = WsClient(room.server, a.code, a.token)
    wait_until(lambda: w.state is not None, msg="state")
    try:
        w.ws.send("x" * 5000)  # --ws-max-size 4096 초과
    except Exception:  # noqa: BLE001
        pass
    wait_until(lambda: w.closed is not None, timeout=8, msg="closed")
    assert w.closed in (1009, 1006, -1)
    assert httpx.get(room.server.base + "/api/health").status_code == 200


def test_per_player_game_write_limit_on_real_server_same_ip(server):
    """같은 IP 의 6명이 정상 분량(각 40건)을 쏴도 429 가 없고, 한 명이 폭주하면 그 사람만 429."""
    rec = Recorder()
    room = Room(server, rec, 6, "syn-slow", ws=False)
    try:
        room.start()
        for _ in range(40):
            for p in room.players:
                assert p.post("investigate", {"locationId": "atrium"}).status_code != 429
        spam = room.players[0]
        codes = [spam.post("investigate", {"locationId": "atrium"}) for _ in range(60)]
        limited = [r for r in codes if r.status_code == 429]
        assert limited, "player spam was never limited"
        assert limited[0].json()["error"]["code"] == "rate_limited" and int(limited[0].headers["retry-after"]) >= 1
        # 다른 플레이어(같은 IP)는 영향 없음
        assert room.players[1].get("state").status_code == 200
        r = room.players[2].post("round/ready", {"roundIndex": 0})
        assert r.status_code != 429
    finally:
        room.close()


def test_polling_only_players_play_through_phase_changes(server):
    """WebSocket 없이(폴링 폴백) 동의·타이머 전환을 모두 관찰할 수 있다."""
    rec = Recorder()
    room = Room(server, rec, 4, "syn-location", ws=False)
    try:
        room.start()
        h = room.host
        assert all(p["connected"] is False for p in h.state()["players"])
        v0 = h.state()["version"]
        room.players[1].ready_round()
        wait_until(lambda: h.state()["roundReady"]["count"] == 1 and h.state()["version"] > v0, msg="poll sees consent")
        room.players[1].ready_round(agree=False)  # 동의 취소
        wait_until(lambda: h.state()["roundReady"]["count"] == 0, msg="poll sees cancel")
        room.wait_round("r-brief", timeout=10)  # 아무도 동의하지 않아도 타이머(실제 ticker)로 넘어간다
        assert leaks(rec, CULPRITS[4]) == []
    finally:
        room.close()


def test_consent_early_advance_cancel_and_stale(server):
    rec = Recorder()
    room = Room(server, rec, 5, "syn-slow")
    try:
        room.start()
        h = room.host
        ps = room.players
        for p in ps[:4]:
            assert p.ready_round().status_code == 200
        wait_until(lambda: h.ws.state["roundReady"]["count"] == 4, msg="4 consent push")
        time.sleep(0.8)
        assert room.phase() == "r-read"  # 한 명이 남아 있으면 넘어가지 않는다
        assert ps[0].ready_round(agree=False).status_code == 200  # 취소
        wait_until(lambda: h.ws.state["roundReady"]["count"] == 3, msg="cancel push")
        stale = ps[1].post("round/ready", {"roundIndex": 5})
        assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_round"
        assert ps[0].ready_round().status_code == 200
        assert ps[4].ready_round().status_code == 200
        room.wait_round("r-brief", timeout=3)  # 전원 동의 → 즉시
        # 지난 라운드의 지연 요청은 막힌다
        late = ps[2].post("round/ready", {"roundIndex": 0})
        assert late.status_code == 409
    finally:
        room.close()


def test_pause_resume_freezes_timer(server):
    rec = Recorder()
    room = Room(server, rec, 4, "syn-location")
    try:
        room.start()
        h = room.host
        assert room.players[1].post("pause").status_code == 403  # 방장만
        assert h.post("pause").status_code == 200
        wait_until(lambda: h.ws.state["phase"]["paused"] is True, msg="paused push")
        rem = h.state()["phase"]["pausedRemainingMs"]
        time.sleep(6.0)  # 라운드 5초보다 길게 멈춰 있어도 전환되지 않는다
        s = h.state()
        assert s["phase"]["roundId"] == "r-read" and s["phase"]["paused"] and s["phase"]["pausedRemainingMs"] == rem
        assert room.players[1].post("round/ready", {"roundIndex": 0}).status_code == 409  # 일시정지 중 행동 불가
        assert h.post("resume").status_code == 200
        room.wait_round("r-brief", timeout=8)
    finally:
        room.close()


# ───────────────────────── 서버 프로세스 kill → 재시작 복구 ─────────────────────────


def test_server_kill_and_restart_recovers_game(tmp_path_factory, scen_root):
    tmp = tmp_path_factory.mktemp("rs-restart")
    s1 = Server(tmp, scen_root).start()
    rec = Recorder()
    room = Room(s1, rec, 4, "syn-slow")
    try:
        room.start()
        room.consent_all()
        room.wait_round("r-brief", timeout=5)
        room.wait_round("r-intro", timeout=12)
        room.consent_all()
        room.wait_round("r-inv1", timeout=5)
        a = room.players[1]
        assert a.post("investigate", {"locationId": "atrium"}).status_code == 200
        before = a.state()
        mine_refs = {c["ref"] for c in before["evidence"]["mine"]}
        assert mine_refs
        s1.kill()  # 강제 종료
        for p in room.players:
            p.ws.close()
            p.ws = None
        with pytest.raises(httpx.HTTPError):
            httpx.get(s1.base + "/api/health", timeout=1)
        s2 = Server(tmp, scen_root, db=s1.db).start()
        try:
            for p in room.players:  # 같은 토큰으로 새 서버(새 포트)에 계속 접속
                p.http.base_url = s2.base
                p.server = s2
            after = a.state()
            assert after["phase"]["roundId"] == "r-inv1" and after["room"]["status"] == "RUNNING"
            assert {c["ref"] for c in after["evidence"]["mine"]} == mine_refs
            assert after["investigation"]["chargesLeft"] == before["investigation"]["chargesLeft"]
            assert after["phase"]["endsAt"] >= before["phase"]["endsAt"] - 1000
            for p in room.players:
                p.open_ws()
            wait_until(lambda: all(p.ws.state for p in room.players), msg="ws after restart")
            # 계속 진행 가능: 같은 장소 외 다른 장소 조사, 동의 → 전환
            assert a.post("investigate", {"locationId": "lab"}).status_code == 200
            assert a.post("investigate", {"locationId": "garden"}).status_code == 409
            assert leaks(rec, CULPRITS[4]) == []
        finally:
            for p in room.players:
                p.close()
            s2.stop()
    finally:
        s1.stop()


def test_restart_grace_extends_expired_timer(tmp_path_factory, scen_root):
    """서버 중단 중 만료된 라운드는 재시작 시 3초의 유예를 받고 그 뒤에 전환된다."""
    tmp = tmp_path_factory.mktemp("rs-grace")
    s1 = Server(tmp, scen_root, RESTART_GRACE_SEC="3").start()
    room = Room(s1, Recorder(), 4, "syn-location", ws=False)
    try:
        room.start()
        before = room.host.state()
        assert before["phase"]["roundId"] == "r-read"
        s1.kill()
        time.sleep(6)  # 5초 타이머가 서버 없이 만료
        s2 = Server(tmp, scen_root, db=s1.db, RESTART_GRACE_SEC="3").start()
        try:
            # 새 HTTP 클라이언트 4개를 초기화하는 동안 유예가 끝날 수 있다.
            # 실제 조회에 쓰는 기존 방장 클라이언트의 목적지만 바꾼다.
            room.host.http.base_url = s2.base
            now = room.host.state()
            assert now["phase"]["roundId"] == "r-read"  # 아직 같은 라운드 (유예)
            assert now["serverTime"] >= before["phase"]["endsAt"]
            assert 0 < now["phase"]["endsAt"] - now["serverTime"] <= 3000
            wait_until(lambda: room.host.state()["phase"]["roundId"] == "r-brief", timeout=8, msg="advance after grace")
        finally:
            s2.stop()
    finally:
        for p in room.players:
            p.http.close()
        s1.stop()


def test_paused_room_survives_long_outage_and_resumes_by_new_cap(tmp_path_factory, scen_root):
    """DESIGN §25: 일시정지 중 서버가 일시정지 상한을 넘겨 멈춰도 재시작 직후 자동 재개되지 않고, 상한이 재시작부터 다시 센다."""
    tmp = tmp_path_factory.mktemp("rs-pause")
    # 상한을 넉넉히(8초) 잡는다: 4초는 CPU 가 바쁠 때 재시작~첫 조회 사이 지연만으로 정상 자동 재개가 단언 앞에 끼어들 수 있었다.
    env = {"PAUSE_MAX_SEC": "8"}
    s1 = Server(tmp, scen_root, **env).start()
    room = Room(s1, Recorder(), 4, "syn-slow", ws=False)
    try:
        room.start()
        assert room.host.post("pause").status_code == 200
        rem = room.host.state()["phase"]["pausedRemainingMs"]
        s1.kill()
        time.sleep(9)  # 일시정지 상한(8초)보다 오래 중단
        s2 = Server(tmp, scen_root, db=s1.db, **env).start()
        t_restart = time.monotonic()
        try:
            room.host.http.base_url = s2.base
            st = room.host.state()
            assert st["phase"]["paused"] is True and st["phase"]["pausedRemainingMs"] >= min(rem, 2000)
            time.sleep(1.5)  # 구 정책이었다면 첫 tick(0.2초)에 이미 자동 재개됐을 시간
            assert room.host.state()["phase"]["paused"] is True
            wait_until(lambda: room.host.state()["phase"]["paused"] is False, timeout=40, msg="auto resume by new cap")
            assert time.monotonic() - t_restart >= 5.0  # 재시작 시점부터 ~8초 뒤 (기동 지연 여유 3초)
        finally:
            s2.stop()
    finally:
        for p in room.players:
            p.http.close()
        s1.stop()


def test_no_server_errors_or_tracebacks_in_shared_server_log(server):
    log = server.log_text()
    assert "Traceback" not in log and "ticker error" not in log
