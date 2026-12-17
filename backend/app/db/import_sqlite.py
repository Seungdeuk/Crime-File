"""중지한 SQLite v3의 게임 테이블을 비어 있는 PostgreSQL로 이전한다.

DIRECT_DATABASE_URL 또는 DATABASE_URL에 직접 연결 주소를 설정한다.
python -m app.db.import_sqlite --source 파일 [--dry-run] [--backup-dir 폴더]
시험 이전은 스키마, 데이터, 시퀀스를 모두 롤백한다. 실제 이전 전에는 WAL을 반영한
단일 SQLite 백업을 저장한다. 서버 키는 별도로 유지해야 한다.
"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4


class MigrationError(Exception):
    """원본 값이나 접속 정보를 담지 않는 운영자용 오류."""


def _signature(source):
    wal = Path(str(source) + "-wal")
    journal = Path(str(source) + "-journal")
    if journal.exists() and journal.stat().st_size:
        raise MigrationError("저널이 남아 있습니다. 원본 서버에서 복구 후 다시 시도하세요.")
    files = [source, wal] if wal.exists() else [source]
    return [(s.st_ino, s.st_size, s.st_mtime_ns) for s in map(Path.stat, files)]


def _snapshot(source, dest):
    # 체크포인트가 끝나지 않은 WAL을 누락하면 최근 커밋이 사라질 수 있다.
    # 잠금용 SHM은 임시 복사본에서 SQLite가 다시 만든다.
    before = _signature(source)
    shutil.copyfile(source, dest)
    if len(before) == 2:
        shutil.copyfile(str(source) + "-wal", str(dest) + "-wal")
    if _signature(source) != before:
        raise MigrationError("원본이 변경되었습니다. 쓰기 중지 후 다시 시도하세요.")
    return before


def _validate(db):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    if db.execute("PRAGMA user_version").fetchone() != (3,):
        raise MigrationError("SQLite 스키마 v3가 필요합니다.")
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute(
        "PRAGMA foreign_key_check"
    ).fetchone():
        raise MigrationError("SQLite 무결성 검사 실패")


def _backup(db, directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # 같은 디스크의 임시 디렉터리에서 검증까지 마친 파일만 게시한다.
    with TemporaryDirectory(dir=directory, prefix=".pending-") as tmp:
        path = Path(tmp) / "backup.db"
        path.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(path)) as copy:
            db.backup(copy)
            if copy.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise MigrationError("단일 파일 백업 생성 실패")
            _validate(copy)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path.rename(directory / f"sqlite-v3-{stamp}-{uuid4().hex}.db")


def _ordered(cur, *, sqlite=False):
    # 부모 먼저 삽입하고, 같은 시각의 발견 순서가 중요한 테이블은 SQLite의 암시적 rowid도 보존한다.
    yield "rooms", cur.execute('SELECT * FROM rooms ORDER BY id COLLATE "C"')
    yield "players", cur.execute('SELECT * FROM players ORDER BY id COLLATE "C"')
    yield "investigations", cur.execute("SELECT * FROM investigations ORDER BY id")
    if sqlite:
        yield "location_visits", cur.execute("SELECT rowid, * FROM location_visits ORDER BY rowid")
        yield "puzzle_progress", cur.execute("SELECT rowid, * FROM puzzle_progress ORDER BY rowid")
        yield "shared_evidence", cur.execute("SELECT rowid, * FROM shared_evidence ORDER BY rowid")
    else:
        yield "location_visits", cur.execute("SELECT * FROM location_visits ORDER BY rowid")
        yield "puzzle_progress", cur.execute("SELECT * FROM puzzle_progress ORDER BY rowid")
        yield "shared_evidence", cur.execute("SELECT * FROM shared_evidence ORDER BY rowid")
    yield "hotspot_checks", cur.execute(
        'SELECT * FROM hotspot_checks ORDER BY player_id COLLATE "C", round_id COLLATE "C", '
        'location_id COLLATE "C", hotspot_id COLLATE "C"')
    yield "player_board", cur.execute('SELECT * FROM player_board ORDER BY player_id COLLATE "C"')
    yield "evidence_stars", cur.execute(
        'SELECT * FROM evidence_stars ORDER BY player_id COLLATE "C", evidence_id COLLATE "C"')
    yield "evidence_memos", cur.execute(
        'SELECT * FROM evidence_memos ORDER BY player_id COLLATE "C", evidence_id COLLATE "C"')
    yield "votes", cur.execute("SELECT * FROM votes ORDER BY id")
    yield "idempotency", cur.execute(
        'SELECT * FROM idempotency ORDER BY scope COLLATE "C", request_id COLLATE "C"')
    yield "events", cur.execute("SELECT * FROM events ORDER BY id")


def _names(rows):
    return [c[0] for c in rows.description]


def _transfer(source, target):
    from psycopg import sql

    target.execute("SET LOCAL row_security = off")
    target.execute("LOCK TABLE rooms, players, investigations, location_visits, puzzle_progress, shared_evidence, "
                   "hotspot_checks, player_board, evidence_stars, evidence_memos, votes, idempotency, events "
                   "IN ACCESS EXCLUSIVE MODE")
    columns = {}
    with target.cursor(name="cf_empty") as cur:
        for name, rows in _ordered(cur):
            if rows.fetchone() is not None:
                raise MigrationError("대상에 게임 데이터가 있어 중단했습니다.")
            columns[name] = _names(rows)
    tables = {r[0] for r in source.execute("SELECT name FROM sqlite_schema WHERE type='table' "
                                         "AND name NOT LIKE 'sqlite!_%' ESCAPE '!'")}
    if tables != set(columns):
        raise MigrationError("원본과 대상의 게임 테이블 구성이 다릅니다.")

    counts = {}
    with target.cursor() as cur:
        for name, rows in _ordered(source.cursor(), sqlite=True):
            fields = _names(rows)
            if sorted(fields) != sorted(columns[name]):
                raise MigrationError("원본과 대상의 열 구성이 다릅니다.")
            statement = sql.SQL("COPY public.{} ({}) FROM STDIN").format(
                sql.Identifier(name), sql.SQL(", ").join(map(sql.Identifier, fields)))
            counts[name] = 0
            with cur.copy(statement) as stream:
                for row in rows:
                    stream.write_row(row)
                    counts[name] += 1

    # 행 수만 같고 내용이 다른 상황도 거부한다. 대용량 이벤트는 서버 커서로 읽는다.
    target.execute("SET CONSTRAINTS ALL IMMEDIATE")
    with target.cursor(name="cf_verify") as cur:
        for (name, src_rows), (table, dst_rows) in zip(
            _ordered(source.cursor(), sqlite=True), _ordered(cur), strict=True
        ):
            dest_names = _names(dst_rows)
            indexes = [dest_names.index(k) for k in _names(src_rows)]
            if name != table:
                raise MigrationError("검증 순서가 다릅니다.")
            for left, right in zip(src_rows, dst_rows, strict=True):
                if left != tuple(right[i] for i in indexes):
                    raise MigrationError("전송 값이 일치하지 않습니다.")
    _sequences(source, target)
    return counts


def _sequences(source, target):
    # setval은 트랜잭션 롤백에 포함되지 않는다. RESTART로 데이터와 함께 반영한다.
    # SQLite AUTOINCREMENT는 삭제된 가장 큰 ID도 재사용하면 안 된다.
    target.execute("CREATE TEMP TABLE cf_seq (name text PRIMARY KEY, high bigint) ON COMMIT DROP")
    with target.cursor() as cur:
        cur.executemany("INSERT INTO cf_seq VALUES (%s, %s)", source.execute(
            "SELECT name, seq FROM sqlite_sequence WHERE name IN ('events','investigations','votes')"))
    target.execute("""
        DO $body$
        DECLARE t text; col text; high_id bigint; next_id bigint;
        BEGIN
          FOR t, col IN VALUES ('events','id'), ('investigations','id'), ('votes','id'),
                  ('location_visits','rowid'), ('puzzle_progress','rowid'), ('shared_evidence','rowid')
          LOOP
            EXECUTE format('SELECT max(%I) FROM public.%I', col, t) INTO high_id;
            SELECT greatest(0, high_id, (SELECT high FROM pg_temp.cf_seq WHERE name=t)) + 1 INTO next_id;
            EXECUTE format('ALTER TABLE public.%I ALTER COLUMN %I RESTART WITH %s', t, col, next_id);
          END LOOP;
        END $body$
    """)


def migrate(source, url, *, dry_run=False, check_only=False, backup_dir=None):
    import psycopg
    from .postgres import ensure_schema, validate_url

    if not url or not url.startswith(("postgresql://", "postgres://")):
        raise MigrationError("DIRECT_DATABASE_URL 또는 DATABASE_URL에 PostgreSQL 직접 연결 주소를 설정하세요.")
    params = psycopg.conninfo.conninfo_to_dict(url)
    if any(host.lower().split(".")[0].endswith("-pooler") for host in params.get("host", "").split(",")):
        raise MigrationError("이전에는 풀러를 사용할 수 없습니다. DIRECT_DATABASE_URL을 설정하세요.")
    try:
        validate_url(url)
    except RuntimeError:
        raise MigrationError("직접 연결 주소와 원격 PostgreSQL의 필수 TLS 설정을 확인하세요.") from None
    dry_run = dry_run or check_only
    source = Path(source).resolve(strict=True)
    with TemporaryDirectory(prefix="crimefile-migrate-") as tmp:
        dest = Path(tmp).resolve() / "snapshot.db"
        before = _snapshot(source, dest)
        with closing(sqlite3.connect(dest.as_uri() + "?mode=ro", uri=True)) as db:
            _validate(db)
            db.create_collation("C", lambda a, b: (a > b) - (a < b))
            if not dry_run:
                _backup(db, Path(backup_dir) if backup_dir is not None else source.parent / "migration-backups")
            with psycopg.connect(url, connect_timeout=10) as pg:
                pg.execute("SET LOCAL search_path = public")
                pg.execute("SET LOCAL lock_timeout = '10s'")
                pg.execute("SELECT pg_advisory_xact_lock(728194015)")
                ensure_schema(pg)
                counts = _transfer(db, pg)
                if _signature(source) != before:
                    raise MigrationError("전송 중 원본이 변경되어 롤백합니다. 쓰기 중지 후 다시 시도하세요.")
                if dry_run:
                    pg.rollback()
                return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--dry-run", "--check-only", action="store_true", help="백업을 생략하고 검증 후 전체 롤백")
    parser.add_argument("--backup-dir", type=Path, help="기본값은 원본 파일 옆 migration-backups 폴더")
    args = parser.parse_args(argv)
    try:
        url = os.environ.get("DIRECT_DATABASE_URL", os.environ.get("DATABASE_URL"))
        counts = migrate(args.source, url, dry_run=args.dry_run, backup_dir=args.backup_dir)
    except MigrationError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 1
    except Exception as exc:
        sys.stderr.write(f"이전 중단 ({type(exc).__name__}). 원본 및 대상 연결 상태를 확인하세요.\n")
        return 1
    for name, count in counts.items():
        sys.stdout.write(f"{name}  SQLite {count}행 / PostgreSQL {count}행 대조 완료\n")
    status = "검증 후 롤백" if args.dry_run else "백업 및 이전 완료"
    sys.stdout.write(f"{status}. 테이블 {len(counts)}개, 행 {sum(counts.values())}개 대조 완료.\n")
    return 0


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    sys.exit(main())
