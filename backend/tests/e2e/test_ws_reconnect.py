"""수락 6 — 재접속·폴링 대체. WebSocket 프레임 = 같은 version 의 REST /state, 복구 코드(토큰 회전), 두 번째 기기, 개인 기록 비노출."""
import json

import pytest

from . import flows
from .harness import G, close_ws, closed_code, norm, open_ws, recv_state, wait_for, walk_keys

BOARD_KEYS = {"note", "noteRev", "suspectId", "starred"}


def norm_nc(state: dict) -> str:
    """접속 표시(connected)만 뺀 비교 — 소켓이 차례로 붙는 순간의 첫 프레임용."""
    d = json.loads(json.dumps(state))
    d.pop("serverTime", None)
    for pl in d["players"]:
        pl.pop("connected")
    if "roundReady" in d:
        for m in d["roundReady"]["members"]:
            m.pop("connected")
    return json.dumps(d, sort_keys=True, ensure_ascii=False)


class Socks:
    def __init__(self, g: G):
        self.g, self.cms, self.ws = g, [], {}

    def open_all(self, players=None):
        for p in players or self.g.players:
            cm, ws = open_ws(self.g.env, self.g.code, p.token)
            self.cms.append(cm)
            self.ws[p.id] = ws
        return self

    def close(self):
        for cm in self.cms:
            close_ws(cm)

    def compare(self, players=None):
        """모든 소켓의 프레임이 그 version 의 REST /state 와 같다 (serverTime 제외). 직전에 상태 변화가 있어야 한다."""
        g = self.g
        for p in players or g.players:
            rest = g.state(p)
            frame = recv_state(self.ws[p.id], lambda s, v=rest["version"]: s["version"] == v)
            assert norm(frame) == norm(rest), p.id
            if g.leaks:
                g.leaks.check(p, "ws", json.dumps(frame, ensure_ascii=False), "application/json")
            assert not (walk_keys(frame) & BOARD_KEYS), "board key leaked into WS frame"


@pytest.fixture
def socks():
    made = []

    def _mk(g):
        s = Socks(g)
        made.append(s)
        return s

    yield _mk
    for s in made:
        s.close()


def test_ws_frames_equal_rest_state_through_a_whole_game(syn_env, socks):
    g = G.create(syn_env, "syn-location", 6)
    sk = socks(g).open_all()
    for p in g.players:  # 첫 프레임
        first = recv_state(sk.ws[p.id])
        rest = g.state(p)
        assert first["version"] == rest["version"] and norm_nc(first) == norm_nc(rest)
    assert wait_for(lambda: len(syn_env.hub.presence(g.room_id)) == 6)
    # 실제 접속 상태로 all_ready 가 조기 진행된다 (강제 presence 없음)
    g.ready_all()
    sk.compare()
    assert g.state(g.players[0])["phase"]["roundId"] == "r-brief"
    g.step()
    sk.compare()
    g.ready_all()
    sk.compare()
    assert g.state(g.players[0])["phase"]["roundId"] == "r-inv1"
    for i, p in enumerate(g.players):
        assert g.inv(p, location=flows.PLAN1_6[i][0]).status_code == 200
    sk.compare()
    cards = g.state(g.players[0])["evidence"]["mine"]
    assert g.share(g.players[0], cards[0]["ref"]).status_code == 200
    sk.compare()
    g.walk_to("r-vote")
    sk.compare()
    cul = g.culprit_id
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = g.char_of[g.non_culprits()[0].id]
    for voter, target in list(plan.items())[:-1]:
        assert g.vote(g.by_char(voter), target).status_code == 200
    sk.compare()  # 투표 중에는 득표가 프레임에 없다
    voter, target = list(plan.items())[-1]
    assert g.vote(g.by_char(voter), target).status_code == 200
    sk.compare()
    for _ in range(4):
        g.step()
        sk.compare()
    assert g.state(g.players[0])["room"]["status"] == "FINISHED"


def test_polling_only_matches_ws_and_versions_are_monotonic(syn_env, socks):
    g = G.create(syn_env, "syn-location", 5)
    versions = []
    for _ in range(12):
        s = g.state(g.players[2])
        versions.append(s["version"])
        assert all(pl["connected"] is False for pl in s["players"])  # 폴링만: 접속자 없음
        g.step()
    assert versions == sorted(versions) and len(set(versions)) == len(versions)
    # 이제 소켓 하나를 열면 첫 프레임이 REST 와 같다
    sk = socks(g).open_all([g.players[2]])
    fr = recv_state(sk.ws[g.players[2].id])
    rest = g.state(g.players[2])
    assert fr["version"] == rest["version"]
    assert norm_nc(fr) == norm_nc(rest)


def test_reconnect_after_missed_updates_and_duplicate_sockets(syn_env, socks):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-inv1")
    p, q = g.players[3], g.players[0]
    sk = socks(g)
    cm1, ws1 = open_ws(syn_env, g.code, p.token)
    recv_state(ws1)
    close_ws(cm1)
    assert g.inv(q, location="atrium").status_code == 200
    assert g.inv(p, location="lab").status_code == 200
    g.step()  # r-talk1
    # 재접속 (한 소켓은 새로, 한 소켓은 겹쳐서)
    cm2, ws2 = open_ws(syn_env, g.code, p.token)
    cm3, ws3 = open_ws(syn_env, g.code, p.token)
    try:
        f2, f3 = recv_state(ws2), recv_state(ws3)
        rest = g.state(p)
        assert norm_nc(f2) == norm_nc(rest) == norm_nc(f3)
        assert f2["phase"]["roundId"] == "r-talk1" and f2["evidence"]["mine"]
        g.step()  # 알림은 두 소켓 모두에게
        r2 = recv_state(ws2, lambda s: s["phase"]["roundId"] == "r-inv2")
        r3 = recv_state(ws3, lambda s: s["phase"]["roundId"] == "r-inv2")
        assert norm(r2) == norm(r3)
    finally:
        close_ws(cm2)
        close_ws(cm3)


def test_board_data_never_in_ws_frames_and_board_writes_do_not_notify(syn_env, socks):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-inv1")
    p0, p1 = g.players[0], g.players[1]
    assert g.inv(p0, location="atrium").status_code == 200
    ref = g.state(p0)["evidence"]["mine"][0]["ref"]
    sk = socks(g).open_all()
    for p in g.players:
        recv_state(sk.ws[p.id])
    notified0 = len(syn_env.notifier.notified)
    v0 = g.row()["version"]
    me = g.char_of[p0.id]
    sus = next(c for c in g.variant["cast"] if c != me)
    assert g.post(p0, "me/notes", {"text": "SENTINEL_NOTE_WSLEAK private thought", "baseRev": 0}).status_code == 200
    assert g.post(p0, "me/star", {"ref": ref, "starred": True}).status_code == 200
    assert g.post(p0, "me/suspect", {"suspectId": sus}).status_code == 200
    assert len(syn_env.notifier.notified) == notified0  # 개인 기록 쓰기는 알림 없음
    assert g.row()["version"] == v0  # version 불변
    # 다른 사람의 행동으로 모두에게 프레임이 가도 개인 기록은 어디에도 없다
    assert g.inv(p1, location="vault").status_code == 200
    for p in g.players:
        rest = g.state(p)
        fr = recv_state(sk.ws[p.id], lambda s, v=rest["version"]: s["version"] == v)
        text = json.dumps(fr, ensure_ascii=False)
        assert "SENTINEL_NOTE_WSLEAK" not in text
        assert not (walk_keys(fr) & BOARD_KEYS) and not (walk_keys(rest) & BOARD_KEYS)
        assert "SENTINEL_NOTE_WSLEAK" not in json.dumps(rest, ensure_ascii=False)


def test_recovery_code_rotates_token_and_keeps_board_and_evidence(syn_env, socks):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-inv1")
    p = g.players[2]
    for loc in ("garden", "vault"):
        assert g.inv(p, location=loc).status_code == 200
    ref = g.state(p)["evidence"]["mine"][0]["ref"]
    assert g.post(p, "me/notes", {"text": "SENTINEL_NOTE_RECOVER 메모", "baseRev": 0}).status_code == 200
    assert g.post(p, "me/star", {"ref": ref, "starred": True}).status_code == 200
    sus = next(c for c in g.variant["cast"] if c != g.char_of[p.id])
    assert g.post(p, "me/suspect", {"suspectId": sus}).status_code == 200
    snap_state = g.state(p)
    snap_board = g.board(p)
    snap_role = g.role(p)
    old_token = p.token
    rc = g.post(p, "me/recovery-code")
    assert rc.status_code == 200
    code = rc.json()["recoveryCode"]
    # 옛 토큰으로 열린 소켓은 복구와 함께 끊긴다
    cm_old, ws_old = open_ws(syn_env, g.code, old_token)
    recv_state(ws_old)
    r = syn_env.client.post(f"/api/rooms/{g.code}/recover", json={"seatNo": p.seat, "recoveryCode": code})
    assert r.status_code == 200, r.text
    new_token = r.json()["token"]
    assert r.json()["playerId"] == p.id and new_token != old_token
    assert closed_code(ws_old) in (4001, 4401)
    close_ws(cm_old)
    # 옛 토큰은 모든 곳에서 401
    for tail in ("state", "me/board", "me/role"):
        assert g.get(p, tail, token=old_token).status_code == 401
    assert g.post(p, "investigate", {"locationId": "lab"}, token=old_token).status_code == 401
    assert g.post(p, "me/notes", {"text": "x", "baseRev": 1}, token=old_token).status_code == 401
    assert syn_env.client.post(f"/api/rooms/{g.code}/recover", json={"seatNo": p.seat, "recoveryCode": "WRONG-CODE"}).status_code == 400
    # 두 번째 기기 = 새 토큰: 같은 상태·증거·개인 기록·역할
    st = g.get(p, "state", token=new_token)
    assert st.status_code == 200
    assert st.json()["evidence"] == snap_state["evidence"] and st.json()["you"] == snap_state["you"]
    assert g.get(p, "me/board", token=new_token).json() == snap_board
    assert g.get(p, "me/role", token=new_token).json() == snap_role
    # 새 토큰으로 소켓이 열리고 프레임이 REST 와 같다
    cm_new, ws_new = open_ws(syn_env, g.code, new_token)
    try:
        fr = recv_state(ws_new)
        rest = g.get(p, "state", token=new_token).json()
        assert norm(fr) == norm(rest)
        # 기록 이어쓰기 (baseRev 유지) 와 조사 계속
        b = g.post(p, "me/notes", {"text": "SENTINEL_NOTE_RECOVER 메모 + 이어쓰기", "baseRev": snap_board["noteRev"]}, token=new_token)
        assert b.status_code == 200 and b.json()["noteRev"] == snap_board["noteRev"] + 1
        assert g.post(p, "investigate", {"locationId": "atrium"}, token=new_token).status_code == 409  # 횟수 소진 상태 유지
    finally:
        close_ws(cm_new)
    # 다른 플레이어는 영향 없음
    assert g.state(g.players[0])["you"]["playerId"] == g.players[0].id
    # 복구 뒤 방장이면 방장 유지
    h = g.host
    code_h = g.post(h, "me/recovery-code").json()["recoveryCode"]
    nt = syn_env.client.post(f"/api/rooms/{g.code}/recover", json={"seatNo": h.seat, "recoveryCode": code_h}).json()["token"]
    assert g.get(h, "state", token=nt).json()["you"]["isHost"] is True
