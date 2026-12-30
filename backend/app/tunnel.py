"""단일 포트 터널 전용 앱. 루프백에서 uvicorn --factory --no-proxy-headers 로 실행한다."""
import os
import re
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, HTTPException, Request
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import FileResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from .main import create_app as create_game
from .settings import Settings

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_ROOM = re.compile(r"r/[A-Za-z0-9]{4,12}/?")
# 공개 배너와 표지만 허용한다. 비공개 이미지는 기존 권한 경로를 거친다.
_ASSET = re.compile(
    r"assets/(?:[A-Za-z0-9_][A-Za-z0-9_.-]*-[A-Za-z0-9_-]{8}\.(?:js|css|woff2?)"
    r"|(?:case-desk|clinic-door)-[A-Za-z0-9_-]{8}\.webp)"
)
_LICENSE = re.compile(r"licenses/(?:BlackHanSans|D2Coding|GowunBatang|NotoSerifKR|Pretendard)-OFL\.txt")


def _origin(raw: str) -> str:
    """CSP와 리디렉션에 쓸 고정 HTTPS 원점만 허용한다."""
    try:
        url = urlsplit(raw)
        host = url.hostname or ""
        port = url.port
    except ValueError:
        raise RuntimeError("PUBLIC_BASE_URL 오류") from None
    authority = host if port is None else f"{host}:{port}"
    if (not raw.isascii() or len(host) > 253 or port == 0 or
            not all(_LABEL.fullmatch(label) for label in host.split(".")) or
            raw.lower() not in (f"https://{authority}", f"https://{authority}/")):
        raise RuntimeError("PUBLIC_BASE_URL은 경로가 없는 HTTPS 주소여야 합니다.")
    return "https://" + (host if port == 443 else authority)


def _forwarded(headers: Headers, trust: bool) -> list[tuple[bytes, bytes]]:
    # 기존 REST·WS 제한기는 XFF를 읽는다. 외부에서 전달된 체인을 전부 버린다.
    clean = [(k, v) for k, v in headers.raw if k.lower() not in
             (b"x-forwarded-for", b"cf-connecting-ip", b"forwarded", b"x-real-ip")]
    values = headers.getlist("cf-connecting-ip")
    if trust and len(values) == 1 and "%" not in values[0]:
        try:
            addr = ip_address(values[0])
        except ValueError:
            pass  # 누락·중복·형식 오류는 소켓 상대 주소를 쓴다.
        else:
            clean.append((b"x-forwarded-for", str(addr).encode("ascii")))
    return clean


class _TunnelGuard:
    def __init__(self, app: ASGIApp, origin: str, trust: bool):
        self.app, self.origin, self.trust = app, origin, trust
        self.host = urlsplit(origin).netloc
        self.policy = {
            "Content-Security-Policy": (
                f"default-src 'self'; img-src 'self' blob:; media-src blob:; connect-src 'self' wss://{self.host}; "
                "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'"
            ),
            "Strict-Transport-Security": "max-age=31536000",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Cache-Control": "private, no-store",
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        ws = scope["type"] == "websocket"
        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        origins = headers.getlist("origin")
        proto = headers.getlist("x-forwarded-proto")
        allowed = (len(hosts) == 1 and hosts[0].lower() == self.host
                   and (origins == [self.origin] or (not ws and not origins)))

        async def secure(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(self.policy)
            await send(message)

        if not allowed or proto not in ([], ["https"]):
            if ws:
                return await send({"type": "websocket.close", "code": 1008})
            if allowed and proto == ["http"] and scope["method"] in ("GET", "HEAD"):
                # 목적지는 반드시 설정된 호스트다. 쿼리·인증 정보를 재전송하지 않는다.
                target = self.origin + "/" + quote(scope["path"].lstrip("/"), safe="/")
                return await RedirectResponse(target, status_code=308)(scope, receive, secure)
            return await Response(status_code=403)(scope, receive, secure)
        scope = {**scope, "scheme": "wss" if ws else "https", "headers": _forwarded(headers, self.trust)}
        await self.app(scope, receive, secure)


def _regular(root: Path, relative: str) -> bool:
    path = root / relative
    try:
        return path.resolve(strict=True) == path and path.is_file()
    except (OSError, RuntimeError):
        return False


def create_app(*, cloud_run: bool = False) -> FastAPI:
    """기존 게임 서버에 공개용 빌드 파일과 터널 경계만 추가한다."""
    origin = _origin(os.environ.get("PUBLIC_BASE_URL", ""))
    db_key = "DATABASE_URL" if cloud_run else "DB_PATH"
    if not cloud_run and ("DATABASE_URL" in os.environ or "DIRECT_DATABASE_URL" in os.environ):
        raise RuntimeError("SQLite 전용 터널에서는 PostgreSQL 설정을 사용할 수 없습니다.")
    for name in ("CRIMEFILE_DIST", "SCENARIO_DIR", db_key, "SERVER_SECRET"):
        if not os.environ.get(name, "").strip():
            raise RuntimeError(f"터널 실행에는 {name} 설정이 필요합니다.")
    dist = Path(os.environ["CRIMEFILE_DIST"]).resolve()
    assets = dist / "assets"
    if not _regular(dist, "index.html") or not assets.is_dir() or assets.resolve() != assets:
        raise RuntimeError("CRIMEFILE_DIST에 Vite 빌드가 없습니다.")
    settings = Settings.from_env()
    settings.public_base_url = origin
    settings.cors_origins = [origin]
    settings.show_dev_episodes = False
    trust = not cloud_run and settings.trusted_proxy and os.environ.get("TRUSTED_PROXY_HOPS") == "1"
    settings.trusted_proxy = trust
    app = create_game(settings, strict_catalog=cloud_run)
    app.add_middleware(_TunnelGuard, origin=origin, trust=trust)
    app.router.redirect_slashes = False

    # 목록 필터만으로는 ID 직접 조회, 포스터 접근, 방 생성이 가능하다.
    catalog = app.state.ctx.catalog
    catalog.packages = [p for p in catalog.packages if p.ok and p.scenario.episode != 0]
    catalog.announcements = [a for a in catalog.announcements if a.ok and a.announcement.episode != 0]
    episodes = {p.scenario.id for p in catalog.packages} | {a.announcement.id for a in catalog.announcements}

    def frontend(request: Request) -> FileResponse:
        path = request.scope["path"][1:]
        if not path or _ROOM.fullmatch(path) or (
            path.startswith("episodes/") and path.removeprefix("episodes/").removesuffix("/") in episodes
        ):
            path = "index.html"
        elif path != "favicon.svg" and not _ASSET.fullmatch(path) and not _LICENSE.fullmatch(path):
            raise HTTPException(404)
        if not _regular(dist, path):
            raise HTTPException(404)
        # 최소 Linux 이미지에는 WebP의 MIME 매핑이 없을 수 있다.
        media_type = "image/webp" if path.endswith(".webp") else None
        return FileResponse(dist / path, media_type=media_type)

    for route in ("/", "/r/{code}", "/r/{code}/", "/episodes/{id}", "/episodes/{id}/",
                  "/favicon.svg", "/assets/{file}", "/licenses/{file}"):
        app.add_api_route(route, frontend, methods=["GET", "HEAD"], include_in_schema=False)
    return app
