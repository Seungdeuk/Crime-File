"""다중 기기(복구)·WebSocket/REST/재접속 일치."""
import json
import threading
import time

from .helpers import P, rid


def norm(state: dict) -> dict:
    s = json.loads(json.dumps(state))
    s.pop("serverTime", None)
    for pl in s.get("players", []):
        pl.pop("connected", None)  # 접속 표시는 소켓 수에 따라 달라지는 값
    return s


class WS:
    def __init__(self, client, code, token):
        self.cm = client.websocket_connect(f"/api/rooms/{code}/ws")
        self.ws = self.cm.__enter__()
        self.ws.send_json({"type": "auth", "token": token})

    def recv(self, timeout=8.0):
        box = []

        def run():
            try:
                box.append(("ok", self.ws.receive_json()))
            except BaseException as e:  # noqa
                box.append(("err", e))

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(timeout)
        if not box:
            raise TimeoutError("no WS message")
        if box[0][0] == "err":
            raise box[0][1]
        return box[0][1]

    def recv_state(self, timeout=8.0):
        while True:
            m = self.recv(timeout)
            if m["type"] == "state":
                return m["payload"]

    def recv_until(self, pred, timeout=10.0):
        end = time.time() + timeout
        while time.time() < end:
            s = self.recv_state(max(0.5, end - time.time()))
            if pred(s):
                return s
        raise AssertionError("condition not reached")

    def close(self):
        try:
            self.cm.__exit__(None, None, None)
        except Exception:
            pass


def test_recovered_device_sees_same_boxes_and_old_token_dead(syn):
    g = syn
    g.goto("r-inv1")
    a = g.players[1]
    g.inv(a, "atrium")
    ref = g.state(a)["evidence"]["mine"][0]["ref"]
    g.share(a, ref)
    before = g.state(a)
    code = g.post(a, "me/recovery-code").json()["recoveryCode"]
    r = g.client.post(f"/api/rooms/{g.code}/recover", json={"seatNo": a.seat, "recoveryCode": code})
    assert r.status_code == 200
    new = P(a.id, r.json()["token"], a.seat, a.nick)
    after = g.state(new)
    assert norm(after["evidence"]) == norm(before["evidence"])
    assert after["investigation"] == before["investigation"]
    assert g.get(a, "state").status_code == 401
    assert g.inv(a, "lab").status_code == 401
    # 새 기기에서 계속 조사: 횟수는 계정(플레이어) 기준으로 이어진다
    assert g.inv(new, "lab").status_code == 200
    assert g.inv(new, "garden").status_code == 409
    # 같은 플레이어의 새 토큰으로 같은 이미지를 본다
    img = next(c for c in g.state(new)["evidence"]["mine"] if c["type"] == "image")
    assert g.client.get(img["content"]["image"]["url"], headers=new.h).status_code == 200


def test_ws_frames_equal_rest_after_actions(syn):
    g = syn
    a, b = g.players[1], g.players[2]
    g.goto("r-inv1")
    wa, wb = WS(g.client, g.code, a.token), WS(g.client, g.code, b.token)
    try:
        fa, fb = wa.recv_state(), wb.recv_state()
        assert norm(fa) == norm(g.state(a)) and norm(fb) == norm(g.state(b))
        g.inv(a, "atrium")
        sa = wa.recv_until(lambda s: s["version"] > fa["version"])
        assert sa["evidence"]["mine"] and norm(sa) == norm(g.state(a))
        # b 의 프레임에는 a 의 증거가 없다
        sb = wb.recv_until(lambda s: s["version"] > fb["version"])
        assert sb["evidence"]["mine"] == [] and norm(sb) == norm(g.state(b))
        ref = sa["evidence"]["mine"][0]["ref"]
        g.share(a, ref)
        sb2 = wb.recv_until(lambda s: s["evidence"]["shared"])
        assert [c["ref"] for c in sb2["evidence"]["shared"]] == [ref] and norm(sb2) == norm(g.state(b))
    finally:
        wa.close()
        wb.close()


def test_reconnect_and_poll_are_identical(syn):
    g = syn
    g.goto("r-inv1")
    a = g.players[1]
    g.inv(a, "lab")
    w1 = WS(g.client, g.code, a.token)
    s1 = w1.recv_state()
    w1.close()
    w2 = WS(g.client, g.code, a.token)
    try:
        s2 = w2.recv_state()
    finally:
        w2.close()
    assert norm(s1) == norm(s2) == norm(g.state(a)) == norm(g.state(a))


def test_state_is_deterministic_across_calls_and_players_same_order(syn):
    g = syn
    g.goto("r-inv1")
    a, b = g.players[:2]
    g.inv(a, "atrium")
    g.inv(b, "atrium")
    sa = g.state(a)["evidence"]["mine"]
    sb = g.state(b)["evidence"]["mine"]
    assert [c["ref"] for c in sa] == [c["ref"] for c in sb]
    assert g.state(a)["evidence"]["mine"] == sa
