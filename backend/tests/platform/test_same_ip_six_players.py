"""§5.4 같은 공인 IP 에서의 6인(및 NAT 뒤 여러 방) 정당한 사용이 어떤 한도에도 걸리지 않는다.

세 가지 배치: TRUSTED_PROXY=0(소켓 상대 주소), TRUSTED_PROXY=1 + 모두 같은 가장 오른쪽 X-Forwarded-For,
TRUSTED_PROXY=1 + 클라이언트가 왼쪽에 서로 다른 값을 위조해도 가장 오른쪽 값이 같으면 같은 IP.
"""
import threading
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.realtime import hub as hubmod
from tests.integration.helpers import SCENARIO, P, create_room, rid
from tests.platform.conftest import close_ws, closed_code, open_ws, recv_state, url, wait_for

NAT = "198.51.100.77"
MODES = {
    "direct": dict(trusted_proxy=False, xff="6.6.6.6", ip="testclient"),  # XFF 는 무시된다
    "proxy": dict(trusted_proxy=True, xff=NAT, ip=NAT),
    "proxy_spoofed_prefix": dict(trusted_proxy=True, xff=f"1.2.3.4, {NAT}", ip=NAT),
}


@pytest.fixture(params=list(MODES))
def lan(request, make_client):
    m = MODES[request.param]
    c = make_client(trusted_proxy=m["trusted_proxy"])
    c.headers.update({"X-Forwarded-For": m["xff"]})
    c.lan_headers = {"X-Forwarded-For": m["xff"]}
    c.lan_ip = m["ip"]
    return c


def ws_open(c, code, token):
    return open_ws(c, code, token, headers=c.lan_headers)


def started(c, size=6):
    room = create_room(c, size)
    for i in range(1, size):
        room.join(f"참가자{i}")
    room.ready_all()
    room.start()
    return room


def test_six_players_rest_ws_and_reconnect_overlap_from_one_ip(lan):
    c = lan
    hub = c.app.state.hub
    room = create_room(c, 6)
    for i in range(1, 6):
        room.join(f"참가자{i}")
    assert [p.seat for p in room.players] == [1, 2, 3, 4, 5, 6]
    # 6 개 소켓 동시
    socks = [ws_open(c, room.code, p.token) for p in room.players]
    try:
        for _, ws in socks:
            assert recv_state(ws)["room"]["status"] == "LOBBY"
        assert hub._ip_total == {c.lan_ip: 6}  # 모두 같은 IP 로 센다
        room.ready_all()
        room.start()
        for _, ws in socks:
            assert recv_state(ws, lambda s: s["room"]["status"] == "RUNNING")["room"]["status"] == "RUNNING"
        # 재접속 중복: 모두가 옛 소켓을 닫기 전에 새 소켓을 연다 (방당 12 = 6 x 2 까지 허용)
        socks2 = [ws_open(c, room.code, p.token) for p in room.players]
        try:
            for _, ws in socks2:
                assert recv_state(ws)["room"]["status"] == "RUNNING"
            assert hub._ip_total == {c.lan_ip: 12}
            assert len(hub._conns[next(iter(hub._conns))]) == 12
            assert sorted(hub.presence(next(iter(hub._conns)))) == sorted(p.id for p in room.players)
            for cm, _ in socks:  # 옛 소켓 정리
                close_ws(cm)
            assert wait_for(lambda: hub._ip_total == {c.lan_ip: 6})
            # 정리 후에도 모두 접속 중 + 새 소켓은 계속 상태를 받는다
            assert room.get(room.players[0], "state").json()["players"][3]["connected"] is True
            assert room.post(room.players[2], "leave").status_code == 200
            for _, ws in socks2:
                recv_state(ws, lambda s: True)
        finally:
            for cm, _ in socks2:
                close_ws(cm)
    finally:
        for cm, _ in socks:
            close_ws(cm)
    assert wait_for(lambda: not hub._conns and not hub._ip_total and not hub._ip_pending)


def test_three_rooms_of_six_behind_one_nat_with_full_reconnect_overlap(lan):
    """18 명(방 3개) + 전원 동시 재접속 중복 = 36 소켓이 한 IP 에서 모두 받아들여진다 (예전 한도 30 은 여기서 막혔다)."""
    c = lan
    hub = c.app.state.hub
    rooms = [started(c, 6) for _ in range(3)]  # 방 생성 3회, 입장 15회, 준비 18회, 시작 3회
    first, second = [], []
    try:
        for r in rooms:
            for p in r.players:
                first.append(ws_open(c, r.code, p.token))
        for _, ws in first:
            assert recv_state(ws)["room"]["status"] == "RUNNING"
        for r in rooms:
            for p in r.players:
                second.append(ws_open(c, r.code, p.token))
        for _, ws in second:
            assert recv_state(ws)["room"]["status"] == "RUNNING"
        assert hub._ip_total == {c.lan_ip: 36}
        assert hubmod.MAX_PER_IP >= 36 and hubmod.MAX_PENDING_PER_IP >= 18
        assert all(len(s) == 12 for s in hub._conns.values()) and len(hub._conns) == 3
    finally:
        for cm, _ in second + first:
            close_ws(cm)
    assert wait_for(lambda: not hub._conns and not hub._ip_total)


def test_practical_ip_socket_limit_is_60_and_rejected_before_accept(make_client):
    """한 IP 의 소켓 상한(60): 6인 방 5개의 전원 재접속 중복(60)까지 허용, 61번째는 accept 전에 4429."""
    c = make_client(trusted_proxy=False)
    hub = c.app.state.hub
    rooms = [started(c, 6) for _ in range(5)]
    socks = []
    try:
        for r in rooms:
            for p in r.players:
                for _ in range(2):
                    cm, ws = open_ws(c, r.code, p.token)
                    socks.append((cm, ws))
                    recv_state(ws)  # 인증이 끝나야 다음 소켓을 연다 (인증 전 소켓 20개 한도는 별도 테스트)
        assert hub._ip_total == {"testclient": 60}
        with pytest.raises(WebSocketDisconnect) as e:
            with c.websocket_connect(url(rooms[0].code)):
                pass
        assert e.value.code == 4429
    finally:
        for cm, _ in socks:
            close_ws(cm)
    assert wait_for(lambda: not hub._ip_total)


def test_pending_cap_allows_a_whole_nat_to_reconnect_at_once(make_client):
    """18 명(방 3개)이 동시에 연결하고 모두 인증 전(pending)인 순간에도 거절이 없다. 21번째 pending 만 거절."""
    c = make_client(trusted_proxy=False)
    hub = c.app.state.hub
    rooms = [started(c, 6) for _ in range(3)]
    players = [(r.code, p) for r in rooms for p in r.players]
    n = len(players)
    connected = threading.Barrier(n)
    results: list = [None] * n
    errs: list = []

    def run(i):
        code, p = players[i]
        cm = None
        try:
            cm = c.websocket_connect(url(code))
            ws = cm.__enter__()  # accept 까지 끝남 = 서버에서는 인증 전(pending)
            connected.wait(timeout=30)  # 18개가 전부 pending 인 순간
            ws.send_json({"type": "auth", "token": p.token})
            results[i] = recv_state(ws)["room"]["status"]
        except BaseException as e:  # noqa: BLE001
            errs.append(repr(e))
        finally:
            if cm is not None:
                close_ws(cm)

    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not errs, errs
    assert results == ["RUNNING"] * n
    # 상한 자체는 유지: 21 번째 인증 전 소켓은 막는다
    taken = [hub._ip_enter("203.0.113.1") for _ in range(hub.max_pending_per_ip + 1)]
    assert taken == [True] * hub.max_pending_per_ip + [False]
    for _ in range(hub.max_pending_per_ip):
        hub._ip_leave("203.0.113.1", True)
    assert not hub._ip_total


def test_create_join_and_lookup_limits_do_not_block_normal_use(lan):
    c = lan
    ctx = c.app.state.ctx
    rooms = [started(c, 6) for _ in range(3)]
    # 방 코드가 맞는 조회/입장은 '없는 방 추측' 카운터를 올리지 않는다
    for r in rooms:
        for _ in range(5):
            assert c.get(f"/api/rooms/{r.code}/preview").status_code == 200
    assert not ctx.throttle._ip_miss and not ctx.throttle._ip_fail
    # 시작된 방에 늦게 온 사람은 409 room_started (추측 카운터 아님)
    late = c.post(f"/api/rooms/{rooms[0].code}/join", json={"requestId": rid(), "nickname": "늦음"})
    assert late.status_code == 409 and late.json()["error"]["code"] == "room_started"
    assert not ctx.throttle._ip_miss
    # 같은 IP 에서 방 12개를 연달아 만들 수 있다 (한도: 10분당 60개 생성, 동시에 열린 로비 50개)
    for _ in range(12):
        assert create_room(c, 4).code
    assert ctx.create_limiter.retry_after(c.lan_ip) == 0


def test_mistyped_code_budget_is_30_per_ip_per_10_minutes_documented(make_client, clock):
    """같은 NAT 의 사람들이 틀린 방 코드를 합쳐서 30번 넘게(31번 실패한 뒤, 32번째 요청부터) 시도하면 그 IP 의 모든 조회가 429 (브루트포스 방어의 대가). 10분 뒤 풀린다."""
    c = make_client(trusted_proxy=False)
    room = create_room(c, 4)
    for i in range(31):
        assert c.get(f"/api/rooms/ZZZZ{i % 10 + 2}Z/preview").status_code == 404
    r = c.get(f"/api/rooms/{room.code}/preview")  # 올바른 코드도 막힌다
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    clock.advance(10 * 60 * 1000 + 1)
    assert c.get(f"/api/rooms/{room.code}/preview").status_code == 200
