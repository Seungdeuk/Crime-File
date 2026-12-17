"""서버 설정과 시계. `create_app(settings)` 로 주입하므로 테스트는 환경변수에 의존하지 않는다."""
import logging
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Protocol

from .config import REPO_ROOT, scenario_roots

log = logging.getLogger("crimefile")

DEFAULT_PUBLIC_BASE_URL = "http://localhost:5173"
DEFAULT_DB_PATH = REPO_ROOT / "backend" / "data" / "crimefile.db"


class Clock(Protocol):
    def now_ms(self) -> int: ...


class SystemClock:
    def now_ms(self) -> int:
        return int(time.time() * 1000)


class ManualClock:
    """테스트용 시계. `advance(ms)` 로만 흐른다."""

    def __init__(self, start_ms: int = 1_700_000_000_000) -> None:
        self._now = start_ms

    def now_ms(self) -> int:
        return self._now

    def advance(self, ms: int) -> None:
        self._now += ms


@dataclass
class Settings:
    server_secret: bytes = field(repr=False)
    database_url: str | None = field(default=None, repr=False, kw_only=True)
    pool_max_size: int = field(default=6, kw_only=True)
    db_auto_init: bool = field(default=True, kw_only=True)
    public_base_url: str = DEFAULT_PUBLIC_BASE_URL
    db_path: str = str(DEFAULT_DB_PATH)
    scenario_roots: list[Path] = field(default_factory=scenario_roots)
    trusted_proxy: bool = False
    trusted_proxy_hops: int = 1  # X-Forwarded-For 오른쪽에서 몇 번째 값을 클라이언트로 볼지 (프록시 단수). 1 = 가장 오른쪽
    host_grace_sec: int = 60
    cors_origins: list[str] | None = None  # None 이면 [public_base_url]
    clock: Clock = field(default_factory=SystemClock)
    create_limit: int = 60  # IP 당 방 생성 횟수 / 10분 (통합 테스트가 한 IP 에서 30개 방을 만든다)
    max_lobbies_per_ip: int = 50  # IP 하나가 동시에 열어 둘 수 있는 LOBBY 방 수
    max_lobby_rooms: int = 500  # 동시에 열려 있는 LOBBY 방 상한
    # ── Phase 3 진행 ──
    pause_max_sec: int = 300  # 일시정지 1회 최대 시간 (넘으면 자동 재개 → 방장이 없어도 게임이 멈추지 않는다)
    max_pauses: int = 3  # 게임당 일시정지 횟수
    restart_grace_sec: int = 30  # 서버 재시작 직후 진행 중 방의 타이머를 최소 이만큼으로 늘린다
    ticker_enabled: bool = True  # 백그라운드 진행 루프 (테스트는 끄고 game.tick 을 직접 호출)
    ticker_interval_ms: int = 1000
    log_level: str = "INFO"  # 앱 로거(crimefile) 레벨. 환경변수 LOG_LEVEL (app/logs.py)
    show_dev_episodes: bool = False  # 목록에 개발용(episode 0)을 보일지. 환경변수 SHOW_DEV_EPISODES=1 (상세·방 생성은 항상 id 로 가능)
    # ── Phase 4 ──
    game_write_limit_per_min: int = 90  # 플레이어(토큰) 1명당 게임 쓰기(조사·공개·동의·투표·일시정지) 분당 상한. IP 단위가 아니다

    def __post_init__(self) -> None:
        self.public_base_url = self.public_base_url.rstrip("/")
        if self.cors_origins is None:
            self.cors_origins = [self.public_base_url]

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        dev = env.get("CRIMEFILE_DEV", "") == "1"
        raw_secret = env.get("SERVER_SECRET", "")
        if raw_secret:
            if len(raw_secret) < 32:
                raise RuntimeError("SERVER_SECRET 은 32자 이상이어야 합니다 (예: python -c \"import secrets;print(secrets.token_urlsafe(48))\").")
            secret = raw_secret.encode("utf-8")
        elif dev:
            secret = secrets.token_bytes(32)
            log.warning("SERVER_SECRET 이 없어 개발용 임시 키를 사용합니다 (재시작하면 기존 토큰이 무효가 됩니다).")
        else:
            raise RuntimeError("SERVER_SECRET 환경변수가 필요합니다 (개발 시에는 CRIMEFILE_DEV=1).")
        base = env.get("PUBLIC_BASE_URL", "").strip() or DEFAULT_PUBLIC_BASE_URL
        cors_raw = env.get("CORS_ORIGINS", "").strip()
        cors = [o.strip().rstrip("/") for o in cors_raw.split(",") if o.strip()] if cors_raw else None
        return cls(
            server_secret=secret,
            pool_max_size=max(1, min(16, int(env.get("DB_POOL_MAX", "6")))),
            database_url=env.get("DATABASE_URL"),
            db_auto_init=env.get("DB_AUTO_INIT", "1") == "1",
            public_base_url=base,
            db_path=env.get("DB_PATH", "").strip() or str(DEFAULT_DB_PATH),
            scenario_roots=scenario_roots(env),
            trusted_proxy=env.get("TRUSTED_PROXY", "0") == "1",
            trusted_proxy_hops=max(1, int(env.get("TRUSTED_PROXY_HOPS", "1") or 1)),
            host_grace_sec=int(env.get("HOST_GRACE_SEC", "60") or 60),
            cors_origins=cors,
            log_level=env.get("LOG_LEVEL", "").strip() or "INFO",
            show_dev_episodes=env.get("SHOW_DEV_EPISODES", "") == "1",
            pause_max_sec=max(1, int(env.get("PAUSE_MAX_SEC", "300") or 300)),
            restart_grace_sec=max(0, int(env.get("RESTART_GRACE_SEC", "30") or 30)),
            ticker_interval_ms=max(10, int(env.get("TICKER_INTERVAL_MS", "1000") or 1000)),
            game_write_limit_per_min=max(1, int(env.get("GAME_WRITE_LIMIT_PER_MIN", "90") or 90)),
        )
