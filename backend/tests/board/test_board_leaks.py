import json

from .conftest import board, char_of, note, star, suspect
from tests.realtime.conftest import open_ws, recv_state


def test_other_players_never_see_board_data(room, h):
    p = room.players[1]
    others = [x for x in room.players if x is not p]
    ref = h.give(room, p, 0)
    sentinel = "NOTE-SENTINEL-Q9X7"
    target = char_of(room, room.players[2])
    # 다른 플레이어들의 WS 를 먼저 열어 둔다
    cms = []
    wss = []
    for o in others[:2]:
        cm, ws = open_ws(room.client, room.code, o.token)
        cms.append(cm)
        wss.append(ws)
        recv_state(ws)
    mine_ws_cm, mine_ws = open_ws(room.client, room.code, p.token)
    first = recv_state(mine_ws)
    bodies = []
    for r in (note(room, p, sentinel, 0), star(room, p, ref), suspect(room, p, target)):
        assert r.status_code == 200
    # 행동(ActionResponse)과 상태가 오가게 해 본다
    for o in others:
        bodies.append(json.dumps(room.state(o), ensure_ascii=False))
    ar = room.post(others[0], "ready", {"ready": True})
    bodies.append(ar.text)
    ar = room.post(p, "ready", {"ready": True})
    bodies.append(ar.text)
    # 본인 /state 에도 메모·별표·지목은 없다
    mine = json.dumps(room.state(p), ensure_ascii=False)
    bodies.append(mine)
    for b in bodies:
        assert sentinel not in b
        assert ref not in b or b is mine  # 본인 증거 ref 는 (Investigation 이 만든) 본인 증거함에는 있을 수 있다
        assert '"noteRev"' not in b and '"starred"' not in b and '"suspectId"' not in b and '"note"' not in b and '"memos"' not in b
    # 상태가 오는 중이면 WS 프레임에서도 검사 (타임아웃 없는 receive 를 피하려고 push 된 것만 소비)
    for ws in wss + [mine_ws]:
        try:
            ws.close()
        except Exception:
            pass
    for cm in cms + [mine_ws_cm]:
        try:
            cm.__exit__(None, None, None)
        except Exception:
            pass
    assert sentinel not in json.dumps(first)
    # 임시 지목 대상이 지목 사실로 알게 되지 않는다: 대상의 board 는 비어 있다
    assert board(room, room.players[2]).json() == {"note": "", "noteRev": 0, "starred": [], "memos": []}


def test_ws_frames_have_no_board_fields(room, h):
    p, q = room.players[1], room.players[2]
    sentinel = "WS-SENTINEL-K3"
    ref = h.give(room, p, 0)
    note(room, p, sentinel, 0)
    star(room, p, ref)
    suspect(room, p, char_of(room, q))
    for who in (q, p):  # 다른 사람과 본인 모두: 연결 직후 전체 프레임에 개인 기록이 없다
        cm, ws = open_ws(room.client, room.code, who.token)
        with cm:
            frame = json.dumps(recv_state(ws))
            assert sentinel not in frame
            for k in ("note", "noteRev", "starred", "suspectId", "memos"):
                assert f'"{k}"' not in frame
            if who is q:
                assert ref not in frame


def test_errors_do_not_echo_note(room):
    p = room.players[1]
    s = "ECHO-SENTINEL-77"
    r = note(room, p, s + "\x00", 0)
    assert s not in r.text
    r = room.client.post(f"/api/rooms/{room.code}/me/notes", json={"text": s, "baseRev": "x"}, headers=p.h)
    assert s not in r.text
