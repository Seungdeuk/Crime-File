"""테스트마다 새로 만든 로컬 DB에서 PostgreSQL 제약, 방 잠금, 풀 복구를 검증한다."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from app.context import AppContext
from app.scenario.loader import Catalog
from app.services.rooms import write_tx
from app.settings import Settings
from tests.e2e.harness import SECRET

psycopg = pytest.importorskip("psycopg")

ROOM = """
    INSERT INTO rooms (id, code, scenario_id, scenario_hash, variant, created_at, updated_at)
    VALUES (%s, %s, 'synthetic', 'digest', %s, 1712345678901, 1712345678901)
"""
PLAYER = """
    INSERT INTO players (id, room_id, token_hash, nickname, seat_no, joined_at)
    VALUES (%s, %s, 'synthetic', %s, %s, 1712345678901)
"""


@pytest.fixture
def context(pg_url, request):
    settings = Settings(
        server_secret=SECRET, scenario_roots=[], db_path=":memory:", database_url=pg_url,
        pool_max_size=getattr(request, "param", 2), ticker_enabled=False,
    )
    with closing(AppContext(settings, Catalog())) as ctx:
        ctx.init_db()
        yield ctx


def test_server_and_vector_cosine(pg_url):
    # 합성 상수만 사용한다. 앱의 일반 초기화나 운영 계정에 확장 설치 권한을 요구하지 않는다.
    with psycopg.connect(pg_url) as db:
        assert db.info.server_version // 10000 == 17
        db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        version = db.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()
        assert version == ("0.8.7",)
        distances = db.execute("""
            SELECT '[1,0]'::vector <=> '[3,4]'::vector,
                   '[1,0]'::vector <=> '[0,1]'::vector,
                   '[1,0]'::vector <=> '[-1,0]'::vector
        """).fetchone()
        assert distances == pytest.approx((0.4, 1.0, 2.0))


def test_postgres_rejects_invalid_rows(context, pg_url):
    with psycopg.connect(pg_url, autocommit=True) as db:
        db.execute(ROOM, ("a", "TESTAA", 4))
        db.execute(PLAYER, ("p", "a", "참가자1", 1))
        with pytest.raises(psycopg.errors.UniqueViolation) as duplicate:
            db.execute(ROOM, ("a", "TESTBB", 4))
        # UNIQUE와 PRIMARY KEY의 오류 코드는 같으므로 실제 위반한 제약의 종류까지 본다.
        assert db.execute("""
            SELECT contype::text FROM pg_constraint
            WHERE conrelid = 'rooms'::regclass AND conname = %s
        """, (duplicate.value.diag.constraint_name,)).fetchone() == ("p",)
        with pytest.raises(psycopg.errors.UniqueViolation):
            db.execute(ROOM, ("b", "TESTAA", 4))
        with pytest.raises(psycopg.errors.UniqueViolation):
            db.execute(PLAYER, ("q", "a", "참가자2", 1))
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            db.execute(PLAYER, ("q", "missing", "참가자2", 2))
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(ROOM, ("b", "TESTBB", 7))
        assert db.execute("SELECT id FROM rooms").fetchall() == [("a",)]
        assert db.execute("SELECT id FROM players").fetchall() == [("p",)]


def test_second_room_commits_before_first_room_unlocks(context, pg_url):
    def write_second():
        with closing(context.connect()) as other, write_tx(other, context, room_id="b"):
            other.execute("UPDATE rooms SET version = version + 1 WHERE id = ?", ("b",))

    with psycopg.connect(pg_url, autocommit=True) as observer:
        observer.execute(ROOM, ("a", "TESTAA", 4))
        observer.execute(ROOM, ("b", "TESTBB", 4))
        versions = "SELECT id, version FROM rooms ORDER BY id"
        with ThreadPoolExecutor(max_workers=1) as executor, closing(context.connect()) as first:
            with write_tx(first, context, room_id="a"):
                first.execute("UPDATE rooms SET version = version + 1 WHERE id = ?", ("a",))
                executor.submit(write_second).result(timeout=10)
                # 첫 방은 미커밋 상태다. 별도 세션에서 두 번째 방의 커밋만 보여야 한다.
                assert observer.execute(versions).fetchall() == [("a", 0), ("b", 1)]
        assert observer.execute(versions).fetchall() == [("a", 1), ("b", 1)]


@pytest.mark.parametrize("context", [1], indirect=True)
def test_pool_replaces_disconnected_idle_session(context, pg_url):
    with closing(context.connect()) as conn:
        pid = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
    with psycopg.connect(pg_url, autocommit=True) as observer:
        observer.execute(ROOM, ("a", "TESTAA", 4))
        # 이 테스트의 단일 연결 풀로 방금 돌려준 유휴 세션 하나만 대상으로 삼는다.
        stopped = observer.execute("""
            SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity
            WHERE pid = %s AND datname = current_database() AND usename = current_user
              AND state = 'idle' AND backend_type = 'client backend'
        """, (pid,)).fetchone()
        assert stopped == (True,)
        with closing(context.connect()) as fresh, write_tx(fresh, context, room_id="a"):
            assert fresh.execute("SELECT pg_backend_pid()").fetchone()[0] != pid
            fresh.execute("UPDATE rooms SET version = version + 1 WHERE id = ?", ("a",))
        assert observer.execute("SELECT version FROM rooms WHERE id = 'a'").fetchone() == (1,)
