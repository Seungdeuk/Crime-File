"""§5.5 재접속 중 일시적 중복 연결: 새 소켓이 옛 소켓보다 먼저 열리거나 옛 소켓이 반쯤 죽어 있어도 일관·정리·접속 표시.

정책(hub.py 문서 참조): 플레이어당(5)/방당 한도에 걸리면 같은 플레이어의 **반쯤 죽은**(STALE_SEC 이상 무수신) 가장 오래된 소켓을
4410 으로 닫고 새 소켓을 받는다. 살아 있는 소켓은 밀어내지 않고 새 소켓을 4429 로 거절한다(기존 Security 테스트와 동일).
"""
from tests.integration.helpers import full_room
from tests.platform.conftest import close_ws, closed_code, norm, open_ws, recv_state, room_id, wait_for


def _conns(hub, rid_, player_id):
    return [c for c in list(hub._conns.get(rid_, ())) if c.player_id == player_id]


def _age(hub, rid_, player_id, secs=1000.0):
    """그 플레이어의 모든 현재 소켓을 '오래 조용한' 상태로 만든다 (반쯤 죽은 소켓 시뮬레이션)."""
    for c in _conns(hub, rid_, player_id):
        c.last_recv -= secs


def test_new_socket_before_old_closes_both_get_consistent_frames(client, ctx, hub):
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    p, other = room.players[1], room.players[2]
    cm1, ws1 = open_ws(client, room.code, p.token)
    recv_state(ws1)
    cm2, ws2 = open_ws(client, room.code, p.token)  # 옛 소켓이 아직 열려 있다
    try:
        recv_state(ws2)
        assert len(_conns(hub, rid_, p.id)) == 2
        assert room.post(other, "ready", {"ready": True}).status_code == 200
        pred = lambda s: any(x["ready"] for x in s["players"])  # noqa: E731
        s1, s2 = recv_state(ws1, pred), recv_state(ws2, pred)
        assert norm(s1) == norm(s2)  # 같은 플레이어 기준 같은 상태
        assert s1["you"]["playerId"] == p.id
        # 옛 소켓을 닫아도 접속 상태가 꺼지지 않는다
        close_ws(cm1)
        assert wait_for(lambda: len(_conns(hub, rid_, p.id)) == 1)
        assert p.id in hub.presence(rid_)
        assert room.post(room.players[3], "ready", {"ready": True}).status_code == 200
        s = recv_state(ws2, lambda s: sum(1 for x in s["players"] if x["ready"]) == 2)
        assert next(x for x in s["players"] if x["seatNo"] == p.seat)["connected"] is True
    finally:
        close_ws(cm1)
        close_ws(cm2)
    assert wait_for(lambda: not hub._conns and not hub._ip_total)  # 모두 정리


def test_presence_goes_off_only_when_last_socket_closes(client, ctx, hub):
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    p, watcher = room.players[1], room.players[2]
    cmw, wsw = open_ws(client, room.code, watcher.token)
    cm1, ws1 = open_ws(client, room.code, p.token)
    cm2, ws2 = open_ws(client, room.code, p.token)
    try:
        for ws in (wsw, ws1, ws2):
            recv_state(ws)
        mine = lambda s: next(x for x in s["players"] if x["seatNo"] == p.seat)["connected"]  # noqa: E731
        rest = lambda: next(x for x in room.get(watcher, "state").json()["players"] if x["seatNo"] == p.seat)["connected"]  # noqa: E731
        assert rest() is True  # 접속 중으로 보인다
        close_ws(cm1)
        assert wait_for(lambda: len(_conns(hub, rid_, p.id)) == 1)
        assert p.id in hub.presence(rid_) and rest() is True
        close_ws(cm2)
        assert recv_state(wsw, lambda s: not mine(s))  # 마지막 소켓이 닫히자 꺼진다
        assert p.id not in hub.presence(rid_)
    finally:
        for cm in (cm1, cm2, cmw):
            close_ws(cm)


def test_overlapping_host_reconnect_never_arms_grace(client, ctx, hub):
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    host, p1 = room.players[:2]
    cm1, ws1 = open_ws(client, room.code, p1.token)
    cmh, wsh = open_ws(client, room.code, host.token)
    try:
        recv_state(ws1)
        recv_state(wsh)
        cmh2, wsh2 = open_ws(client, room.code, host.token)  # 새 소켓 먼저
        try:
            recv_state(wsh2)
            close_ws(cmh)  # 그다음 옛 소켓
            wait_for(lambda: False, 0.3)
            assert rid_ not in hub._host_pending  # 방장은 한 순간도 끊기지 않았다
            assert hub.evaluate_host_grace(rid_, 10**15) is None
            assert room.get(host, "state").json()["you"]["isHost"] is True
        finally:
            close_ws(cmh2)
    finally:
        close_ws(cmh)
        close_ws(cm1)


def test_half_dead_old_socket_is_replaced_at_cap_and_closed_with_4410(client, ctx, hub):
    hub.max_per_player = 2
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    p, other = room.players[1], room.players[2]
    cm1, ws1 = open_ws(client, room.code, p.token)
    recv_state(ws1)
    (victim,) = _conns(hub, rid_, p.id)
    victim.last_recv -= 1000  # ws1 은 오래 조용하다(반쯤 죽음)
    cm2, ws2 = open_ws(client, room.code, p.token)  # ws2 는 살아 있다
    try:
        recv_state(ws2)
        (alive,) = [c for c in _conns(hub, rid_, p.id) if c is not victim]
        cm3, ws3 = open_ws(client, room.code, p.token)  # 한도(2) 초과 -> 가장 오래된 반쯤 죽은 소켓과 교체
        try:
            recv_state(ws3)
            assert victim.evicted and not alive.evicted
            assert wait_for(lambda: victim not in hub._conns.get(rid_, set()))
            assert alive in hub._conns[rid_] and len(_conns(hub, rid_, p.id)) == 2
            assert closed_code(ws1) == 4410  # 밀려난 소켓은 4410 으로 닫힌다
            assert p.id in hub.presence(rid_)  # 접속 표시는 끊기지 않았다
            assert room.post(other, "ready", {"ready": True}).status_code == 200
            pred = lambda s: any(x["ready"] for x in s["players"])  # noqa: E731
            assert norm(recv_state(ws2, pred)) == norm(recv_state(ws3, pred))
        finally:
            close_ws(cm3)
    finally:
        close_ws(cm1)
        close_ws(cm2)


def test_live_sockets_are_never_evicted_newest_rejected(client, ctx, hub):
    """살아 있는 소켓만 있으면(한도 남용) 새 소켓이 4429 로 거절된다 — 탭끼리 서로 끊는 순환 없음."""
    hub.max_per_player = 2
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    p = room.players[1]
    cm1, ws1 = open_ws(client, room.code, p.token)
    cm2, ws2 = open_ws(client, room.code, p.token)
    try:
        recv_state(ws1)
        recv_state(ws2)
        cm3, ws3 = open_ws(client, room.code, p.token)
        try:
            assert closed_code(ws3) == 4429
        finally:
            close_ws(cm3)
        assert not any(c.evicted for c in _conns(hub, rid_, p.id))
        assert len(_conns(hub, rid_, p.id)) == 2
    finally:
        close_ws(cm1)
        close_ws(cm2)


def test_flapping_client_with_dead_sockets_stays_bounded_and_connected(client, ctx, hub):
    """실제 한도(5)에서: 네트워크가 흔들려 반쯤 죽은 소켓이 쌓여도 12번 재접속이 모두 성공하고 소켓은 5개를 넘지 않는다."""
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    p = room.players[1]
    opened = []
    try:
        for i in range(12):
            _age(hub, rid_, p.id)  # 지금까지의 소켓은 전부 조용해졌다(클라이언트는 close 를 못 보냈다)
            cm, ws = open_ws(client, room.code, p.token)
            opened.append((cm, ws))
            s = recv_state(ws)
            assert s["you"]["playerId"] == p.id
            assert len(_conns(hub, rid_, p.id)) <= 5
        assert len(_conns(hub, rid_, p.id)) == 5
        assert p.id in hub.presence(rid_)
    finally:
        for cm, _ in opened:
            close_ws(cm)
    assert wait_for(lambda: not hub._conns and not hub._ip_total)


def test_stale_eviction_does_not_arm_host_grace(client, ctx, hub):
    hub.max_per_player = 1
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    host, p1 = room.players[:2]
    cm1, ws1 = open_ws(client, room.code, p1.token)
    cmh, wsh = open_ws(client, room.code, host.token)
    try:
        recv_state(ws1)
        recv_state(wsh)
        _age(hub, rid_, host.id)
        cmh2, wsh2 = open_ws(client, room.code, host.token)  # 옛(반쯤 죽은) 방장 소켓을 밀어내고 들어온다
        try:
            recv_state(wsh2)
            assert closed_code(wsh) == 4410
            wait_for(lambda: False, 0.3)
            assert rid_ not in hub._host_pending and host.id in hub.presence(rid_)
        finally:
            close_ws(cmh2)
    finally:
        close_ws(cmh)
        close_ws(cm1)


def test_room_cap_replaces_own_stale_socket_but_rejects_other_players(client, ctx, hub):
    hub.max_per_room = 3
    room = full_room(client, 5)
    rid_ = room_id(ctx, room.code)
    a, b, c_, d = room.players[:4]
    socks = [open_ws(client, room.code, x.token) for x in (a, b, c_)]
    try:
        for _, ws in socks:
            recv_state(ws)
        cm, ws = open_ws(client, room.code, d.token)  # 새 플레이어: 방 한도 -> 거절
        try:
            assert closed_code(ws) == 4429
        finally:
            close_ws(cm)
        _age(hub, rid_, a.id)
        cm, ws = open_ws(client, room.code, a.token)  # a 의 재접속: 자기 반쯤 죽은 소켓과 교체
        try:
            assert recv_state(ws)["you"]["playerId"] == a.id
            assert len(_conns(hub, rid_, a.id)) == 1 and len(hub._conns[rid_]) == 3
        finally:
            close_ws(cm)
    finally:
        for cm, _ in socks:
            close_ws(cm)


def test_per_player_cap_still_rejects_live_flood(client, ctx, hub):
    """기본 한도(5): 살아 있는 6번째 소켓은 거절. (Security tests/leak 와 같은 동작)"""
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    p = room.players[1]
    socks = []
    try:
        for _ in range(5):
            cm, ws = open_ws(client, room.code, p.token)
            socks.append(cm)
            recv_state(ws)
        cm, ws = open_ws(client, room.code, p.token)
        socks.append(cm)
        assert closed_code(ws) == 4429
        assert len(_conns(hub, rid_, p.id)) == 5
    finally:
        for cm in socks:
            close_ws(cm)
