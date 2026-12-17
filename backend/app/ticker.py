"""백그라운드 진행 루프와 서버 시작 복구 (Game 에이전트 소유).

install_ticker(app): ctx.ensure_current 를 설치하고, 서버 시작 시 recover_rooms 를 실행하며,
settings.ticker_enabled 이면 앱 수명 동안 tick_all 을 settings.ticker_interval_ms 마다 스레드 풀에서 실행한다.
종료 시에는 진행 중인 tick 이 끝나기를 기다린 뒤 멈춘다. 전이 알림은 서비스가 커밋 후 ctx.notifier 로 보낸다.
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .services import game

log = logging.getLogger("crimefile")


def install_ticker(app: FastAPI) -> None:
    ctx = app.state.ctx
    ctx.ensure_current = lambda conn, room_id: game.ensure_current(conn, ctx, room_id)
    stats = game.recover_rooms(ctx)
    if any(stats.values()):
        log.info("recover rooms: %s", stats)
    app.state.recover_stats = stats
    if not ctx.settings.ticker_enabled:
        return

    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a):
        stop = asyncio.Event()
        task = asyncio.create_task(_run(ctx, stop))
        try:
            async with inner(a) as state:
                yield state
        finally:
            stop.set()
            await task

    app.router.lifespan_context = lifespan


async def _run(ctx, stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    interval = max(0.01, ctx.settings.ticker_interval_ms / 1000)
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
            return
        except asyncio.TimeoutError:
            pass
        try:
            await loop.run_in_executor(None, game.tick_all, ctx)
        except Exception as e:  # noqa: BLE001 - 루프는 죽지 않는다 (ID·본문 없이 종류만 기록)
            log.error("ticker error %s", type(e).__name__)
