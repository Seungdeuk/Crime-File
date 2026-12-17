"""SQLite 온라인 백업: 앱이 실행 중이어도 일관된 복사본을 만들고, 무결성을 검사하고, 최근 N개만 남긴다.

사용법:
    python tools/ops/backup_db.py --db <DB 파일> --out <백업 폴더> [--keep 14]

표준 라이브러리만 쓴다. 백업에는 토큰 해시·닉네임·메모가 들어 있으므로 저장소 밖에 두고 접근을 제한한다.
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

PREFIX = "crimefile-"
NAME_RE = re.compile(r"^crimefile-\d{8}T\d{6}Z(-\d+)?\.db$")
REQUIRED_TABLES = {"rooms", "players"}


def check_db(path: Path) -> None:
    """무결성·외래키·필수 테이블 검사. 문제가 있으면 RuntimeError (내용은 출력하지 않는다)."""
    if not path.is_file():
        raise RuntimeError("파일이 없습니다")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as c:
            if [r[0] for r in c.execute("PRAGMA integrity_check")] != ["ok"]:
                raise RuntimeError("integrity_check 실패")
            if c.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise RuntimeError("foreign_key_check 실패")
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    except sqlite3.DatabaseError as e:
        raise RuntimeError(f"SQLite 오류: {type(e).__name__}") from None
    if not REQUIRED_TABLES <= tables:
        raise RuntimeError("CRIME FILE DB 가 아닙니다 (필수 테이블 없음)")


def list_backups(out: Path) -> list[Path]:
    """이 도구가 만든 백업만, 오래된 것부터."""
    def key(p: Path):
        stem, _, n = p.stem[len(PREFIX):].partition("-")
        return stem, int(n or 0)
    return sorted((p for p in out.iterdir() if p.is_file() and NAME_RE.match(p.name)), key=key)


def backup(db: Path, out: Path, keep: int = 14, now: float | None = None) -> Path:
    if keep < 1:
        raise ValueError("keep 은 1 이상")
    if not db.is_file():
        raise RuntimeError("원본 DB 파일이 없습니다")
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    taken = [p for p in list_backups(out) if p.name.startswith(PREFIX + stamp)]
    final = out / (f"{PREFIX}{stamp}.db" if not taken else f"{PREFIX}{stamp}-{len(taken)}.db")
    # 타이머와 수동 실행이 겹쳐도 서로의 임시 파일을 건드리지 않게 프로세스마다 다른 이름
    tmp = out / f"{final.stem}.{os.getpid()}-{uuid.uuid4().hex[:8]}.partial"
    os.close(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        with closing(sqlite3.connect(str(db))) as src, closing(sqlite3.connect(str(tmp))) as dst:
            src.execute("PRAGMA busy_timeout = 10000")
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")  # 백업은 -wal 없이 파일 하나
        check_db(tmp)
        os.replace(tmp, final)
    finally:
        for suffix in ("", "-wal", "-shm", "-journal"):
            tmp.with_name(tmp.name + suffix).unlink(missing_ok=True)
    # 새 백업이 검사를 통과한 뒤에만 오래된 것을 지운다
    for old in list_backups(out)[:-keep]:
        old.unlink(missing_ok=True)
    return final


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="CRIME FILE SQLite 온라인 백업")
    ap.add_argument("--db", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--keep", type=int, default=14)
    a = ap.parse_args(argv)
    try:
        path = backup(a.db, a.out, a.keep)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as e:
        print(f"백업 실패: {e}", file=sys.stderr)
        return 1
    print(f"백업 완료: {path.name} ({path.stat().st_size} bytes), 보관 {len(list_backups(a.out))}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
