import json
import threading

from fastapi.testclient import TestClient

from app.main import create_app

from .conftest import board, char_of, make_settings, note, rid, star, started_room, suspect


def test_requires_auth(room, client):
    for r in (client.get(f"/api/rooms/{room.code}/me/board"),
              client.post(f"/api/rooms/{room.code}/me/notes", json={"text": "a", "baseRev": 0}),
              client.post(f"/api/rooms/{room.code}/me/star", json={"ref": "e" + "0" * 16, "starred": True}),
              client.post(f"/api/rooms/{room.code}/me/suspect", json={"suspectId": None})):
        assert r.status_code == 401


def test_lobby_and_aborted_not_started(client, h):
    from .conftest import full_room
    lobby = full_room(client, 4)
    p = lobby.host
    for r in (board(lobby, p), note(lobby, p, "x", 0), suspect(lobby, p, None)):
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_started"
    r = star(lobby, p, "e" + "0" * 16)
    assert r.status_code == 409
    started = started_room(client, 4)
    h.set_status(started, "ABORTED")
    assert board(started, started.host).json()["error"]["code"] == "not_started"
    assert note(started, started.host, "x", 0).status_code == 409


def test_default_board_and_roundtrip(room):
    p = room.players[1]
    r = board(room, p)
    assert r.status_code == 200 and r.json() == {"note": "", "noteRev": 0, "starred": [], "memos": []}
    r = note(room, p, "첫 메모\n둘째 줄\t탭", 0)
    assert r.status_code == 200 and r.json()["noteRev"] == 1
    assert board(room, p).json()["note"] == "첫 메모\n둘째 줄\t탭"


def test_note_does_not_touch_version_or_notify(room, ctx, h):
    calls = []
    ctx.notifier.notify = lambda rid_: calls.append(rid_)
    p = room.players[2]
    v = h.version(room)
    before_events = h.sql("SELECT COUNT(*) FROM events")[0][0]
    ref = h.give(room, p, 0)
    assert note(room, p, "x", 0).status_code == 200
    assert star(room, p, ref).status_code == 200
    assert suspect(room, p, char_of(room, room.players[1])).status_code == 200
    assert h.version(room) == v and calls == []
    assert h.sql("SELECT COUNT(*) FROM events")[0][0] == before_events


def test_reconnect_same_token_and_recovery_rotation(room):
    p = room.players[1]
    note(room, p, "보존", 0)
    assert board(room, p).json()["note"] == "보존"
    code = room.recovery_code(p)
    r = room.recover(p.seat, code)
    assert r.status_code == 200, r.text
    from tests.integration.helpers import P
    p2 = P(r.json()["playerId"], r.json()["token"], p.seat, p.nick)
    assert p2.id == p.id and p2.token != p.token
    assert board(room, p).status_code == 401
    assert board(room, p2).json()["note"] == "보존"
    assert note(room, p2, "보존2", 1).json()["noteRev"] == 2


def test_survives_server_restart(tmp_path, clock):
    app1 = create_app(make_settings(tmp_path, clock))
    with TestClient(app1) as c1:
        room = started_room(c1, 4)
        p = room.players[1]
        from .conftest import Helper
        h1 = Helper(app1.state.ctx)
        ref = h1.give(room, p, 0)
        note(room, p, "재시작", 0)
        star(room, p, ref)
        suspect(room, p, char_of(room, room.players[2]))
        want = board(room, p).json()
        code, tok, pid = room.code, p.token, p.id
    app2 = create_app(make_settings(tmp_path, clock))
    with TestClient(app2) as c2:
        r = c2.get(f"/api/rooms/{code}/me/board", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200 and r.json() == want and want["starred"] == [ref]


def test_star_add_remove_idempotent_and_list(room, h):
    p = room.players[1]
    a, b = h.give(room, p, 0), h.give(room, p, 1)
    assert star(room, p, a).json()["starred"] == [a]
    assert star(room, p, a).json()["starred"] == [a]
    assert star(room, p, b).json()["starred"] == [a, b]
    assert star(room, p, a, False).json()["starred"] == [b]
    assert star(room, p, a, False).json()["starred"] == [b]
    assert board(room, p).json()["starred"] == [b]


def test_star_unseen_or_garbage_ref_rejected(room, h):
    p, q = room.players[1], room.players[2]
    mine = h.give(room, q, 0)
    unseen = h.refs(room)[3]
    for ref in (mine, unseen, "e" + "0" * 16, "nope", "", "e" + "0" * 15, "x" * 500):
        r = star(room, p, ref)
        assert r.status_code == 404, ref
        assert r.json()["error"]["code"] == "not_found"
    assert board(room, p).json()["starred"] == []


def test_star_shared_evidence_visible_to_others(room, h):
    p = room.players[1]
    ref = h.share(room, 2)
    assert star(room, p, ref).json()["starred"] == [ref]
    # 다른 사람의 별표는 서로 독립
    assert board(room, room.players[2]).json()["starred"] == []


def test_note_conflict_two_devices_and_idempotent(room):
    p = room.players[1]
    assert note(room, p, "A", 0).json()["noteRev"] == 1
    r = note(room, p, "B", 0)  # 다른 기기: 오래된 rev
    assert r.status_code == 409
    j = r.json()
    assert j["error"]["code"] == "note_conflict"
    assert j["board"] == {"note": "A", "noteRev": 1, "starred": [], "memos": []}
    assert note(room, p, "B", j["board"]["noteRev"]).json()["noteRev"] == 2
    again = note(room, p, "B", 1)  # 같은 내용 재전송 = 멱등
    assert again.status_code == 200 and again.json()["noteRev"] == 2
    assert note(room, p, "B", 2).json()["noteRev"] == 2


def test_concurrent_same_text_consistent(room):
    p = room.players[1]
    out = []
    def go():
        out.append(note(room, p, "동일", 0))
    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert [r.status_code for r in out] == [200] * 8
    assert board(room, p).json()["noteRev"] == 1


def test_concurrent_different_text_exactly_one_wins(room):
    p = room.players[1]
    out = []
    def go(i):
        out.append(note(room, p, f"t{i}", 0))
    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    codes = sorted(r.status_code for r in out)
    assert codes == [200] + [409] * 7
    b = board(room, p).json()
    assert b["noteRev"] == 1 and b["note"] in {f"t{i}" for i in range(8)}


def test_note_validation(room):
    p = room.players[1]
    ok = "가" * 4000
    assert note(room, p, ok, 0).status_code == 200
    assert note(room, p, ok + "x", 1).json()["error"]["code"] == "invalid_note"
    for bad in ("a\x00b", "a\x01b", "a\rb", "a\x1bb", "a\x7fb", "a\x85b"):
        r = note(room, p, bad, 1)
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_note", repr(bad)
    # lone surrogate (원시 JSON)
    r = room.client.post(f"/api/rooms/{room.code}/me/notes", content=b'{"text":"a\\ud800b","baseRev":1}',
                         headers={**p.h, "content-type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_note"
    r = room.client.post(f"/api/rooms/{room.code}/me/notes", json={"text": "x", "baseRev": 1, "playerId": "z"}, headers=p.h)
    assert r.status_code == 422
    r = room.client.post(f"/api/rooms/{room.code}/me/notes", json={"text": "x", "baseRev": "1"}, headers=p.h)
    assert r.status_code == 422
    assert board(room, p).json()["note"] == ok


def test_xss_looking_payload_stored_verbatim_as_json_string(room):
    p = room.players[1]
    payload = '<script>alert(1)</script> <img src=x onerror=alert(1)> {{7*7}} \'"; DROP TABLE player_board;-- &amp;'
    assert note(room, p, payload, 0).status_code == 200
    r = board(room, p)
    assert r.headers["content-type"].startswith("application/json")
    assert r.json()["note"] == payload
    assert r.headers.get("cache-control") == "no-store"


def test_suspect_rules(room):
    p, q = room.players[1], room.players[2]
    own, other = char_of(room, p), char_of(room, q)
    assert suspect(room, p, own).json()["error"]["code"] == "invalid_target"
    assert suspect(room, p, "ghost").status_code == 400
    assert suspect(room, p, "").status_code == 400
    r = suspect(room, p, other)
    assert r.status_code == 200 and r.json()["suspectId"] == other
    assert board(room, p).json()["suspectId"] == other
    assert suspect(room, p, None).json().get("suspectId") is None
    assert "suspectId" not in board(room, p).json()
    assert room.client.post(f"/api/rooms/{room.code}/me/suspect", json={"suspectId": 5}, headers=p.h).status_code == 422
    assert room.client.post(f"/api/rooms/{room.code}/me/suspect", json={}, headers=p.h).status_code == 422


def test_rate_limit_and_fake_clock(room, clock):
    p = room.players[1]
    for i in range(60):
        r = note(room, p, f"n{i}", i)
        assert r.status_code == 200, i
    r = note(room, p, "over", 60)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    assert int(r.headers["Retry-After"]) >= 1
    # 다른 플레이어는 영향 없음
    assert note(room, room.players[2], "ok", 0).status_code == 200
    # 읽기는 제한 없음
    assert board(room, p).status_code == 200
    clock.advance(61_000)
    assert note(room, p, "again", 60).status_code == 200


def test_finished_read_only_result_writable(room, h):
    p = room.players[1]
    note(room, p, "x", 0)
    h.set_status(room, "RESULT")
    assert note(room, p, "y", 1).status_code == 200
    h.set_status(room, "FINISHED")
    assert board(room, p).json()["note"] == "y"
    for r in (note(room, p, "z", 2), suspect(room, p, None), star(room, p, h.refs(room)[0])):
        assert r.status_code == 409 and r.json()["error"]["code"] == "game_finished"
    assert board(room, p).json()["note"] == "y"


def test_isolation_between_players_and_rooms(client, room, h):
    p, q = room.players[1], room.players[2]
    note(room, p, "p-note", 0)
    assert board(room, q).json()["note"] == ""
    other = started_room(client, 5)
    assert board(other, other.players[1]).json()["note"] == ""
    # 다른 방 코드로 내 토큰을 쓰면 인증 실패
    r = client.get(f"/api/rooms/{other.code}/me/board", headers=p.h)
    assert r.status_code == 401
    # 방장 특권 없음: 방장 자신의 기록만
    assert board(room, room.host).json()["note"] == ""
    # 대상 ID 를 받는 경로·필드가 없다
    for path in (f"me/board/{q.id}", f"players/{q.id}/board", f"me/notes/{q.id}"):
        assert client.get(f"/api/rooms/{room.code}/{path}", headers=room.host.h).status_code in (404, 405)
    r = client.post(f"/api/rooms/{room.code}/me/notes", json={"text": "h", "baseRev": 0, "playerId": q.id}, headers=room.host.h)
    assert r.status_code == 422
    assert board(room, q).json()["note"] == ""


def test_independence_from_official_records(room, h):
    p = room.players[1]
    ref = h.give(room, p, 0)
    snap = lambda: (h.sql("SELECT * FROM investigations"), h.sql("SELECT * FROM shared_evidence"),
                    h.sql("SELECT * FROM votes"), h.sql("SELECT version, round_index, sub, ends_at, status FROM rooms"),
                    h.sql("SELECT COUNT(*) FROM events"), h.sql("SELECT * FROM idempotency"))
    before = snap()
    state_before = room.state(p)
    note(room, p, "메모", 0)
    star(room, p, ref)
    suspect(room, p, char_of(room, room.players[2]))
    star(room, p, ref, False)
    suspect(room, p, None)
    assert snap() == before
    state_after = room.state(p)
    state_before.pop("serverTime"); state_after.pop("serverTime")
    assert state_after == state_before
    # 임시 지목은 투표와 무관: 투표 테이블이 비어 있고, 지목해도 투표 상태(votedCount 등)가 바뀌지 않는다
    suspect(room, p, char_of(room, room.players[2]))
    assert h.sql("SELECT COUNT(*) FROM votes")[0][0] == 0
    assert room.state(p).get("vote") == state_before.get("vote")


def test_no_board_text_in_logs(room, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    p = room.players[1]
    sentinel = "SENTINEL-LOG-ZZ-4711"
    note(room, p, sentinel, 0)
    note(room, p, sentinel + "\x00", 1)
    assert sentinel not in caplog.text
