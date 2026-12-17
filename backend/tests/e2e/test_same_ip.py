"""수락 8 — 같은 공인 IP: 한 방 6명 전원의 REST + WebSocket(재접속 중복 포함)이 한도에 걸리지 않고 한 판을 끝낸다. 기본 한도 설정 그대로."""
import pytest

from . import flows
from .harness import G, SYN_ROOT, close_ws, norm, open_ws, recv_state, wait_for

NAT = "198.51.100.77"
MODES = {"direct": dict(trusted_proxy=False, xff=None, ip="testclient"),
         "proxy": dict(trusted_proxy=True, xff=NAT, ip=NAT),
         "proxy_spoofed_prefix": dict(trusted_proxy=True, xff=f"1.2.3.4, {NAT}", ip=NAT)}


@pytest.fixture(params=list(MODES))
def lan(request, envs):
    m = MODES[request.param]
    # 한도는 기본값 그대로 (create_limit=60, 방장 1명당 LOBBY 50 ...)
    env = envs(SYN_ROOT, trusted_proxy=m["trusted_proxy"], create_limit=60, max_lobbies_per_ip=50, max_lobby_rooms=500)
    headers = {"X-Forwarded-For": m["xff"]} if m["xff"] else {}
    env.client.headers.update(headers)
    env.lan_headers, env.lan_ip = headers, m["ip"]
    return env


def test_six_players_one_ip_play_a_full_game_with_sockets_and_reconnect_overlap(lan):
    env = lan
    g = G.create(env, "syn-location", 6)  # 방 생성 1 + 입장 5 + 준비 6 + 시작 1 = 모두 같은 IP
    socks = []
    try:
        for p in g.players:
            socks.append(open_ws(env, g.code, p.token, headers=env.lan_headers))
        for cm, ws in socks:
            assert recv_state(ws)["room"]["status"] == "RUNNING"
        assert wait_for(lambda: len(env.hub.presence(g.room_id)) == 6)
        assert env.hub._ip_total == {env.lan_ip: 6}
        # 재접속 중복: 모두 새 소켓을 열고 옛 소켓은 아직 열려 있다 (한 IP 에 12)
        socks2 = []
        for p in g.players:
            socks2.append(open_ws(env, g.code, p.token, headers=env.lan_headers))
        try:
            for cm, ws in socks2:
                assert recv_state(ws)["room"]["status"] == "RUNNING"
            assert env.hub._ip_total == {env.lan_ip: 12}
            # 실제 접속 상태(강제 presence 없음)로 all_ready 조기 진행
            g.ready_all()
            assert g.state(g.players[0])["phase"]["roundId"] == "r-brief"
            assert wait_for(lambda: len(env.hub.presence(g.room_id)) == 6)
            for cm, _ in socks:  # 옛 소켓 정리
                close_ws(cm)
            assert wait_for(lambda: env.hub._ip_total == {env.lan_ip: 6})
            assert len(env.hub.presence(g.room_id)) == 6
            g.walk_to("r-vote")
            s = flows.vote_phase(g, "caught")
            assert s["room"]["status"] == "FINISHED"
            # 새 소켓은 끝까지 프레임을 받았고 마지막 프레임은 REST 와 같다
            for p, (cm, ws) in zip(g.players, socks2):
                rest = g.state(p)
                fr = recv_state(ws, lambda st, v=rest["version"]: st["version"] == v)
                assert fr["room"]["status"] == "FINISHED" and fr["result"] == rest["result"]
        finally:
            for cm, _ in socks2:
                close_ws(cm)
    finally:
        for cm, _ in socks:
            close_ws(cm)
    assert wait_for(lambda: not env.hub._ip_total and not env.hub._conns)
    # 시작된 방에 늦게 온 사람은 한도가 아니라 room_started
    from .harness import rid
    late = env.client.post(f"/api/rooms/{g.code}/join", json={"requestId": rid(), "nickname": "늦음"})
    assert late.status_code == 409 and late.json()["error"]["code"] == "room_started"


def test_three_rooms_of_six_behind_one_nat(lan):
    env = lan
    games = [G.create(env, "syn-location", 6) for _ in range(3)]
    socks = []
    try:
        for g in games:
            for p in g.players:
                socks.append((g, p, open_ws(env, g.code, p.token, headers=env.lan_headers)))
        for g, p, (cm, ws) in socks:
            assert recv_state(ws)["room"]["status"] == "RUNNING"
        assert env.hub._ip_total == {env.lan_ip: 18}
        for g in games:
            g.ready_all()
            assert g.state(g.players[0])["phase"]["roundId"] == "r-brief"
    finally:
        for _, _, (cm, _) in socks:
            close_ws(cm)
