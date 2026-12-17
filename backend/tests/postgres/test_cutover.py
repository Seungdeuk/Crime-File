"""SQLite에서 시작한 합성 게임이 PostgreSQL로 그대로 이어지는지 확인한다."""
from contextlib import closing
import hashlib
from pathlib import Path
import socket

import pytest

from app.context import AppContext
from app.db.import_sqlite import migrate
from app.scenario.loader import Catalog
from app.settings import Settings
from tests.e2e.harness import Env, SYN_ROOT
from tests.e2e.test_restart import snap, to_investigation_with_board


def test_resume_four_seats_after_import(tmp_path, pg_url):
    with closing(Env(tmp_path, SYN_ROOT)) as env:
        game, _ = to_investigation_with_board(env, 4)
        before = [snap(game, p) for p in game.players]
        source = Path(env.settings.db_path)
    digest = hashlib.sha256(source.read_bytes()).digest()
    dry = migrate(source, pg_url, dry_run=True)
    counts = migrate(source, pg_url)
    assert counts == dry and len(counts) == 13 and counts["players"] == 4
    assert hashlib.sha256(source.read_bytes()).digest() == digest
    with closing(env.restart(database_url=pg_url, db_auto_init=False)) as new:
        game.rebind(new)
        assert [snap(game, p) for p in game.players] == before
        assert game.walk_to_finished()["result"]["final"]
        new.integrity()


def test_database_url_never_falls_back(tmp_path):
    pytest.importorskip("psycopg")
    path = tmp_path / "unexpected.db"
    cfg = {"SERVER_SECRET": "s" * 32, "DB_PATH": str(path), "SCENARIO_DIR": str(SYN_ROOT)}
    assert Settings.from_env(cfg).database_url is None
    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        closed = f"postgresql://127.0.0.1:{unavailable.getsockname()[1]}/unavailable"
        for url in ("", "unsupported", closed):
            settings = Settings.from_env({**cfg, "DATABASE_URL": url})
            assert "s" * 32 not in repr(settings)
            assert not url or url not in repr(settings)
            with pytest.raises(RuntimeError):
                AppContext(settings, Catalog())
            assert not path.exists()
