"""앱 전역 컨텍스트: 시나리오 카탈로그(1회 로드), DB 연결 팩토리, 알림, 시계, 스로틀."""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .db import migrate
from .db.connection import SCHEMA_PATH
from .scenario.loader import Catalog
from .security.throttle import Throttle
from .services.limits import SlidingLimiter
from .settings import Clock, Settings

_MEM_URI = "file:crimefile_mem_{n}?mode=memory&cache=shared"
_mem_counter = 0


class NullNotifier:
    """실시간 계층이 없을 때의 기본값. Realtime 이 실제 Hub 로 교체한다."""

    def notify(self, room_id: str) -> None:
        pass

    def revoke(self, player_id: str) -> None:
        pass

    def presence(self, room_id: str) -> set[str]:
        return set()


class AppContext:
    def __init__(self, settings: Settings, catalog: Catalog) -> None:
        global _mem_counter
        self.settings = settings
        self.catalog = catalog
        self.notifier = NullNotifier()
        # 진행 시각이 지난 방을 따라잡는다 (읽기·행동 직전에 호출). Game 에이전트가 services.game.ensure_current 로 교체한다.
        self.ensure_current = lambda conn, room_id: None
        self.busy_timeout_ms = 5000  # 잠긴 DB 를 기다리는 시간 (테스트가 줄인다)
        self._write_lock = threading.Lock()
        self.clock: Clock = settings.clock
        self.throttle = Throttle(self.clock.now_ms)
        self.last_purge_ms = 0
        self.lobby_owners: dict[str, set[str]] = {}  # ip -> 이 프로세스에서 만든 방 id (로비 점유 상한용)
        self.create_limiter = SlidingLimiter(self.clock.now_ms, settings.create_limit, 10 * 60 * 1000)
        # 게임 쓰기 제한: 키 = player_id (IP 가 아님 → 같은 공인 IP 의 여러 플레이어가 서로 영향을 주지 않는다)
        self.game_limiter = SlidingLimiter(self.clock.now_ms, settings.game_write_limit_per_min, 60_000)
        # 퍼즐 정답 제출: 키 = player_id|puzzle_id (맞히기 시도를 늦춘다)
        self.puzzle_limiter = SlidingLimiter(self.clock.now_ms, 5, 60_000)
        self._keeper: sqlite3.Connection | None = None
        self._mem_uri: str | None = None
        self._pool = None
        if settings.database_url is not None:
            from .db.postgres import make_pool
            self._pool = make_pool(settings.database_url, settings.db_auto_init, settings.pool_max_size)
        elif settings.db_path == ":memory:":
            _mem_counter += 1
            self._mem_uri = _MEM_URI.format(n=_mem_counter)
            self._keeper = self._open()  # 마지막 연결이 닫혀도 메모리 DB 가 유지되도록
        else:
            Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)

    def _open(self) -> sqlite3.Connection:
        if self._pool is not None:
            from .db.postgres import Connection
            return Connection(self._pool)
        if self._mem_uri:
            conn = sqlite3.connect(self._mem_uri, uri=True, check_same_thread=False, isolation_level=None,
                                   timeout=self.busy_timeout_ms / 1000)  # timeout = SQLite busy_timeout
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            return conn
        conn = sqlite3.connect(self.settings.db_path, check_same_thread=False, isolation_level=None,
                               timeout=self.busy_timeout_ms / 1000)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def connect(self) -> sqlite3.Connection:
        """새 연결(autocommit 모드). 변경은 서비스 계층이 BEGIN IMMEDIATE 로 감싼다. 호출자가 닫는다."""
        return self._open()

    @contextmanager
    def writer(self):
        """이 프로세스의 쓰기 트랜잭션을 한 줄로 세운다 (BEGIN IMMEDIATE ~ COMMIT 동안 잡는다).

        SQLite 의 busy 대기는 잠들었다 다시 시도하는 방식이라, 쓰기가 몰리면 잠금이 비어 있어도 일부 요청이 계속 밀려
        시간 초과가 난다. 잠금이 풀리는 즉시 다음 쓰기가 깨어나게 한다 (단일 프로세스 전제). 다른 프로세스(백업 등)의
        잠금은 여전히 SQLite 가 기다린다. 기다려도 못 잡으면 SQLite 와 같은 오류(→ 503 server_busy).
        """
        if self._pool is not None:
            yield
            return
        if not self._write_lock.acquire(timeout=self.busy_timeout_ms / 1000):
            raise sqlite3.OperationalError("database is locked")
        try:
            yield
        finally:
            self._write_lock.release()

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()

    def init_db(self) -> None:
        if self._pool is not None:
            return
        conn = self._open()
        try:
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            migrate.apply(conn)
        finally:
            conn.close()

    def presence(self, room_id: str) -> set[str]:
        return set(self.notifier.presence(room_id))
