"""개발 중 만든 이전 버전 DB 를 현재 스키마로 맞춘다 (CREATE IF NOT EXISTS 가 못 하는 컬럼 추가).

정식 배포 전이므로 이전 버전 방의 데이터 보존은 보장하지 않는다. 컬럼 누락으로 서버가 죽지 않게만 한다.
SQL 은 모두 고정 문자열이다 (정적 검사: 동적 SQL 금지).
"""
import sqlite3


def apply(conn: sqlite3.Connection) -> None:
    rooms = {r[1] for r in conn.execute("PRAGMA table_info(rooms)")}
    if "paused_at" not in rooms:
        conn.execute("ALTER TABLE rooms ADD COLUMN paused_at INTEGER")
    if "pause_count" not in rooms:
        conn.execute("ALTER TABLE rooms ADD COLUMN pause_count INTEGER NOT NULL DEFAULT 0")
    if "briefing_snapshot" not in rooms:
        conn.execute("ALTER TABLE rooms ADD COLUMN briefing_snapshot TEXT")
    if "rules_snapshot" not in rooms:
        conn.execute("ALTER TABLE rooms ADD COLUMN rules_snapshot TEXT")
    players = {r[1] for r in conn.execute("PRAGMA table_info(players)")}
    if "recovery_used_hash" not in players:
        conn.execute("ALTER TABLE players ADD COLUMN recovery_used_hash TEXT")
    if "recovery_used_at" not in players:
        conn.execute("ALTER TABLE players ADD COLUMN recovery_used_at INTEGER")
