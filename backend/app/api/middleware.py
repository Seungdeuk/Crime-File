"""ASGI 미들웨어: 요청 본문 크기 제한(413)과 민감 응답 캐시 금지 헤더.

- 본문: `/api` 의 POST/PUT/PATCH 는 `max_body` 바이트(기본 16 KiB)를 넘으면 본문을 더 읽지 않고 413.
  Content-Length 가 이미 크면 즉시, 청크 전송이면 읽는 도중 한도를 넘는 순간 중단한다.
- 경로: 제어 문자(개행 등)가 든 `/api` 경로는 라우팅 전에 404 (라우터 정규식 `$` 가 끝 개행을 무시하는 별칭 차단).
- 예외: `/api` 의 처리되지 않은 예외는 여기서 끝낸다(다시 던지면 uvicorn 이 메시지까지 traceback 을 기록한다).
  DB 잠금은 503 `server_busy` + Retry-After, 그 밖은 500 `internal_error`. 로그에는 종류와 위치만 남긴다.
- 캐시: 공개 GET(`/api/health`, `/api/config`, `/api/scenarios`, `/api/scenarios/{id}`, `/api/scenarios/{id}/poster`)을 제외한 모든 `/api` 응답에
  `Cache-Control: no-store`, `Pragma: no-cache` 를 붙인다 (토큰·복구 코드·역할 카드 포함).
"""
import json
import logging

from ..db.connection import is_busy
from ..logs import where

log = logging.getLogger("crimefile")

MAX_BODY = 16 * 1024
PUBLIC_GET = {"/api/health", "/api/config", "/api/scenarios"}


def _public_get(method: str, path: str) -> bool:
    if method not in ("GET", "HEAD"):
        return False
    return path in PUBLIC_GET or (path.startswith("/api/scenarios/") and path.count("/") <= 4)


class _TooLarge(Exception):
    pass


class ApiGuardMiddleware:
    def __init__(self, app, max_body: int = MAX_BODY) -> None:
        self.app = app
        self.max_body = max_body

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api"):
            return await self.app(scope, receive, send)
        # API는 HEAD를 제공하지 않는다. 자동 GET 매핑보다 먼저 동일하게 차단한다.
        if scope["method"] == "HEAD":
            await send({"type": "http.response.start", "status": 405, "headers": [
                (b"cache-control", b"no-store"), (b"pragma", b"no-cache"),
                (b"x-content-type-options", b"nosniff"), (b"content-length", b"0"),
            ]})
            return await send({"type": "http.response.body", "body": b""})
        started = False

        async def tracked(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self._guard(scope, receive, tracked)
        except Exception as exc:  # noqa: BLE001
            busy = is_busy(exc)
            log.log(logging.WARNING if busy else logging.ERROR, "unhandled %s at %s", type(exc).__name__, where(exc))
            if started:
                return  # 이미 응답을 시작했다: 덧붙일 수 없다 (서버가 연결을 닫는다)
            status, code, message = ((503, "server_busy", "서버가 잠시 바쁩니다. 다시 시도하세요.") if busy
                                     else (500, "internal_error", "서버 오류가 발생했습니다."))
            body = json.dumps({"error": {"code": code, "message": message}}, ensure_ascii=False, separators=(",", ":")).encode()
            headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                       (b"x-content-type-options", b"nosniff"), (b"cache-control", b"no-store"), (b"pragma", b"no-cache")]
            if busy:
                headers.append((b"retry-after", b"1"))
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": body})

    async def _guard(self, scope, receive, send):
        method = scope["method"]
        path = scope["path"]
        if any(ord(c) < 0x20 or ord(c) == 0x7F for c in path):
            # Starlette 라우트 정규식의 `$` 는 끝의 개행을 무시해 `/assets/victim%0a` 가 `/assets/victim` 으로 풀린다 → 제어 문자가 든 경로는 라우팅 전에 404.
            body = json.dumps({"error": {"code": "not_found", "message": "찾을 수 없습니다."}}, ensure_ascii=False, separators=(",", ":")).encode()
            await send({"type": "http.response.start", "status": 404, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                (b"x-content-type-options", b"nosniff"), (b"cache-control", b"no-store"), (b"pragma", b"no-cache")]})
            return await send({"type": "http.response.body", "body": body})
        started = False
        cacheable = _public_get(method, path)

        exceeded = False
        swapped = False

        async def send_wrapped(message):
            nonlocal started, swapped
            if exceeded and not swapped:
                # 앱이 (본문 파싱 오류 등으로) 다른 응답을 만들었어도 413 으로 바꾼다
                if message["type"] == "http.response.start":
                    started = True
                    return
                if message["type"] == "http.response.body":
                    swapped = True
                    return await too_large_raw()
            if swapped:
                return
            if message["type"] == "http.response.start":
                started = True
                headers = [(k, v) for k, v in message.get("headers", [])]
                if not any(k.lower() == b"x-content-type-options" for k, _ in headers):
                    headers.append((b"x-content-type-options", b"nosniff"))
                message = {**message, "headers": headers}
                if not cacheable:
                    names = {k.lower() for k, _ in headers}
                    if b"cache-control" not in names:
                        headers.append((b"cache-control", b"no-store"))
                    if b"pragma" not in names:
                        headers.append((b"pragma", b"no-cache"))
                    message = {**message, "headers": headers}
            await send(message)

        async def too_large_raw():
            await too_large(force=True)

        async def too_large(force=False):
            body = json.dumps({"error": {"code": "payload_too_large", "message": "요청 본문이 너무 큽니다."}}).encode()
            out = send if force else send_wrapped
            await out({"type": "http.response.start", "status": 413, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"), (b"pragma", b"no-cache"), (b"connection", b"close")]})
            await out({"type": "http.response.body", "body": body})

        if method in ("POST", "PUT", "PATCH"):
            for k, v in scope["headers"]:
                if k == b"content-length":
                    try:
                        if int(v) > self.max_body:
                            return await too_large()
                    except ValueError:
                        pass
            total = 0

            async def receive_limited():
                nonlocal total, exceeded
                msg = await receive()
                if msg["type"] == "http.request":
                    total += len(msg.get("body", b""))
                    if total > self.max_body:
                        exceeded = True
                        raise _TooLarge()
                return msg

            try:
                return await self.app(scope, receive_limited, send_wrapped)
            except _TooLarge:
                if not started:
                    return await too_large()
                raise
        return await self.app(scope, receive, send_wrapped)
