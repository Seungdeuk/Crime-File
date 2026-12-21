"""실제 명령행으로 합성 SQLite와 이미지·서버 키의 왕복 및 실패 경로를 검증한다."""
import io
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
from contextlib import closing

import pytest

from app.db.connection import connect, init_db


TOOL = Path(__file__).resolve().parents[3] / "deploy/cloud/backup.py"
SECRET = b"synthetic-example-secret-0123456789\r\n"


def run(*argv, fail=False):
    p = subprocess.run([sys.executable, "-I", "-B", TOOL, *argv], capture_output=True, timeout=25)
    assert SECRET.strip() not in p.stdout + p.stderr and b"traceback" not in p.stderr.lower()
    if fail:
        assert p.returncode == 1 and not p.stdout and b"synthetic" not in p.stderr
        return None
    assert p.returncode == 0 and not p.stderr and len(p.stdout.splitlines()) == 1, p.stderr
    return Path(p.stdout.decode("utf8").strip())


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "cases"
    pkg = root / "synthetic"
    (pkg / "assets" / "private").mkdir(parents=True)
    (pkg / "scenario.json").write_bytes(b"{}")
    (pkg / "assets" / "private" / "sample.png").write_bytes(bytes(range(256)))
    (pkg / "empty").mkdir()
    key = tmp_path / "key"
    key.write_bytes(SECRET)
    db = tmp_path / "game.db"
    with closing(connect(db)) as conn:
        init_db(conn)
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("INSERT INTO rooms(id,code,scenario_id,scenario_hash,variant,created_at,updated_at)"
                     " VALUES('id','SYNTH','synthetic','test',4,1,1)")
        conn.commit()
        yield ["create", "--db", db, "--scenarios", root, "--secret", key, "--dest", tmp_path / "backups"]


def test_online_round_trip(source, tmp_path):
    assert Path(str(source[2]) + "-wal").stat().st_size > 0
    archive = run(*source)
    dest = tmp_path / "restored"
    assert run("restore", "--archive", archive, "--dest", dest) == dest
    assert {p.name for p in dest.iterdir()} == {"rooms.db", "server_secret.txt", "scenarios"}
    assert (dest / "server_secret.txt").read_bytes() == SECRET
    pkg = dest / "scenarios/synthetic"
    assert (pkg / "assets/private/sample.png").read_bytes() == bytes(range(256))
    assert (pkg / "empty").is_dir()
    with closing(sqlite3.connect(dest / "rooms.db")) as db:
        assert db.execute("SELECT count(*) FROM rooms").fetchone() == (1,)
    if os.name != "nt":
        for path in (archive, dest, *dest.rglob("*")):
            assert path.stat().st_mode & 0o077 == 0
    run("restore", "--archive", archive, "--dest", dest, fail=True)
    assert (dest / "server_secret.txt").read_bytes() == SECRET


def test_rotation_only_explicit_after_success(source):
    previous = [run(*source), run(*source)]
    other = source[-1] / "crimefile-cloud-other.tar.gz"
    other.write_bytes(b"unrelated")
    run(*source, "--keep", "0", fail=True)
    source[6].write_bytes(b"bad")
    run(*source, "--keep", "1", fail=True)
    assert all(a.exists() for a in previous)
    source[6].write_bytes(SECRET)
    newest = run(*source, "--keep", "2")
    assert set(source[-1].iterdir()) == {other, previous[-1], newest}


def test_reject_recursive_backup_and_invalid_db(source, tmp_path):
    run(*source[:-1], source[4] / "nested", fail=True)
    assert not (source[4] / "nested").exists()
    source[2] = tmp_path / "bad.db"
    source[2].write_bytes(b"invalid")
    run(*source, fail=True)
    assert not list(source[-1].iterdir())


@pytest.mark.parametrize("attack", ["content", "crc", "duplicate", "traversal", "link", "alternate_stream"])
def test_reject_modified_archive(source, tmp_path, attack):
    archive = run(*source)
    bad = tmp_path / "bad.tar.gz"
    if attack == "crc":
        bad.write_bytes(archive.read_bytes()[:-8])
    else:
        with tarfile.open(archive) as original, tarfile.open(bad, "w:gz") as fake:
            for item in original:
                payload = original.extractfile(item) if item.isfile() else None
                if item.name == "server_secret.txt":
                    if attack == "content":
                        payload = io.BytesIO(b"x" * item.size)
                    elif attack == "duplicate":
                        fake.addfile(item, io.BytesIO(SECRET))
                    elif attack == "traversal":
                        item.name = "scenarios/../../../escaped"
                    elif attack == "link":
                        item.type = tarfile.SYMTYPE
                        item.linkname = "../escaped"
                        item.size = 0
                        payload = None
                    elif attack == "alternate_stream":
                        item.name = "scenarios/sample:stream"
                fake.addfile(item, payload)
    dest = tmp_path / "new"
    run("restore", "--archive", bad, "--dest", dest, fail=True)
    assert not dest.exists() and not (tmp_path / "escaped").exists()


def test_reject_link_below_package(source, tmp_path):
    target = tmp_path / "other"
    target.mkdir()
    link = source[4] / "synthetic/linked"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    run(*source, fail=True)


@pytest.mark.skipif(os.name != "nt", reason="Windows 패키지 정션 전용")
def test_top_junction(source, tmp_path):
    import _winapi
    root = tmp_path / "registered"
    root.mkdir()
    _winapi.CreateJunction(str(source[4] / "synthetic"), str(root / "synthetic"))
    source[4] = root
    archive = run(*source)
    dest = run("restore", "--archive", archive, "--dest", tmp_path / "restored")
    pkg = dest / "scenarios/synthetic"
    assert not pkg.is_junction() and (pkg / "scenario.json").read_bytes() == b"{}"
