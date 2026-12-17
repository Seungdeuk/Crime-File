"""§5.2 방장 자동 이양: LOBBY/RUNNING/RESULT, 서버 재시작 직후(방장 미접속), 결정적 평가(시계는 인자)."""
from contextlib import closing

from tests.integration.helpers import full_room
from tests.platform.conftest import close_ws, db_one, open_ws, recv_state, room_id, wait_for


def _grace_ms(ctx):
    return ctx.settings.host_grace_sec * 1000


def _host_of(ctx, rid_):
    return db_one(ctx, "SELECT host_player_id FROM rooms WHERE id = ?", rid_)[0]


def _set_status(ctx, rid_, status):
    with closing(ctx.connect()) as conn:
        conn.execute("UPDATE rooms SET status = ? WHERE id = ?", (status, rid_))


def test_running_room_host_gone_transfers_to_earliest_joined_connected(client, ctx, hub, clock):
    room = full_room(client, 5)
    room.ready_all()
    rid_ = room_id(ctx, room.code)
    host, p1, p2, p3 = room.players[:4]
    cms = []
    try:
        for p in (p3, p2):  # 접속 순서는 입장 순서와 반대
            cm, ws = open_ws(client, room.code, p.token)
            cms.append(cm)
            recv_state(ws)
        cmh, wsh = open_ws(client, room.code, host.token)
        recv_state(wsh)
        room.start()
        close_ws(cmh)
        assert wait_for(lambda: rid_ in hub._host_pending)
        since = hub._host_pending[rid_][1]
        assert hub.evaluate_host_grace(rid_, since + _grace_ms(ctx) - 1) is None
        new = hub.evaluate_host_grace(rid_, since + _grace_ms(ctx))
        assert new == p2.id  # p1 은 접속 중이 아니다 -> 접속 중인 가장 먼저 입장한 p2
        assert _host_of(ctx, rid_) == p2.id
        assert db_one(ctx, "SELECT status FROM rooms WHERE id = ?", rid_)[0] == "RUNNING"  # 진행 상태는 건드리지 않는다
        assert room.state(p2)["you"]["isHost"] is True
        ev = db_one(ctx, "SELECT meta_json FROM events WHERE room_id = ? AND type = 'host_transferred' ORDER BY seq DESC", rid_)
        assert '"auto"' in ev[0]
    finally:
        for cm in cms:
            close_ws(cm)


def test_result_room_host_gone_transfers(client, ctx, hub):
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    _set_status(ctx, rid_, "RESULT")
    host, p1 = room.players[:2]
    cm1, ws1 = open_ws(client, room.code, p1.token)
    cmh, wsh = open_ws(client, room.code, host.token)
    try:
        recv_state(ws1)
        recv_state(wsh)
        close_ws(cmh)
        assert wait_for(lambda: rid_ in hub._host_pending)
        assert hub.evaluate_host_grace(rid_, hub._host_pending[rid_][1] + _grace_ms(ctx)) == p1.id
    finally:
        close_ws(cm1)


def test_finished_and_aborted_rooms_are_not_transferred(client, ctx, hub):
    for status in ("FINISHED", "ABORTED"):
        room = full_room(client, 4)
        rid_ = room_id(ctx, room.code)
        host, p1 = room.players[:2]
        cm1, ws1 = open_ws(client, room.code, p1.token)
        cmh, wsh = open_ws(client, room.code, host.token)
        try:
            recv_state(ws1)
            recv_state(wsh)
            _set_status(ctx, rid_, status)
            close_ws(cmh)
            wait_for(lambda: False, 0.3)
            assert hub.evaluate_host_grace(rid_, 10**15) is None
            assert _host_of(ctx, rid_) == host.id
        finally:
            close_ws(cm1)


def test_host_never_connected_after_restart_is_armed_by_first_player(client, ctx, hub, clock):
    """서버 재시작 직후: 방장은 한 번도 접속하지 않았다 -> 다른 플레이어가 접속하면 그 시각부터 유예가 시작된다."""
    room = full_room(client, 4)
    room.ready_all()
    room.start()
    rid_ = room_id(ctx, room.code)
    assert rid_ not in hub._host_pending and not hub.presence(rid_)  # 아무도 접속한 적 없는 방
    host, p1, p2 = room.players[:3]
    cm2, ws2 = open_ws(client, room.code, p2.token)
    try:
        recv_state(ws2)
        assert wait_for(lambda: rid_ in hub._host_pending)
        assert hub._host_pending[rid_] == (host.id, clock.now_ms())
        assert hub.evaluate_host_grace(rid_, clock.now_ms() + _grace_ms(ctx) - 1) is None
        cm1, ws1 = open_ws(client, room.code, p1.token)  # 더 일찍 입장한 p1 이 나중에 접속
        recv_state(ws1)
        try:
            # 시작 시각은 첫 접속 때 정해졌고 두 번째 접속이 늘리지 않는다
            assert hub._host_pending[rid_][1] == clock.now_ms()
            assert hub.evaluate_host_grace(rid_, clock.now_ms() + _grace_ms(ctx)) == p1.id  # 접속자 중 가장 먼저 입장
        finally:
            close_ws(cm1)
    finally:
        close_ws(cm2)
    assert _host_of(ctx, rid_) == p1.id


def test_host_connecting_first_means_no_grace(client, ctx, hub):
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    cmh, wsh = open_ws(client, room.code, room.host.token)
    try:
        recv_state(wsh)
        wait_for(lambda: False, 0.2)
        assert rid_ not in hub._host_pending
    finally:
        close_ws(cmh)


def test_room_emptied_then_first_return_restarts_grace(client, ctx, hub, clock):
    """방장이 끊긴 뒤 모두가 사라졌다가 시간이 한참 지나 한 명이 돌아오면 그 순간부터 다시 센다(즉시 이양하지 않는다)."""
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    host, p1 = room.players[:2]
    cmh, wsh = open_ws(client, room.code, host.token)
    recv_state(wsh)
    close_ws(cmh)
    assert wait_for(lambda: rid_ in hub._host_pending)
    clock.advance(3 * 3600 * 1000)  # 한참 뒤
    cm1, ws1 = open_ws(client, room.code, p1.token)
    try:
        recv_state(ws1)
        assert wait_for(lambda: hub._host_pending.get(rid_, (None, 0))[1] == clock.now_ms())
        assert hub.evaluate_host_grace(rid_, clock.now_ms()) is None
        assert hub.evaluate_host_grace(rid_, clock.now_ms() + _grace_ms(ctx)) == p1.id
    finally:
        close_ws(cm1)


def test_quick_host_reconnect_never_transfers(client, ctx, hub, clock):
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    host, p1 = room.players[:2]
    cm1, ws1 = open_ws(client, room.code, p1.token)
    try:
        recv_state(ws1)
        cmh, wsh = open_ws(client, room.code, host.token)
        recv_state(wsh)
        close_ws(cmh)
        assert wait_for(lambda: rid_ in hub._host_pending)
        clock.advance(_grace_ms(ctx) // 2)
        cmh, wsh = open_ws(client, room.code, host.token)
        try:
            recv_state(wsh)
            assert wait_for(lambda: rid_ not in hub._host_pending)
            assert hub.evaluate_host_grace(rid_, clock.now_ms() + 10 * _grace_ms(ctx)) is None
            assert _host_of(ctx, rid_) == host.id
        finally:
            close_ws(cmh)
    finally:
        close_ws(cm1)


def test_manual_transfer_to_disconnected_target_is_allowed_then_grace_hands_back(client, ctx, hub, clock):
    """문서화: 수동 이양은 대상의 접속 여부를 보지 않는다. 대상이 계속 끊겨 있으면 유예 후 자동 이양이 접속자에게 돌려준다."""
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    host, p1, p2 = room.players[:3]
    cmh, wsh = open_ws(client, room.code, host.token)
    try:
        recv_state(wsh)
        r = room.post(host, "transfer-host", {"toPlayerId": p2.id})  # p2 는 접속한 적 없다
        assert r.status_code == 200
        assert _host_of(ctx, rid_) == p2.id
        assert wait_for(lambda: hub._host_pending.get(rid_, (None, 0))[0] == p2.id)  # 접속자가 있으니 유예 시작
        assert hub.evaluate_host_grace(rid_, clock.now_ms() + _grace_ms(ctx) - 1) is None
        assert hub.evaluate_host_grace(rid_, clock.now_ms() + _grace_ms(ctx)) == host.id
    finally:
        close_ws(cmh)


def test_manual_transfer_allowed_in_running_and_result_not_after_finish(client, ctx):
    room = full_room(client, 4)
    room.ready_all()
    room.start()
    rid_ = room_id(ctx, room.code)
    host, p1 = room.players[:2]
    assert room.post(host, "transfer-host", {"toPlayerId": p1.id}).status_code == 200
    _set_status(ctx, rid_, "RESULT")
    assert room.post(p1, "transfer-host", {"toPlayerId": host.id}).status_code == 200
    _set_status(ctx, rid_, "FINISHED")
    r = room.post(host, "transfer-host", {"toPlayerId": p1.id})
    assert r.status_code == 409 and r.json()["error"]["code"] == "room_closed"


def test_leave_in_started_game_keeps_seat_and_host_role_until_grace(client, ctx, hub):
    """시작된 게임에서 방장이 leave 해도 좌석·방장 역할은 그대로(특별 처리 없음). 소켓이 없으면 유예 후 이양된다."""
    room = full_room(client, 4)
    room.ready_all()
    room.start()
    rid_ = room_id(ctx, room.code)
    host, p1 = room.players[:2]
    cm1, ws1 = open_ws(client, room.code, p1.token)
    cmh, wsh = open_ws(client, room.code, host.token)
    try:
        recv_state(ws1)
        recv_state(wsh)
        assert room.post(host, "leave").status_code == 200
        close_ws(cmh)  # 앱은 leave 뒤 소켓을 닫는다
        assert _host_of(ctx, rid_) == host.id
        assert db_one(ctx, "SELECT COUNT(*) FROM players WHERE room_id = ?", rid_)[0] == 4
        assert wait_for(lambda: rid_ in hub._host_pending)
        assert hub.evaluate_host_grace(rid_, hub._host_pending[rid_][1] + _grace_ms(ctx)) == p1.id
    finally:
        close_ws(cm1)


def test_auto_transfer_host_direct_api(client, ctx):
    """services.rooms.auto_transfer_host(conn, room_id, now_ms, *, ctx=None, connected=None) 시그니처·동작 유지."""
    from app.services import rooms as svc
    room = full_room(client, 4)
    rid_ = room_id(ctx, room.code)
    p1, p2 = room.players[1:3]
    with closing(ctx.connect()) as conn:
        assert svc.auto_transfer_host(conn, rid_, 123, connected={p2.id}) == p2.id
    _set_status(ctx, rid_, "RUNNING")
    with closing(ctx.connect()) as conn:
        assert svc.auto_transfer_host(conn, rid_, 124, ctx=ctx, connected=set()) is None  # 후보 없음
        assert svc.auto_transfer_host(conn, rid_, 124) == room.host.id  # connected=None: 전원 대상, 가장 먼저 입장한 사람
    _set_status(ctx, rid_, "FINISHED")
    with closing(ctx.connect()) as conn:
        assert svc.auto_transfer_host(conn, rid_, 125) is None
