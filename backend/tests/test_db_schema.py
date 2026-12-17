import sqlite3

import pytest

from app.db.connection import connect, init_db


@pytest.fixture
def db():
    c = connect()
    init_db(c)
    return c


def tables(c):
    return {r["name"] for r in c.execute("select name from sqlite_master where type='table'")}


def test_tables_exist(db):
    assert {"rooms", "players", "investigations", "shared_evidence", "votes", "idempotency", "events"} <= tables(db)
    assert "recovery_codes" not in tables(db)  # 방장 발급 코드 테이블 없음 (§15.4)


def test_personal_recovery_columns(db):
    cols = {r["name"] for r in db.execute("pragma table_info(players)")}
    assert {"token_version", "recovery_code_hash", "recovery_expires_at"} <= cols
    # 실패 횟수 잠금은 DB 가 아니라 좌석·IP 별 메모리 스로틀로 처리한다 (방 코드만 아는 외부인이 잠글 수 없도록)
    assert not ({"recovery_fail_count", "recovery_locked_until"} & cols)
    assert "recovery_code" not in cols  # 평문 저장 금지


def test_init_is_idempotent(db):
    init_db(db)


def test_foreign_keys_enforced(db):
    assert db.execute("pragma foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute("insert into players(id, room_id, token_hash, nickname, seat_no, joined_at) values ('p','nope','h','n',1,0)")
