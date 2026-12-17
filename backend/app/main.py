"""FastAPI 앱 팩토리. `create_app(settings)` 로 설정을 주입한다."""
import logging
from contextlib import asynccontextmanager, closing

from .db.connection import DatabaseBusy

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import logs
from .api import assets, board, game, investigation, public, puzzles, rooms
from .api.middleware import ApiGuardMiddleware
from .context import AppContext
from .realtime import install_realtime
from .scenario.loader import load_catalog
from .services.errors import ApiError
from .services.rooms import abort_orphan_rooms
from .settings import Settings
from .ticker import install_ticker

log = logging.getLogger("crimefile")


def _error(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


def create_app(settings: Settings | None = None, *, strict_catalog: bool = False) -> FastAPI:
    settings = settings or Settings.from_env()
    logs.configure(settings.log_level)
    catalog = load_catalog(settings.scenario_roots)
    if strict_catalog:
        if not catalog.ok:
            raise RuntimeError("운영 시나리오를 읽을 수 없습니다.")
        catalog.packages = [p for p in catalog.packages if p.scenario.episode != 0]
        if not catalog.packages:
            raise RuntimeError("운영 시나리오가 없습니다.")
    for p in catalog.packages:
        if not p.ok:
            log.warning("시나리오 로드 실패(제외됨): %s", p.directory.name)
    for a in catalog.announcements:
        if not a.ok:
            log.warning("제작 예정 카드 로드 실패(제외됨): %s", a.directory.name)
    ctx = AppContext(settings, catalog)
    try:
        return _assemble(ctx, settings, strict_catalog)
    except BaseException:
        ctx.close()
        raise


def _assemble(ctx, settings, strict_catalog):
    ctx.init_db()
    with closing(ctx.connect()) as conn:
        abort_orphan_rooms(conn, ctx, fail_on_missing=strict_catalog)

    app = FastAPI(title="CRIME FILE", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx
    app.add_middleware(ApiGuardMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins or [], allow_methods=["GET", "POST"],
                       allow_headers=["Authorization", "Content-Type"], allow_credentials=False)

    @app.exception_handler(DatabaseBusy)
    async def _unavailable(_: Request, exc: DatabaseBusy):
        return _error(503, "server_busy", "DB unavailable", {"Retry-After": "2", "Cache-Control": "no-store"})

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return _error(exc.status, exc.code, exc.message, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # 입력값(토큰·본문)을 응답에 되돌려주지 않는다
        return _error(422, "invalid_request", "요청 형식이 올바르지 않습니다.")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, "요청을 처리할 수 없습니다.")

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.error("unhandled %s", type(exc).__name__)  # 본문·토큰은 남기지 않는다
        return _error(500, "internal_error", "서버 오류가 발생했습니다.",
                      {"Cache-Control": "no-store", "Pragma": "no-cache"})

    app.include_router(public.router, prefix="/api")
    app.include_router(rooms.router, prefix="/api")
    for r in (game.router, investigation.router, puzzles.router, board.router, assets.router):
        app.include_router(r, prefix="/api")
    install_realtime(app)
    install_ticker(app)
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a):
        try:
            async with inner(a) as state:
                yield state
        finally:
            ctx.close()

    app.router.lifespan_context = lifespan
    return app
