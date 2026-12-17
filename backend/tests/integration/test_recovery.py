"""항목 6: 토큰 교체, 복구 코드 1회용/좌석 바인딩/만료, 브루트포스 스로틀."""
import re

from .helpers import P, rid

ALPHA = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
SIX_H = 6 * 3600 * 1000


def wrong(i: int) -> str:
    a = ALPHA
    return f"{a[i % 31]}{a[(i * 7) % 31]}{a[(i * 11) % 31]}{a[(i * 13) % 31]}-{a[(i * 3) % 31]}{a[(i * 5) % 31]}{a[(i * 17) % 31]}{a[(i * 19 + 1) % 31]}"


def xff(ip):
    return {"X-Forwarded-For": ip}


def all_endpoints(room, p):
    """every authenticated endpoint using p's token; return list of status codes"""
    out = []
    out.append(room.get(p, "state").status_code)
    out.append(room.get(p, "me/role").status_code)
    out.append(room.post(p, "ready", {"ready": True}).status_code)
    out.append(room.post(p, "start").status_code)
    out.append(room.post(p, "leave").status_code)
    out.append(room.post(p, "transfer-host", {"toPlayerId": room.host.id}).status_code)
    out.append(room.post(p, "me/recovery-code").status_code)
    out.append(room.get(p, "assets/victim").status_code)
    return out


def test_old_token_dead_everywhere_after_recover(mk):
    room = mk.full(4)
    p = room.players[2]
    code = room.recovery_code(p)
    r = room.recover(p.seat, code)
    assert r.status_code == 200 and r.json()["playerId"] == p.id
    new = P(p.id, r.json()["token"], p.seat, p.nick)
    assert new.token != p.token
    codes = all_endpoints(room, p)
    assert codes[:-1] == [401] * (len(codes) - 1)  # 마지막은 증거 이미지 구 라우트(삭제 중이라 401 또는 404)
    assert codes[-1] in (401, 404)
    assert room.state(new)["you"]["playerId"] == p.id
    # old token dead after start too
    room.ready_all  # (old token players list still holds old token; use new)
    room.players[2] = new
    room.ready_all()
    room.start()
    assert room.get(p, "me/role").status_code == 401
    assert room.role(new).status_code == 200
    # a second recovery kills the first replacement
    c2 = room.recovery_code(new)
    r2 = room.recover(new.seat, c2)
    new2 = P(p.id, r2.json()["token"], p.seat, p.nick)
    assert room.get(new, "state").status_code == 401
    assert room.get(new2, "state").status_code == 200


def test_recovery_code_format_and_single_use(mk, clock):
    room = mk.full(4)
    p = room.players[1]
    r = room.post(p, "me/recovery-code")
    assert set(r.json()) == {"recoveryCode", "expiresAt"}
    code = r.json()["recoveryCode"]
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", code) and not set("01OIL") & set(code)
    assert r.json()["expiresAt"] == room.client.app.state.ctx.clock.now_ms() + SIX_H
    # normalization: lower-case, no hyphen, spaces
    ok = room.recover(p.seat, " " + code.lower().replace("-", " ") + " ")
    assert ok.status_code == 200
    # single use (Phase 3 §5.3: 120초 재전송 창 안의 같은 코드는 같은 토큰을 돌려준다. 창이 지나면 1회용)
    clock.advance(121_000)
    again = room.recover(p.seat, code)
    assert again.status_code == 400 and again.json()["error"]["code"] == "invalid_recovery"


def test_new_code_invalidates_previous(mk):
    room = mk.full(4)
    p = room.players[1]
    c1 = room.recovery_code(p)
    c2 = room.recovery_code(p)
    assert c1 != c2
    assert room.recover(p.seat, c1).status_code == 400
    assert room.recover(p.seat, c2).status_code == 200


def test_code_bound_to_seat_and_room(mk):
    a, b = mk.full(5), mk.full(5)
    x, y = a.players[1], a.players[2]
    cx = a.recovery_code(x)
    cy = a.recovery_code(y)
    # seat Y with X's code
    r = a.recover(y.seat, cx)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_recovery"
    # same seat number in another room
    assert b.recover(x.seat, cx).status_code == 400
    # nonexistent seat / nonexistent room: same error
    r1 = a.recover(99, cx)
    r2 = a.client.post("/api/rooms/ZZZZZZ/recover", json={"seatNo": x.seat, "recoveryCode": cx})
    assert r1.status_code == r2.status_code == 400
    assert r1.json() == r2.json() == a.recover(y.seat, cx).json()
    # failures changed nothing: the true owners can still redeem, old tokens still valid
    assert a.get(x, "state").status_code == 200 and a.get(y, "state").status_code == 200
    assert a.recover(x.seat, cx).status_code == 200
    assert a.recover(y.seat, cy).status_code == 200


def test_code_expires_after_6h(mk, clock):
    room = mk.full(4)
    p = room.players[1]
    code = room.recovery_code(p)
    clock.advance(SIX_H + 1)
    r = room.recover(p.seat, code)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_recovery"
    assert room.get(p, "state").status_code == 200  # token untouched
    # code just before expiry works
    code2 = room.recovery_code(p)
    clock.advance(SIX_H - 1000)
    assert room.recover(p.seat, code2).status_code == 200


def test_malformed_recover_bodies(mk):
    room = mk.full(4)
    for body in ({"seatNo": 1}, {"recoveryCode": "AAAA-AAAA"}, {"seatNo": "1", "recoveryCode": "AAAA-AAAA"},
                 {"seatNo": 1, "recoveryCode": "AAAA-AAAA", "x": 1}):
        assert room.client.post(f"/api/rooms/{room.code}/recover", json=body).status_code == 422
    for code in ("", "!!!", "A" * 200, "0000-0000", "AAAA-AAA"):
        r = room.recover(1, code)
        assert r.status_code in (400, 429)


def test_bruteforce_429_and_isolation(mk, clock):
    room = mk.full(5)
    victim = room.players[1]
    code = room.recovery_code(victim)
    attacker = xff("203.0.113.9")
    statuses = [room.recover(victim.seat, wrong(i), headers=attacker).status_code for i in range(8)]
    assert statuses[:5] == [400] * 5
    assert 429 in statuses[5:]
    r = room.recover(victim.seat, wrong(99), headers=attacker)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    # even the CORRECT code from the attacker is throttled during backoff
    assert room.recover(victim.seat, code, headers=attacker).status_code == 429
    # legit owner from another IP: not locked, code still valid
    ok = room.recover(victim.seat, code, headers=xff("198.51.100.7"))
    assert ok.status_code == 200
    # other seat from the attacker IP is a different key (per room/seat/ip)
    other = room.players[2]
    oc = room.recovery_code(other)
    assert room.recover(other.seat, oc, headers=attacker).status_code in (200, 429)
    # backoff expires with time
    clock.advance(11 * 60 * 1000)
    assert room.recover(victim.seat, wrong(5), headers=attacker).status_code == 400


def test_no_seat_or_room_lockout_by_failures(mk):
    """A flood of failures from many attacker IPs on a seat does not stop the owner."""
    room = mk.full(4)
    v = room.players[1]
    code = room.recovery_code(v)
    for n in range(40):
        room.recover(v.seat, wrong(n), headers=xff(f"10.0.{n}.1"))
    assert room.recover(v.seat, code, headers=xff("192.0.2.55")).status_code == 200


def test_ip_wide_block_after_30_failures(mk):
    room = mk.full(4)
    att = xff("203.0.113.50")
    seen429 = False
    for n in range(45):
        seat = 1 + n % 4  # spread across seats to dodge per-seat backoff
        r = room.recover(seat, wrong(n), headers=att)
        if r.status_code == 429:
            seen429 = True
            break
    assert seen429, "no IP-wide block after >30 failures"
    # other IP unaffected
    p = room.players[1]
    code = room.recovery_code(p)
    assert room.recover(p.seat, code, headers=xff("192.0.2.1")).status_code == 200


def test_xff_ignored_when_proxy_untrusted(tmp_path, clock):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.settings import Settings
    from .helpers import EP00, SERVER_SECRET, create_room
    s = Settings(server_secret=SERVER_SECRET, db_path=str(tmp_path / "u.db"), scenario_roots=[EP00.parent],
                 clock=clock, trusted_proxy=False)
    with TestClient(create_app(s)) as c:
        room = create_room(c, 4)
        room.join("a")
        v = room.players[1]
        for n in range(6):
            room.recover(v.seat, wrong(n), headers=xff(f"10.1.1.{n}"))  # spoofed rotating IPs
        r = room.recover(v.seat, wrong(77), headers=xff("10.9.9.9"))
        assert r.status_code == 429, "spoofed X-Forwarded-For must not evade the throttle when TRUSTED_PROXY=0"


def test_host_cannot_get_others_recovery(mk):
    room = mk.started(4)
    victim = room.players[2]
    code = room.recovery_code(victim)
    host = room.host
    # host's own issuance gives only host's code, which doesn't open the victim's seat
    hc = room.recovery_code(host)
    assert room.recover(victim.seat, hc).status_code == 400
    # state/role never mention recovery codes
    blob = str(room.state(host)) + str(room.role(host).json()) + str(room.state(victim))
    assert code not in blob and code.replace("-", "") not in blob
    # no endpoint to read someone else's code
    for url in (f"/api/rooms/{room.code}/players/{victim.id}/recovery-code", f"/api/rooms/{room.code}/me/recovery-code"):
        assert room.client.get(url, headers=host.h).status_code in (404, 405)
    r = room.client.post(f"/api/rooms/{room.code}/me/recovery-code",
                         json={"requestId": rid(), "playerId": victim.id}, headers=host.h)
    assert r.status_code == 422
    # victim's code remains usable and the host's token is untouched
    assert room.recover(victim.seat, code).status_code == 200
    assert room.get(host, "state").status_code == 200


def test_recovered_host_keeps_only_own_seat(mk):
    room = mk.full(4)
    h = room.host
    code = room.recovery_code(h)
    r = room.recover(h.seat, code)
    nh = P(h.id, r.json()["token"], h.seat, h.nick)
    st = room.state(nh)
    assert st["you"]["isHost"] and st["you"]["seatNo"] == 1
