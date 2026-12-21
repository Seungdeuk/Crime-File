"""루프백 실서버, 합성 게임, 임시 DB만 사용한다. 성능 수치는 진단용이며 통과 기준은 정합성이다."""
import json
import math
import os
import shutil
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing

import pytest

from .conftest import BACKEND, CULPRITS, Recorder, Room, Server, leaks, wait_until

pytestmark = pytest.mark.realserver


def _burst(jobs, action):
    barrier = threading.Barrier(len(jobs), timeout=15)

    def run(job):
        barrier.wait()
        start = time.perf_counter()
        result = action(job)
        return result, (time.perf_counter() - start) * 1000

    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


def _count(room, sql):
    with closing(sqlite3.connect(room.server.db)) as db:
        return db.execute(sql, (room.code,)).fetchone()[0]


def _stats(samples):
    values = sorted(samples)
    return {name: round(values[math.ceil(q * len(values)) - 1], 1)
            for name, q in (("p50", .50), ("p95", .95), ("max", 1))}


def test_parallel_investigation_and_reconnect_cycles(server, monkeypatch):
    """세 방의 15석에서 요청을 두 번씩 동시에 보내고, 같은 좌석으로 세 번씩 재접속한다."""
    monkeypatch.syspath_prepend(str(BACKEND.parent / "tools" / "ops"))
    from local_stack import listening_pid
    from measure_resources import proc_stats

    # Windows 가상환경의 실행기는 실제 uvicorn 인터프리터를 자식으로 띄운다.
    pid = listening_pid(server.port) if os.name == "nt" else server.proc.pid
    assert pid is not None

    def memory():
        _, rss, private = proc_stats(pid)
        return [round(n / 2**20, 2) for n in (rss, private)]

    measurements = [memory()]
    with ExitStack() as stack:
        rooms = []
        for size in (4, 5, 6):
            room = Room(server, Recorder(), size, "syn-slow")
            stack.callback(room.close)
            rooms.append(room)
        people = [p for room in rooms for p in room.players]
        _burst(rooms, lambda r: r.start())
        _burst(rooms, lambda r: r.consent_all())
        for room in rooms:
            room.wait_round("r-intro")
        _burst(rooms, lambda r: r.consent_all())
        for room in rooms:
            room.wait_round("r-inv1")
        before = [room.host.state()["version"] for room in rooms]
        ids = {p: str(uuid.uuid4()) for p in people}
        index = rooms[0].host.state()["phase"]["roundIndex"]
        replies = _burst(people * 2, lambda p: p.post(
            "investigate", {"locationId": "atrium", "roundIndex": index}, request_id=ids[p]))
        assert all(r.status_code == 200 for r, _ in replies)
        for i in range(len(people)):
            assert sorted(replies[j][0].json()["duplicate"] for j in (i, i + len(people))) == [False, True]
        for room, version in zip(rooms, before):
            assert room.host.state()["version"] == version + room.size
            assert _count(room, "SELECT COUNT(*) FROM location_visits JOIN rooms ON rooms.id=room_id WHERE code=?") == room.size
        measurements.append(memory())
        for _ in range(3):
            _burst(people, lambda p: p.ws.close())
            assert all(not p.ws.thread.is_alive() for p in people)
            for room in rooms:
                wait_until(lambda: not any(p["connected"] for p in room.host.state()["players"]), msg="전원 단절")
            _burst(people, lambda p: p.open_ws())
            wait_until(lambda: all(p.view() and all(v["connected"] for v in p.view()["players"]) for p in people),
                       msg="모든 방 접속 복구")
            for p in people:
                view = p.view()
                assert view["room"]["code"] == p.code and view["you"]["playerId"] == p.pid
                inv = view["investigation"]
                assert inv["chargesLeft"] == inv["chargesTotal"] - 1 and view["evidence"]["mine"]
            measurements.append(memory())
        sizes = [len(raw.encode("utf-8")) for r in rooms for _, where, raw in r.rec.items if where == "ws"
                 and json.loads(raw)["type"] == "state"]
        assert sizes and all(not leaks(r.rec, CULPRITS[r.size]) for r in rooms)
        print("15석 동시 조사 30건(ms)", _stats([ms for _, ms in replies]), "WS 상태 수·바이트", len(sizes),
              _stats(sizes), "서버 RSS·전용 메모리(MiB, 시작/조사/재접속 3회)", measurements)


def test_host_disconnect_transfers_once_and_old_host_rejoins(tmp_path, scen_root):
    with ExitStack() as stack:
        srv = Server(tmp_path, scen_root, HOST_GRACE_SEC="2").start()
        stack.callback(srv.stop)
        room = Room(srv, Recorder(), 4, "syn-slow")
        stack.callback(room.close)
        room.start()
        old, new = room.players[:2]
        wait_until(lambda: all(p["connected"] for p in new.view()["players"]), msg="초기 접속")
        old.ws.close()
        wait_until(lambda: new.view()["you"]["isHost"], msg="방장 자동 이양")
        old.open_ws()
        wait_until(lambda: old.view() is not None, msg="기존 방장 재접속")
        assert not old.view()["you"]["isHost"] and old.view()["you"]["characterId"] == old.cid
        assert old.post("pause").status_code == 403
        assert new.post("pause").status_code == 200 and new.post("resume").status_code == 200
        assert _count(room, "SELECT COUNT(*) FROM events JOIN rooms ON rooms.id=room_id "
                            "WHERE code=? AND type='host_transferred'") == 1


def test_deadline_reads_and_concurrent_vote_replays(tmp_path, scen_root):
    """실제 타이머가 만료되는 시점에 상태를 동시에 읽고, 마지막 투표까지 동일 요청을 재전송한다."""
    # 짧은 타이머 구간만 5초로 둔다. 나머지 단계에서는 검증 중 자동 전환을 방지한다.
    root = tmp_path / "data"
    shutil.copytree(scen_root / "syn-slow", root / "syn-slow")
    path = root / "syn-slow" / "scenario.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    for rnd in raw["rounds"]:
        if rnd["id"] in ("r-inv1", "r-talk2"):
            rnd["durationSec"] = 5
    path.write_text(json.dumps(raw), encoding="utf-8")
    with ExitStack() as stack:
        srv = Server(tmp_path, root).start()
        stack.callback(srv.stop)
        room = Room(srv, Recorder(), 4, "syn-slow")
        stack.callback(room.close)
        room.start()
        room.consent_all()
        room.wait_round("r-intro")
        room.consent_all()
        room.wait_round("r-inv1")
        before = room.host.state()
        phase = before["phase"]
        time.sleep(max(0, phase["endsAt"] - before["serverTime"]) / 1000)
        reads = _burst(room.players * 3, lambda p: p.state())
        assert all(s["phase"]["roundId"] == "r-talk1" and s["version"] == before["version"] + 1 for s, _ in reads)
        stale = room.host.post("investigate", {"roundIndex": phase["roundIndex"], "locationId": "lab"})
        assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_round"
        assert _count(room, "SELECT COUNT(*) FROM location_visits JOIN rooms ON rooms.id=room_id WHERE code=?") == 0
        room.consent_all()
        room.wait_round("r-inv2")
        room.consent_all()
        room.wait_round("r-vote")
        ids = {p: str(uuid.uuid4()) for p in room.players}
        targets = {p: room.players[0 if i else 1].cid for i, p in enumerate(room.players)}
        replies = _burst(room.players * 2, lambda p: p.post("vote", {"target": targets[p]}, request_id=ids[p]))
        assert all(r.status_code == 200 for r, _ in replies)
        for i in range(room.size):
            assert sorted(replies[j][0].json()["duplicate"] for j in (i, i + room.size)) == [False, True]
        wait_until(lambda: room.host.state()["room"]["status"] in ("RESULT", "FINISHED"), msg="투표 마감")
        assert _count(room, "SELECT COUNT(*) FROM votes JOIN rooms ON rooms.id=room_id WHERE code=?") == room.size
        assert _count(room, "SELECT COUNT(*) FROM events JOIN rooms ON rooms.id=room_id "
                            "WHERE code=? AND type='vote_closed'") == 1
