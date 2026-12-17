"""실제 임시 PostgreSQL과 합성 SQLite로 전송 및 롤백을 검사한다."""
from contextlib import closing
import hashlib
import secrets
from urllib.parse import urlunsplit
import sqlite3

import pytest

from app.db.connection import connect, init_db
from app.db.import_sqlite import MigrationError, main, migrate

psycopg = pytest.importorskip("psycopg")


@pytest.fixture
def source(tmp_path):
    """SQLite의 마지막 커밋과 삭제한 ID의 상한을 WAL에 남겨 둔다."""
    path = tmp_path / "synthetic-test.db"
    with closing(connect(path)) as db:
        init_db(db)
        db.execute("PRAGMA wal_autocheckpoint=0")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.executescript("""
            BEGIN;
            INSERT INTO rooms(id, code, scenario_id, scenario_hash, variant, created_at, updated_at, ends_at)
                VALUES ('r','TESTQA','fixture','digest',4,1712345678901,1712345678902,1712345678903);
            INSERT INTO players(id, room_id, token_hash, nickname, seat_no, joined_at)
                VALUES ('p','r','test-token-hash','테스트',1,1712345678901);
            INSERT INTO investigations VALUES (5,'r','p','e','a','i',17);
            INSERT INTO location_visits(rowid,room_id,player_id,round_id,location_id,created_at)
                VALUES (19,'r','p','i','a',17);
            INSERT INTO hotspot_checks VALUES ('r','p','i','a','h',17);
            INSERT INTO puzzle_progress(rowid,room_id,player_id,puzzle_id,discovered_at,hints_used)
                VALUES (21,'r','p','z',17,1);
            INSERT INTO shared_evidence(rowid,room_id,evidence_id,shared_by_player_id,round_id,created_at)
                VALUES (22,'r','e',NULL,'i',17), (24,'r','b','p','i',17);
            INSERT INTO player_board VALUES ('p','r','합성 메모',2,NULL,17);
            INSERT INTO evidence_stars VALUES ('p','r','e',17);
            INSERT INTO evidence_memos VALUES ('p','r','e','테스트',17);
            INSERT INTO votes VALUES (43,'r',1,'p',NULL,NULL,17);
            INSERT INTO idempotency VALUES ('room:r','q','digest',201,17);
            INSERT INTO events VALUES (33,'r',1,'fixture','{}',17),(52,'r',2,'deleted','{}',18);
            DELETE FROM events WHERE id=52;
            COMMIT;
        """)
        db.execute("UPDATE player_board SET note=?", ("합성\n메모\t\\N %s ' ? 🔒",))
        db.commit()
        assert path.with_name(path.name + "-wal").stat().st_size > 0
        yield path


def fingerprint(path):
    return {f.name: hashlib.sha256(f.read_bytes()).digest() for f in path.parent.glob(path.name + "*")}


def test_wal_full_import_and_sequences(pg_url, source):
    before = fingerprint(source)
    counts = migrate(source, pg_url)
    assert len(counts) == 13 and sum(counts.values()) == 14
    assert before == fingerprint(source)
    backup, = (source.parent / "migration-backups").glob("*.db")
    with closing(sqlite3.connect(backup.as_uri() + "?mode=ro&immutable=1", uri=True)) as copy:
        assert copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert copy.execute("PRAGMA foreign_key_check").fetchall() == []
        assert copy.execute("SELECT note FROM player_board").fetchone() == ("합성\n메모\t\\N %s ' ? 🔒",)
        assert copy.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone() == (52,)
    with psycopg.connect(pg_url) as pg:
        assert pg.execute("SELECT ends_at FROM rooms").fetchone() == (1712345678903,)
        assert pg.execute("SELECT note FROM player_board").fetchone() == ("합성\n메모\t\\N %s ' ? 🔒",)
        assert pg.execute("SELECT rowid FROM shared_evidence ORDER BY created_at,rowid").fetchall() == [(22,), (24,)]
        assert pg.execute("SELECT token_hash FROM players").fetchone() == ("test-token-hash",)
        assert pg.execute("SELECT target_character_id FROM votes").fetchone() == (None,)
        assert pg.execute("""
            SELECT nextval(pg_get_serial_sequence('events','id')),
                   nextval(pg_get_serial_sequence('investigations','id')),
                   nextval(pg_get_serial_sequence('votes','id')),
                   nextval(pg_get_serial_sequence('location_visits','rowid')),
                   nextval(pg_get_serial_sequence('puzzle_progress','rowid')),
                   nextval(pg_get_serial_sequence('shared_evidence','rowid'))
        """).fetchone() == (53, 6, 44, 20, 22, 25)


def test_cli_rollback_then_commit_and_reject_replay(pg_url, source, monkeypatch, capsys):
    from app.db.postgres import initialize

    monkeypatch.delenv("DIRECT_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", pg_url)
    backup_dir = source.parent / "테스트 백업"
    args = ["--source", str(source), "--backup-dir", str(backup_dir)]
    initialize(pg_url)
    assert main([*args, "--check-only"]) == 0
    assert not backup_dir.exists()
    with psycopg.connect(pg_url) as pg:
        assert pg.execute("SELECT count(*) FROM rooms").fetchone() == (0,)
        assert pg.execute("SELECT nextval(pg_get_serial_sequence('events','id'))").fetchone() == (1,)
    assert main(args) == 0
    first, = backup_dir.glob("*.db")
    before = fingerprint(first)
    assert main(args) == 1
    assert fingerprint(first) == before
    captured = capsys.readouterr()
    for marker in (str(source), pg_url, "테스트", "합성", "test-token-hash", "TESTQA"):
        assert marker not in captured.out + captured.err
    with psycopg.connect(pg_url) as pg:
        assert pg.execute("SELECT count(*) FROM rooms").fetchone() == (1,)
        assert pg.execute("SELECT count(*) FROM events").fetchone() == (1,)


def test_cli_dry_run_rolls_back_schema_and_prefers_direct(pg_url, source, monkeypatch, capsys):
    monkeypatch.setenv("DIRECT_DATABASE_URL", pg_url)
    monkeypatch.setenv("DATABASE_URL", "postgresql://local-pooler.invalid/unused")
    before = fingerprint(source)
    assert main(["--dry-run", "--source", str(source)]) == 0
    output = capsys.readouterr().out
    assert len(output.splitlines()) == 14
    assert "shared_evidence  SQLite 2행 / PostgreSQL 2행" in output
    assert "테이블 13개, 행 14개" in output
    assert before == fingerprint(source)
    assert not (source.parent / "migration-backups").exists()
    with psycopg.connect(pg_url) as pg:
        assert pg.execute("SELECT to_regclass('public.rooms')").fetchone() == (None,)


def test_cli_rejects_pooled_url_without_echoing_credentials(source, monkeypatch, capsys):
    monkeypatch.delenv("DIRECT_DATABASE_URL", raising=False)
    marker = secrets.token_hex(16)
    monkeypatch.setenv("DATABASE_URL", urlunsplit(("postgresql", f"guest:{marker}@local-pooler.invalid", "/unused", "", "")))
    assert main(["--source", str(source)]) == 1
    output = capsys.readouterr().err
    assert "DIRECT_DATABASE_URL" in output
    assert marker not in output
    assert not (source.parent / "migration-backups").exists()


@pytest.mark.parametrize("extra", [[], ["--dry-run"]])
def test_cli_rejects_insecure_remote_before_snapshot(tmp_path, monkeypatch, capsys, extra):
    marker = secrets.token_hex(16)
    monkeypatch.setenv("DIRECT_DATABASE_URL", urlunsplit(("postgresql", f"guest:{marker}@db.invalid", "/test", "sslmode=disable", "")))
    monkeypatch.setattr(psycopg, "connect", lambda *a, **kw: pytest.fail("unexpected remote connection"))
    assert main(["--source", str(tmp_path / "missing.db"), *extra]) == 1
    output = capsys.readouterr().err
    assert "TLS" in output
    assert marker not in output
    assert "db.invalid" not in output


def test_failed_backup_stops_before_target_setup(pg_url, source):
    with pytest.raises(OSError):
        migrate(source, pg_url, backup_dir=source)
    with psycopg.connect(pg_url) as pg:
        assert pg.execute("SELECT to_regclass('public.rooms')").fetchone() == (None,)


def test_rollback_if_sqlite_changes_after_snapshot(pg_url, source, monkeypatch):
    from app.db import import_sqlite

    transfer = import_sqlite._transfer

    def transfer_while_writing(db, target):
        counts = transfer(db, target)
        with closing(connect(source)) as writer:
            writer.execute("UPDATE player_board SET note='later'")
            writer.commit()
        return counts

    monkeypatch.setattr(import_sqlite, "_transfer", transfer_while_writing)
    with pytest.raises(MigrationError, match="원본이 변경"):
        migrate(source, pg_url)
    with psycopg.connect(pg_url) as pg:
        assert pg.execute("SELECT to_regclass('public.rooms')").fetchone() == (None,)


def test_rollback_when_destination_changes_value(pg_url, source):
    from app.db.postgres import initialize

    initialize(pg_url)
    with psycopg.connect(pg_url) as pg:
        pg.execute("""CREATE FUNCTION synthetic_test_change() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN NEW.note := 'changed'; RETURN NEW; END $$""")
        pg.execute("""CREATE TRIGGER synthetic_test_change BEFORE INSERT ON player_board
                    FOR EACH ROW EXECUTE FUNCTION synthetic_test_change()""")
    with pytest.raises(MigrationError, match="전송 값"):
        migrate(source, pg_url)
    with psycopg.connect(pg_url) as pg:
        assert pg.execute("SELECT count(*) FROM events").fetchone() == (0,)
        assert pg.execute("SELECT count(*) FROM rooms").fetchone() == (0,)


def test_reject_unknown_source_table(pg_url, source):
    with closing(connect(source)) as db:
        db.execute("CREATE TABLE unknown_data (id INTEGER PRIMARY KEY)")
    with pytest.raises(MigrationError, match="테이블 구성"):
        migrate(source, pg_url)


def test_reject_orphan_without_modifying_source(pg_url, source):
    with closing(connect(source)) as db:
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("UPDATE investigations SET player_id='missing'")
        db.commit()
    before = fingerprint(source)
    with pytest.raises(MigrationError, match="무결성"):
        migrate(source, pg_url)
    assert before == fingerprint(source)
