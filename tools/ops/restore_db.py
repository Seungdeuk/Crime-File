"""백업에서 DB 복구. 반드시 앱을 멈춘 뒤 실행한다.

사용법:
    python tools/ops/restore_db.py --backup <백업 파일> --db <DB 파일> [--allow-missing]

- 백업의 무결성을 먼저 검사하고, 실패하면 현재 DB 를 건드리지 않는다.
- 백업은 SQLite 백업 API 로 읽는다: 옆에 `-wal` 이 있는 파일(예: `.pre-restore-*`)을 주면 그 내용까지 복사한다.
- 현재 DB·-wal·-shm 은 지우지 않고 `<DB>.pre-restore-<시각>[-번호]` 로 옮긴다 (옛 -wal 이 새 DB 에 섞이면 손상된다). 기존 파일은 덮어쓰지 않는다.
- 대상 DB 가 없으면 경로 오타로 보고 거부한다. 새 서버에 처음 복구할 때만 --allow-missing.
- 앱이 헬스 체크에 응답하면 거부한다 (--health-url "" 로 끌 수 있다).
- Linux 에서는 앱과 같은 사용자(crimefile)로 실행해 파일 소유자를 맞춘다.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import uuid
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup_db import check_db  # noqa: E402

DEFAULT_HEALTH = "http://127.0.0.1:8000/api/health"


def app_is_running(url: str) -> bool:
    try:
        # 부하·DB 잠금 중에는 헬스 체크 응답이 10초를 넘을 수 있다
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=15):
            return True
    except urllib.error.HTTPError:
        return True  # 503 등이라도 프로세스가 살아 있다
    except urllib.error.URLError as e:
        return isinstance(e.reason, TimeoutError)  # 응답이 늦은 것은 실행 중으로 본다
    except TimeoutError:
        return True
    except OSError:
        return False


def _aside_base(db: Path) -> str:
    """아직 아무 파일도 쓰지 않은 보관 이름 (같은 초에 두 번 복구해도 이전 원본을 덮어쓰지 않는다)."""
    stem = f"{db.name}.pre-restore-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
    base, n = stem, 0
    while any(db.with_name(base + s).exists() for s in ("", "-wal", "-shm")):
        n += 1
        base = f"{stem}-{n}"
    return base


def restore(backup_file: Path, db: Path, allow_missing: bool = False) -> Path | None:
    """복구하고, 옮겨 둔 이전 DB 경로(없었으면 None)를 돌려준다."""
    check_db(backup_file)
    if db.exists():
        if os.path.samefile(backup_file, db):
            raise RuntimeError("백업과 대상이 같은 파일입니다")
    elif not allow_missing:
        raise RuntimeError("대상 DB 가 없습니다. 경로를 확인하세요 (새로 만들려면 --allow-missing)")
    db.parent.mkdir(parents=True, exist_ok=True)
    tmp = db.with_name(f"{db.name}.restoring-{os.getpid()}-{uuid.uuid4().hex[:8]}")
    os.close(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        # 파일 복사가 아니라 백업 API: 원본 옆의 -wal 에만 있는 변경도 포함된다. 원본 DB·-wal 은 바꾸지 않는다.
        with closing(sqlite3.connect(backup_file.resolve().as_uri() + "?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(str(tmp))) as dst:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")
        check_db(tmp)
        base = _aside_base(db)
        aside = None
        # 본 파일이 열려 있으면(Windows) 첫 이동에서 실패하고 아무것도 바뀌지 않는다
        for suffix in ("", "-wal", "-shm"):
            cur = db.with_name(db.name + suffix)
            if cur.exists():
                target = db.with_name(base + suffix)
                os.replace(cur, target)
                aside = aside or target
        os.replace(tmp, db)
    finally:
        for suffix in ("", "-wal", "-shm", "-journal"):
            tmp.with_name(tmp.name + suffix).unlink(missing_ok=True)
    return aside


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="CRIME FILE SQLite 복구 (앱을 멈춘 뒤)")
    ap.add_argument("--backup", required=True, type=Path)
    ap.add_argument("--db", required=True, type=Path)
    ap.add_argument("--health-url", default=DEFAULT_HEALTH)
    ap.add_argument("--allow-missing", action="store_true", help="대상 DB 가 없어도 새로 만든다")
    a = ap.parse_args(argv)
    if a.health_url and app_is_running(a.health_url):
        print("앱이 실행 중입니다. 먼저 멈추세요.", file=sys.stderr)
        return 2
    try:
        aside = restore(a.backup, a.db, a.allow_missing)
    except (OSError, RuntimeError, sqlite3.Error) as e:
        print(f"복구 실패: {e}", file=sys.stderr)
        return 1
    print("복구 완료" + (f" (이전 파일: {aside.name})" if aside else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
