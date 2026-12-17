"""tools/ops 의 백업·복구 스크립트: 온라인 백업, 무결성 검사, 보존 개수, 복구의 안전장치. 합성 행만 쓴다."""
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

import pytest

from app.db.connection import connect, init_db

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "ops"))
import backup_db  # noqa: E402
import restore_db  # noqa: E402


def _add_room(conn, n: int) -> None:
    conn.execute("INSERT INTO rooms (id, code, scenario_id, scenario_hash, variant, created_at, updated_at) "
                 "VALUES (?,?,?,?,?,?,?)", (f"r{n}", f"CODE{n:02d}", "syn", "h", 4, 1, 1))
    conn.commit()


def _codes(path: Path) -> list[str]:
    with closing(sqlite3.connect(str(path))) as c:
        return [r[0] for r in c.execute("SELECT code FROM rooms ORDER BY code")]


@pytest.fixture
def live(tmp_path):
    """앱처럼 WAL 모드로 연결을 열어 둔 DB (최근 변경은 -wal 에 있다)."""
    path = tmp_path / "data" / "crimefile.db"
    path.parent.mkdir()
    conn = connect(path)
    init_db(conn)
    conn.execute("PRAGMA wal_autocheckpoint = 0")
    _add_room(conn, 1)
    yield path, conn
    conn.close()


def test_online_backup_includes_wal_changes(live, tmp_path):
    path, conn = live
    _add_room(conn, 2)
    assert path.with_name(path.name + "-wal").stat().st_size > 0
    out = backup_db.backup(path, tmp_path / "bk")
    assert _codes(out) == ["CODE01", "CODE02"]
    assert not out.with_name(out.name + "-wal").exists()
    backup_db.check_db(out)


def test_retention_keeps_newest_and_ignores_other_files(live, tmp_path):
    path, _ = live
    bk = tmp_path / "bk"
    bk.mkdir()
    other = bk / "keep-me.db"
    other.write_bytes(b"x")
    made = [backup_db.backup(path, bk, keep=3, now=1_700_000_000 + i) for i in range(5)]
    made += [backup_db.backup(path, bk, keep=3, now=1_700_000_004) for _ in range(2)]  # 같은 초
    assert len(set(made)) == 7
    assert backup_db.list_backups(bk) == [made[4], made[5], made[6]]
    assert other.exists()
    assert not list(bk.glob("*.partial"))


def test_backup_of_corrupt_db_fails_and_keeps_old_backups(live, tmp_path):
    path, conn = live
    bk = tmp_path / "bk"
    good = backup_db.backup(path, bk, keep=1, now=1_700_000_000)
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database" * 500)
    assert backup_db.main(["--db", str(bad), "--out", str(bk), "--keep", "1"]) == 1
    assert backup_db.list_backups(bk) == [good]


def test_restore_replaces_db_and_sets_old_files_aside(live, tmp_path):
    path, conn = live
    good = backup_db.backup(path, tmp_path / "bk")
    _add_room(conn, 2)
    conn.close()
    path.with_name(path.name + "-wal").write_bytes(b"stale wal")  # 새 DB 에 섞이면 안 된다
    aside = restore_db.restore(good, path)
    assert aside is not None and aside.exists()
    assert _codes(path) == ["CODE01"]
    assert not path.with_name(path.name + "-wal").exists()


def test_restore_rejects_bad_backup_without_touching_db(live, tmp_path):
    path, conn = live
    conn.close()
    before = path.read_bytes()
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"garbage" * 500)
    assert restore_db.main(["--backup", str(bad), "--db", str(path), "--health-url", ""]) == 1
    other = tmp_path / "other.db"
    with closing(sqlite3.connect(str(other))) as c:
        c.execute("CREATE TABLE t (x)")
        c.commit()
    assert restore_db.main(["--backup", str(other), "--db", str(path), "--health-url", ""]) == 1
    assert path.read_bytes() == before


def test_restore_refuses_while_app_answers(live, tmp_path, monkeypatch):
    path, _ = live
    good = backup_db.backup(path, tmp_path / "bk")
    monkeypatch.setattr(restore_db, "app_is_running", lambda url: True)
    assert restore_db.main(["--backup", str(good), "--db", str(path)]) == 2


def test_restore_from_pre_restore_file_keeps_its_wal(live, tmp_path):
    """옮겨 둔 `.pre-restore-*` 는 최근 변경이 옆 -wal 에만 있을 수 있다. 다시 되돌릴 때 잃으면 안 된다."""
    path, conn = live
    old = backup_db.backup(path, tmp_path / "bk")
    _add_room(conn, 2)  # CODE02 는 -wal 에만 있다
    saved = {s: path.with_name(path.name + s).read_bytes() for s in ("", "-wal")}
    conn.close()  # 닫으면 checkpoint 되므로, 강제 종료된 상태(-wal 남음)를 다시 만든다
    for suffix, data in saved.items():
        path.with_name(path.name + suffix).write_bytes(data)
    aside = restore_db.restore(old, path)
    wal = aside.with_name(aside.name + "-wal")
    assert wal.stat().st_size > 0 and _codes(path) == ["CODE01"]
    before = (aside.read_bytes(), wal.read_bytes())

    assert restore_db.main(["--backup", str(aside), "--db", str(path), "--health-url", ""]) == 0
    assert _codes(path) == ["CODE01", "CODE02"]
    assert (aside.read_bytes(), wal.read_bytes()) == before
    assert not list(path.parent.glob("*.restoring*"))


def test_two_restores_in_the_same_second_keep_both_originals(live, tmp_path, monkeypatch):
    path, conn = live
    first = backup_db.backup(path, tmp_path / "bk")
    _add_room(conn, 2)
    second = backup_db.backup(path, tmp_path / "bk")
    _add_room(conn, 3)
    conn.close()
    fixed = time.gmtime(1_700_000_000)
    monkeypatch.setattr(restore_db.time, "gmtime", lambda *a: fixed)
    a1 = restore_db.restore(first, path)
    a2 = restore_db.restore(second, path)
    assert a1 != a2
    assert _codes(a1) == ["CODE01", "CODE02", "CODE03"]
    assert _codes(a2) == ["CODE01"]
    assert _codes(path) == ["CODE01", "CODE02"]


def test_restore_refuses_missing_target_and_same_file(live, tmp_path):
    path, conn = live
    good = backup_db.backup(path, tmp_path / "bk")
    conn.close()
    typo = tmp_path / "data" / "crimefil.db"
    args = ["--backup", str(good), "--db", str(typo), "--health-url", ""]
    assert restore_db.main(args) == 1 and not typo.exists()
    assert restore_db.main([*args, "--allow-missing"]) == 0 and _codes(typo) == ["CODE01"]
    assert restore_db.main(["--backup", str(path), "--db", str(path), "--health-url", ""]) == 1
    assert _codes(path) == ["CODE01"]


def test_backup_leaves_other_processes_partial_alone(live, tmp_path):
    path, _ = live
    bk = tmp_path / "bk"
    bk.mkdir()
    other = bk / "crimefile-20231114T221320Z.partial"
    other.write_bytes(b"in progress")
    backup_db.backup(path, bk, now=1_700_000_000)
    assert other.read_bytes() == b"in progress"
    assert list(bk.glob("*.partial")) == [other]
