"""한 프로세스에서 연속 플레이 후 저장 상태와 메모리를 측정한다."""
import os
import sqlite3
from contextlib import closing

import pytest

from .conftest import BACKEND, Player
from .test_realserver_e2e import play_full_game


@pytest.mark.realserver
def test_three_finished_rooms_and_image_cost(server, monkeypatch):
    monkeypatch.syspath_prepend(str(BACKEND.parent / "tools" / "ops"))
    from local_stack import listening_pid
    from measure_resources import proc_stats

    pid = listening_pid(server.port) if os.name == "nt" else server.proc.pid
    assert pid is not None
    images = []
    original = Player.get

    def timed_get(player, tail, **kw):
        response = original(player, tail, **kw)
        if tail == "assets/truth":
            assert "no-store" in response.headers["cache-control"]
            images.append((len(response.content), round(1000 * response.elapsed.total_seconds(), 1)))
        return response

    monkeypatch.setattr(Player, "get", timed_get)
    samples = []
    for count in range(4):
        if count:
            game = play_full_game(server, 4)
            assert not game["leaks"] and min(game["ws_frames"]) >= 3
        with closing(sqlite3.connect(server.db)) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert db.execute("SELECT count(*) FROM rooms WHERE status='FINISHED'").fetchone()[0] == count
            assert db.execute("SELECT count(*) FROM rooms").fetchone()[0] == count
            assert db.execute("SELECT count(*) FROM votes").fetchone()[0] == 4 * count
            size = db.execute("PRAGMA page_size").fetchone()[0] * db.execute("PRAGMA page_count").fetchone()[0]
        _, rss, private = proc_stats(pid)
        samples.append((round(rss / 2**20, 2), round(private / 2**20, 2), size // 1024))
    assert len(images) == 3 and "Traceback" not in server.log_text()
    print("연속 게임 RSS·전용 메모리(MiB)·DB(KiB)", samples, "합성 이미지(B, ms)", images)
