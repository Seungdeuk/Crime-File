"""PostgreSQL 17 연결 경계. CRUD는 기존 매개변수 바인딩과 행 접근 규약을 쓴다."""
import hashlib
import logging
from pathlib import Path

import psycopg
from psycopg.pq import TransactionStatus
from psycopg_pool import ConnectionPool

from .connection import DatabaseBusy

DDL = Path(__file__).with_name("postgres_v1.sql")
# 풀 재접속 경고는 호스트 등 연결 세부 정보를 포함할 수 있다.
logging.getLogger("psycopg.pool").setLevel(logging.ERROR)


def validate_url(url):
    try:
        if not url.startswith(("postgresql://", "postgres://")):
            raise ValueError
        params = psycopg.conninfo.conninfo_to_dict(url)
        host = params.get("host")
        if not host or "hostaddr" in params or "service" in params or "," in host:
            raise ValueError
        if host not in ("127.0.0.1", "::1", "localhost", "db"):
            if params.get("sslmode") not in ("verify-full", "require", "verify-ca"):
                raise ValueError
    except (ValueError, psycopg.Error):
        raise RuntimeError("DATABASE_URL 형식 또는 TLS 설정 오류") from None


def ensure_schema(pg, auto_init=True):
    """호출자가 트랜잭션을 소유한다. 기존 버전 불일치나 부분 초기화 시 중단한다."""
    pg.execute("SET LOCAL search_path = public")
    pg.execute("SET LOCAL lock_timeout = '10s'")
    pg.execute("SELECT pg_advisory_xact_lock(728194015)")
    ddl = DDL.read_text(encoding="utf-8")
    digest = hashlib.sha256(ddl.encode()).hexdigest()
    if pg.execute("SELECT to_regclass('public.crimefile_schema')").fetchone()[0] is None:
        if not auto_init:
            raise RuntimeError("PostgreSQL 스키마를 먼저 준비하세요.")
        pg.execute(query=ddl, prepare=False)
        pg.execute("CREATE TABLE public.crimefile_schema (version integer PRIMARY KEY, digest text NOT NULL)")
        pg.execute("INSERT INTO public.crimefile_schema VALUES (1, %s)", (digest,))
    if pg.execute("SELECT version, digest FROM public.crimefile_schema").fetchall() != [(1, digest)]:
        raise RuntimeError("PostgreSQL 스키마 버전 불일치")


def initialize(url, auto_init=True):
    validate_url(url)
    try:
        with psycopg.connect(url, connect_timeout=12, prepare_threshold=None) as pg:
            ensure_schema(pg, auto_init)
    except psycopg.Error:
        raise RuntimeError("PostgreSQL 연결 또는 스키마 준비 실패") from None


def make_pool(url, auto_init, max_size=6):
    initialize(url, auto_init)
    return ConnectionPool(
        url, min_size=0, max_size=max_size, timeout=15, max_idle=60, reconnect_timeout=30,
        check=ConnectionPool.check_connection, open=True,
        kwargs={"autocommit": True, "prepare_threshold": None, "connect_timeout": 12},
    )


def _rows(cursor):
    if cursor.description is None:
        return tuple
    names = tuple(c.name for c in cursor.description)

    class Row(tuple):
        __slots__ = ()

        def keys(self):
            return names

        def __getitem__(self, key):
            return super().__getitem__(names.index(key) if isinstance(key, str) else key)

    return Row


class Connection:
    """풀에서 요청별로 빌린 연결. 쓰기 중 단절되면 자동 재실행하지 않는다."""

    def __init__(self, pool):
        self.pool = pool
        try:
            self.pg = pool.getconn()
        except psycopg.Error:
            raise DatabaseBusy() from None

    @property
    def in_transaction(self):
        return self.pg.info.transaction_status in (TransactionStatus.INTRANS, TransactionStatus.INERROR)

    def execute(self, query, params=()):
        try:
            # 서비스의 정적 SQL에서 ?는 값 자리에서만 사용한다.
            cur = self.pg.cursor(row_factory=_rows)
            return cur.execute(query=query.replace("?", "%s"), params=params or None)
        except (psycopg.OperationalError, psycopg.InterfaceError):
            raise DatabaseBusy() from None
        except psycopg.Error:
            # 원본 오류의 DETAIL에는 행 데이터가 포함될 수 있다.
            raise RuntimeError("PostgreSQL 명령 처리 실패") from None

    def begin_write(self, room_id, code):
        self.execute("BEGIN")
        try:
            self.execute("SET LOCAL lock_timeout = '5s'")
            if room_id is None and code is None:
                # 방 생성(전체 상한과 정리) 및 시작 복구만 전체 쓰기와 상호 배제한다.
                self.execute("SELECT pg_advisory_xact_lock(728194015)")
                return
            self.execute("SELECT pg_advisory_xact_lock_shared(728194015)")
            if room_id is not None:
                self.execute("SELECT id FROM rooms WHERE id = ? FOR UPDATE", (room_id,))
            else:
                self.execute("SELECT id FROM rooms WHERE code = ? FOR UPDATE", (code,))
        except BaseException:
            if self.in_transaction:
                self.execute("ROLLBACK")
            raise

    def close(self):
        if self.pg is not None:
            pg, self.pg = self.pg, None
            self.pool.putconn(pg)
