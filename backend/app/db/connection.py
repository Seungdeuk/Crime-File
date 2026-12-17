"""SQLite 연결과 스키마 초기화."""
import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class DatabaseBusy(OSError):
    pass


def begin_write(conn, room_id=None, *, code=None):
    if isinstance(conn, sqlite3.Connection):
        conn.execute("BEGIN IMMEDIATE")
    else:
        conn.begin_write(room_id, code)


def is_busy(exc: BaseException) -> bool:
    """다른 연결이 잠금을 잡고 있어 실패한 일시적 오류인지 (잠시 후 같은 요청을 다시 보내면 된다)."""
    if isinstance(exc, DatabaseBusy):
        return True
    return isinstance(exc, sqlite3.OperationalError) and any(s in str(exc) for s in ("locked", "busy"))


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    """외래키 ON, Row 접근, (파일 DB 는) WAL 모드로 연결한다."""
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()
