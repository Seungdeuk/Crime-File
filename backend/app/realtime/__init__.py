"""실시간 계층. `install_realtime(app)` 이 Hub 를 ctx.notifier 로 설치하고 WS 라우트를 등록한다."""
from fastapi import FastAPI

from ..api import ws
from .hub import Hub


def install_realtime(app: FastAPI) -> Hub:
    ctx = app.state.ctx
    hub = Hub(ctx)
    ctx.notifier = hub  # notify / revoke / presence (AppContext.presence 가 notifier.presence 를 호출)
    app.state.hub = hub
    app.include_router(ws.router, prefix="/api")
    return hub


__all__ = ["Hub", "install_realtime"]
