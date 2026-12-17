"""§5.3 복구 코드 응답 유실: 120초 재전송 창. 같은 코드 → 같은 토큰, 그 외에는 균일한 400."""
import threading

from fastapi.testclient import TestClient

from tests.platform.conftest import close_ws, db_one, open_ws, recv_state, rid
from tests.integration.helpers import P

WINDOW_MS = 120_000


def _setup(client, size=4, idx=1):
    room = full_room_(client, size)
    p = room.players[idx]
    return room, p, room.recovery_code(p)


def full_room_(client, size):
    from tests.integration.helpers import full_room
    return full_room(client, size)


def _ver(ctx, pid):
    return db_one(ctx, "SELECT token_version FROM players WHERE id = ?", pid)[0]


def _recovered_events(ctx, room_code):
    return db_one(ctx, "SELECT COUNT(*) FROM events e JOIN rooms r ON r.id = e.room_id "
                       "WHERE r.code = ? AND e.type = 'recovered'", room_code)[0]


def _invalid(r):
    assert r.status_code == 400 and r.json() == {"error": {"code": "invalid_recovery", "message": r.json()["error"]["message"]}}


def test_replay_within_window_returns_same_token_without_side_effects(client, ctx, clock):
    room, p, code = _setup(client)
    v0 = _ver(ctx, p.id)
    r1 = room.recover(p.seat, code)
    assert r1.status_code == 200
    tok = r1.json()["token"]
    assert _ver(ctx, p.id) == v0 + 1
    clock.advance(60_000)
    r2 = room.recover(p.seat, code)
    assert r2.status_code == 200
    assert r2.json() == r1.json()  # 같은 playerId, 같은 token
    assert _ver(ctx, p.id) == v0 + 1  # 토큰 버전은 한 번만 증가
    assert _recovered_events(ctx, room.code) == 1
    new = P(p.id, tok, p.seat, p.nick)
    assert room.get(new, "state").status_code == 200  # 방금 돌려준 토큰은 폐기되지 않았다
    assert room.get(p, "state").status_code == 401  # 옛 토큰은 그대로 죽어 있다
    # 정규화(소문자·공백)된 같은 코드도 같은 코드다
    r3 = room.recover(p.seat, " " + code.lower().replace("-", " ") + " ")
    assert r3.status_code == 200 and r3.json()["token"] == tok


def test_replay_boundary_120s_inclusive_then_uniform_400(client, ctx, clock):
    room, p, code = _setup(client)
    v0 = _ver(ctx, p.id)
    tok = room.recover(p.seat, code).json()["token"]
    clock.advance(WINDOW_MS)
    assert room.recover(p.seat, code).json()["token"] == tok  # 정확히 120초: 아직 창 안
    clock.advance(1)
    late = room.recover(p.seat, code)
    _invalid(late)
    # 만료 응답은 아무 코드나 낸 응답과 글자 하나까지 같다
    other = room.recover(p.seat, "ZZZZ-ZZZZ")
    assert late.json() == other.json()
    assert room.get(P(p.id, tok, p.seat, p.nick), "state").status_code == 200  # 창이 닫혀도 토큰은 유효
    assert _ver(ctx, p.id) == v0 + 1


def test_replay_does_not_revoke_live_socket_of_returned_token(client):
    room, p, code = _setup(client)
    tok = room.recover(p.seat, code).json()["token"]
    new = P(p.id, tok, p.seat, p.nick)
    other = room.players[2]
    cm, ws = open_ws(client, room.code, tok)
    try:
        recv_state(ws)
        assert room.recover(p.seat, code).status_code == 200  # 재전송
        assert room.post(other, "ready", {"ready": True}).status_code == 200
        s = recv_state(ws, lambda s: any(x["ready"] for x in s["players"]))  # 소켓은 4001 로 닫히지 않았다
        assert s["you"]["playerId"] == p.id
        assert room.get(new, "state").status_code == 200
    finally:
        close_ws(cm)


def test_replay_requires_same_code_and_seat_and_room(client, ctx):
    room, p, code = _setup(client, 5, 1)
    other = room.players[2]
    ocode = room.recovery_code(other)
    v0, o0 = _ver(ctx, p.id), _ver(ctx, other.id)
    tok = room.recover(p.seat, code).json()["token"]
    # 다른(틀린) 코드, 다른 좌석의 유효한 코드, 이 코드를 다른 좌석에, 다른 방의 같은 좌석
    _invalid(room.recover(p.seat, "ZZZZ-ZZZZ"))
    _invalid(room.recover(p.seat, ocode))  # 남의 유효한 코드로 내 좌석 재전송 불가
    _invalid(room.recover(other.seat, code))
    room2 = full_room_(client, 5)
    _invalid(room2.recover(p.seat, code))
    _invalid(client.post("/api/rooms/ZZZZZZ/recover", json={"seatNo": p.seat, "recoveryCode": code}))
    # 실패는 아무것도 바꾸지 않았다: 정당한 재전송과 다른 좌석 본 사용이 여전히 된다
    assert room.recover(p.seat, code).json()["token"] == tok
    assert room.recover(other.seat, ocode).status_code == 200
    assert _ver(ctx, p.id) == v0 + 1 and _ver(ctx, other.id) == o0 + 1


def test_replay_dead_after_token_version_changes(client, ctx):
    """그 사이 다른 복구로 토큰 버전이 바뀌면(새 코드 발급·사용) 이전 코드의 재전송은 400."""
    room, p, c1 = _setup(client)
    v0 = _ver(ctx, p.id)
    t1 = P(p.id, room.recover(p.seat, c1).json()["token"], p.seat, p.nick)
    c2 = room.recovery_code(t1)
    r2 = room.recover(p.seat, c2)
    assert r2.status_code == 200 and _ver(ctx, p.id) == v0 + 2
    _invalid(room.recover(p.seat, c1))
    # 최신 코드 c2 의 재전송은 최신 토큰을 돌려주고, c1 의 토큰(옛 것)은 아니다
    again = room.recover(p.seat, c2)
    assert again.json()["token"] == r2.json()["token"] != t1.token
    assert room.get(t1, "state").status_code == 401


def test_issuing_a_new_code_closes_the_replay_window_of_the_old_one(client):
    room, p, c1 = _setup(client)
    t1 = P(p.id, room.recover(p.seat, c1).json()["token"], p.seat, p.nick)
    room.recovery_code(t1)  # 새 코드 발급(사용하지 않음)
    _invalid(room.recover(p.seat, c1))


def test_replay_requires_matching_token_hash(client, ctx):
    """토큰이 (복구 외의 경로로) 바뀌어 있으면 재전송은 400 (방금 돌려준 토큰이 아닌 것을 돌려주지 않는다)."""
    from contextlib import closing
    room, p, code = _setup(client)
    assert room.recover(p.seat, code).status_code == 200
    with closing(ctx.connect()) as conn:
        conn.execute("UPDATE players SET token_hash = ? WHERE id = ?", ("0" * 64, p.id))
    _invalid(room.recover(p.seat, code))


def test_replay_not_for_kicked_or_expired_unused_code(client, ctx, clock):
    from contextlib import closing
    room, p, code = _setup(client)
    assert room.recover(p.seat, code).status_code == 200
    with closing(ctx.connect()) as conn:
        conn.execute("UPDATE players SET kicked = 1 WHERE id = ?", (p.id,))
    _invalid(room.recover(p.seat, code))
    # 사용하지 않은 코드는 6시간 만료 그대로
    room2, q, qcode = _setup(client)
    clock.advance(6 * 3600 * 1000 + 1)
    _invalid(room2.recover(q.seat, qcode))


def test_failures_still_throttled_and_replay_success_is_not_a_failure(client):
    room, p, code = _setup(client)
    assert room.recover(p.seat, code).status_code == 200
    for _ in range(3):  # 재전송 성공은 실패로 세어지지 않는다 (아래에서 틀린 코드 5번째에 백오프가 걸린다)
        assert room.recover(p.seat, code).status_code == 200
    for _ in range(5):
        assert room.recover(p.seat, "ZZZZ-ZZZZ").status_code == 400
    r = room.recover(p.seat, code)  # 같은 IP 는 백오프 중: 정당한 재전송도 429 (스로틀 유지)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1


def test_concurrent_redeem_threads_one_version_bump_same_token(client, ctx):
    room, p, code = _setup(client)
    v0 = _ver(ctx, p.id)
    app = client.app
    n = 12
    barrier = threading.Barrier(n)
    out: list = [None] * n
    errs: list = []

    def run(i):
        try:
            with TestClient(app) as c:
                barrier.wait(timeout=30)
                out[i] = c.post(f"/api/rooms/{room.code}/recover", json={"seatNo": p.seat, "recoveryCode": code})
        except BaseException as e:  # noqa: BLE001
            errs.append(repr(e))

    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not errs, errs
    assert [r.status_code for r in out] == [200] * n
    assert len({r.json()["token"] for r in out}) == 1
    assert _ver(ctx, p.id) == v0 + 1  # 동시 사용에도 버전은 한 번만
    assert _recovered_events(ctx, room.code) == 1
    tok = out[0].json()["token"]
    assert room.get(P(p.id, tok, p.seat, p.nick), "state").status_code == 200


def test_concurrent_wrong_codes_never_succeed(client, ctx):
    room, p, code = _setup(client)
    v0 = _ver(ctx, p.id)
    app = client.app
    n = 10
    barrier = threading.Barrier(n)
    out: list = [None] * n

    def run(i):
        with TestClient(app) as c:
            barrier.wait(timeout=30)
            out[i] = c.post(f"/api/rooms/{room.code}/recover", json={"seatNo": p.seat, "recoveryCode": f"ZZZZ-ZZ{i}2"})

    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert all(r.status_code in (400, 429) for r in out)
    assert _ver(ctx, p.id) == v0
    assert room.recover(p.seat, code).status_code in (200, 429)
