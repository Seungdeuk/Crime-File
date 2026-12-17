"""항목 4~5: 타인 역할 접근 차단, 방 격리, 방장 이양/퇴장."""
import pytest

from .helpers import P, rid

TAILS_GET = ["state", "me/role"]


def assert_uniform_401(r):
    assert r.status_code == 401, (r.status_code, r.text)
    assert r.json() == {"error": {"code": "unauthorized", "message": "인증이 필요합니다."}}


def test_role_requires_valid_token_uniform_401(mk):
    a = mk.started(4)
    b = mk.started(5)
    ap, bp = a.players[1], b.players[1]
    ref = a.client.get(f"/api/rooms/{a.code}/me/role")
    assert_uniform_401(ref)
    bodies = [ref.json()]
    for tail in TAILS_GET:
        # no token
        bodies.append(a.client.get(f"/api/rooms/{a.code}/{tail}").json())
        # tampered secret / tampered pid / garbage / wrong scheme
        pid, _, sec = ap.token.partition(".")
        for tok in (f"{pid}.{sec[:-2]}xx", f"x{pid}.{sec}", "garbage", ".", pid + ".", ap.token + "a", ""):
            r = a.client.get(f"/api/rooms/{a.code}/{tail}", headers={"Authorization": f"Bearer {tok}"})
            assert_uniform_401(r)
        r = a.client.get(f"/api/rooms/{a.code}/{tail}", headers={"Authorization": f"Basic {ap.token}"})
        assert_uniform_401(r)
        # room B token on room A and vice versa
        assert_uniform_401(a.client.get(f"/api/rooms/{a.code}/{tail}", headers=bp.h))
        assert_uniform_401(b.client.get(f"/api/rooms/{b.code}/{tail}", headers=ap.h))
        # nonexistent room: indistinguishable
        assert_uniform_401(a.client.get(f"/api/rooms/ZZZZZZ/{tail}", headers=ap.h))
        # right token works
        assert a.get(ap, tail).status_code == 200
    # lower-case room code still maps to the same room
    assert a.client.get(f"/api/rooms/{a.code.lower()}/me/role", headers=ap.h).status_code == 200


def test_cross_room_post_actions_rejected(mk):
    a, b = mk.full(4), mk.full(4)
    for tail, body in (("ready", {"ready": True}), ("start", {}), ("leave", {}), ("me/recovery-code", {}),
                       ("transfer-host", {"toPlayerId": a.players[1].id})):
        r = a.client.post(f"/api/rooms/{a.code}/{tail}", json={"requestId": rid(), **body}, headers=b.host.h)
        assert_uniform_401(r)
    # nothing changed in A
    assert all(not p["ready"] for p in a.state(a.host)["players"])


def test_host_cannot_see_others_roles(mk):
    room = mk.started(6)
    host = room.host
    own = room.role(host).json()
    for other in room.players[1:]:
        r = room.role(other).json()
        # host token always gives the host's own card
        assert room.role(host).json() == own
    # no endpoint accepts a target player id
    for other in room.players[1:]:
        for url in (f"/api/rooms/{room.code}/me/role?playerId={other.id}",
                    f"/api/rooms/{room.code}/me/role?player={other.id}",
                    f"/api/rooms/{room.code}/state?playerId={other.id}"):
            r = room.client.get(url, headers=host.h)
            assert r.status_code == 200
            if "role" in url:
                assert r.json() == own
            else:
                assert r.json()["you"]["playerId"] == host.id
        # other players' ids can't be used as roles path
        assert room.client.get(f"/api/rooms/{room.code}/players/{other.id}/role", headers=host.h).status_code in (404, 405)
        assert room.client.get(f"/api/rooms/{room.code}/me/role/{other.id}", headers=host.h).status_code in (404, 405)
    # other players' private text never appears in the host's state
    st_text = str(room.state(host))
    for other in room.players[1:]:
        card = room.role(other).json()
        for s in card["secrets"] + card["knownFacts"] + [card["whereabouts"], card["goal"], card["actingNotes"]]:
            assert s not in st_text
        if "culpritBrief" in card:
            assert card["culpritBrief"] not in st_text


def test_host_leave_in_lobby_transfers(mk):
    room = mk.full(4)
    old, nxt = room.players[0], room.players[1]
    r = room.post(old, "leave")
    assert r.status_code == 200
    # leaver's token is dead, seat released
    assert_uniform_401(room.get(old, "state"))
    st = room.state(nxt)
    assert st["you"]["isHost"] is True
    assert len(st["players"]) == 3
    assert room.client.get(f"/api/rooms/{room.code}/preview").json()["joined"] == 3
    # seat is reusable
    new = room.join("신입")
    assert new.seat == old.seat


def test_last_player_leaving_closes_room(mk):
    room = mk.create(4)
    assert room.post(room.host, "leave").status_code == 200
    j = room.client.get(f"/api/rooms/{room.code}/preview").json()
    assert j["status"] == "ABORTED" and j["joined"] == 0
    r = room.try_join("late")
    assert r.status_code == 409 and r.json()["error"]["code"] == "room_closed"


def test_non_host_leave_in_lobby(mk):
    room = mk.full(4)
    assert room.post(room.players[2], "leave").status_code == 200
    st = room.state(room.host)
    assert len(st["players"]) == 3 and st["you"]["isHost"]
    room.post(room.host, "ready", {"ready": True})
    assert room.state(room.host)["canStart"] is False


def test_transfer_host_rules(mk):
    a, other = mk.full(4), mk.full(4)
    host, p1, p2 = a.players[0], a.players[1], a.players[2]
    def tr(room, who, to):
        return room.post(who, "transfer-host", {"toPlayerId": to})
    assert tr(a, host, host.id).status_code == 400            # self
    assert tr(a, host, "p" + "0" * 24).status_code == 400     # non-member
    assert tr(a, host, other.players[1].id).status_code == 400  # other room's player
    r = tr(a, p1, p2.id)                                       # non-host
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_host"
    assert a.state(host)["you"]["isHost"] is True
    assert tr(a, host, p1.id).status_code == 200
    assert a.state(p1)["you"]["isHost"] and not a.state(host)["you"]["isHost"]
    assert a.state(host).get("canStart") is None
    # old host can no longer start
    a.ready_all()
    assert a.post(host, "start").status_code == 403
    assert a.post(p1, "start").status_code == 200


def test_leave_after_start_keeps_seat_and_reconnect(mk):
    room = mk.started(5)
    p = room.players[2]
    before_role = room.role(p).json()
    r = room.post(p, "leave")
    assert r.status_code == 200
    # token still valid, same role, seat intact
    assert room.role(p).json() == before_role
    st = room.state(p)
    assert len(st["players"]) == 5 and st["room"]["status"] == "RUNNING"
    # host leaving after start keeps host (no auto-transfer in running room)
    assert room.post(room.host, "leave").status_code == 200
    st = room.state(room.players[1])
    assert len(st["players"]) == 5
    assert st["players"][0]["isHost"] is True
    # recovery works as the reconnect path
    code = room.recovery_code(p)
    r = room.recover(p.seat, code)
    assert r.status_code == 200
    p2 = P(p.id, r.json()["token"], p.seat, p.nick)
    assert room.role(p2).json() == before_role
