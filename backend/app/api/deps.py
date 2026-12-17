"""라우트 공통: 컨텍스트·인증 의존성, 클라이언트 IP, 요청 본문 모델."""
import uuid
from contextlib import closing, contextmanager
from typing import Annotated

from fastapi import Depends, Header, Request
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, field_validator

from ..auth import AuthedPlayer, authenticate, bearer_token, normalize_code
from ..context import AppContext
from ..services.errors import ApiError, unauthorized


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


Ctx = Annotated[AppContext, Depends(get_ctx)]


def _proxy_hops(ctx: AppContext) -> int:
    # settings.trusted_proxy_hops 는 Lead 가 추가할 필드다. 없으면 1 (프록시 1단: 가장 오른쪽 값).
    n = getattr(ctx.settings, "trusted_proxy_hops", 1)
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else 1


def client_ip(request: Request, ctx: AppContext) -> str:
    """제한(throttle) 키로 쓰는 클라이언트 IP.

    TRUSTED_PROXY=0: 소켓 상대 주소만 쓴다 (X-Forwarded-For 는 무시).
    TRUSTED_PROXY=1: 신뢰하는 프록시 `hops` 단이 **덧붙인** 값만 믿는다. 오른쪽에서 `hops` 번째 값이 클라이언트 주소다
    (프록시 1단이면 가장 오른쪽 값, 클라이언트가 앞쪽에 넣은 값은 모두 무시). 값이 `hops` 개보다 적으면 설정 오류이므로
    위조 가능한 값을 믿지 않고 소켓 상대 주소(= 프록시)로 되돌아간다. 프록시는 XFF 를 덧붙이거나 덮어써야 한다.
    """
    if ctx.settings.trusted_proxy:
        parts = request.headers.get("x-forwarded-for", "").split(",")
        hops = _proxy_hops(ctx)
        if len(parts) >= hops:
            val = parts[-hops].strip()
            if val:
                return val[:64]
    return request.client.host if request.client else "unknown"


def get_authed(code: str, ctx: Ctx, authorization: Annotated[str | None, Header()] = None) -> AuthedPlayer:
    token = bearer_token(authorization)
    if token is None:
        raise unauthorized()
    with closing(ctx.connect()) as conn:
        who = authenticate(conn, code, token)
    if who is None:
        raise unauthorized()
    return who


Authed = Annotated[AuthedPlayer, Depends(get_authed)]


def _is_replay(ctx: AppContext, who: AuthedPlayer, request_id: str, fp: str) -> bool:
    """이미 처리된 (player_id, requestId) 이고 **요청 지문이 같을 때만** 재전송이다. 지문이 다르면 재전송이 아니다(한도에 센다)."""
    with closing(ctx.connect()) as conn:
        row = conn.execute("SELECT fingerprint FROM idempotency WHERE scope = ? AND request_id = ?",
                           (who.player_id, request_id)).fetchone()
    return row is not None and row[0] == fp


@contextmanager
def game_write_guard(ctx: AppContext, who: AuthedPlayer, request_id: str, fp: str):
    """게임 쓰기 API 의 플레이어별 속도 제한 (분당 `settings.game_write_limit_per_min`, 키 = player_id).

    - 한도를 넘었으면 서비스를 호출하기 전에 429 + Retry-After (`rate_limited`, 기존 오류 JSON).
    - 새 requestId 의 요청은 결과(성공·오류 모두)와 상관없이 1회로 센다 → 잘못된 요청·무의미한 토글을 새 requestId 로 연타해도 제한된다.
    - 이미 처리된 requestId 의 **동일 요청**(지문 일치) 멱등 재전송은 소모하지 않고 한도 초과 중에도 막지 않는다. 근거: 상태를 바꾸지
      않고 저장된 결과를 돌려줄 뿐이다. 같은 requestId 에 본문만 바꾼 요청은 재전송이 아니므로 한도에 세고, 서비스가 409 를 낸다.
    - 확인과 기록은 락 안에서 한 번에 한다(`acquire`) → 동시 요청도 정확히 한도만큼만 통과한다.
    """
    if _is_replay(ctx, who, request_id, fp):
        yield
        return
    wait = ctx.game_limiter.acquire(who.player_id)
    if wait:
        raise ApiError(429, "rate_limited", "요청이 너무 많습니다. 잠시 후 다시 시도하세요.", {"Retry-After": str(max(1, wait))})
    yield


def _utf8_ok(v):
    if isinstance(v, str):
        try:
            v.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("invalid string") from None
    return v


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _no_lone_surrogates(cls, v):
        return _utf8_ok(v)


class RequestBody(Body):
    requestId: str

    @field_validator("requestId")
    @classmethod
    def _uuid(cls, v: str) -> str:
        try:
            return str(uuid.UUID(v))
        except (ValueError, AttributeError, TypeError):
            raise ValueError("requestId must be a UUID") from None

    def fp_body(self) -> dict:
        return self.model_dump(mode="json", exclude={"requestId"})


class CreateRoomBody(RequestBody):
    scenarioId: str
    players: StrictInt
    nickname: str


class JoinBody(RequestBody):
    nickname: str


class ReadyBody(RequestBody):
    ready: StrictBool


class EmptyBody(RequestBody):
    pass


class TransferBody(RequestBody):
    toPlayerId: str


class RecoverBody(Body):
    seatNo: StrictInt
    recoveryCode: str


__all__ = ["Ctx", "Authed", "client_ip", "normalize_code", "ApiError"]
