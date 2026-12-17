"""게임 진행 라우터 (계약 §2.4): round/ready, pause, resume, vote. 모든 쓰기는 requestId + 멱등 + ActionResponse."""
from contextlib import closing

from fastapi import APIRouter
from pydantic import Field, StrictInt

from ..auth import normalize_code
from ..security import idempotency
from ..services import game as svc
from ..services.errors import ApiError
from ..services.rooms import ActionResult
from ..views.common import ActionResponse
from ..views.state import build_state
from .deps import Authed, Ctx, EmptyBody, RequestBody, game_write_guard

router = APIRouter()


class ReadyBody(RequestBody):
    roundIndex: StrictInt = Field(ge=0, le=64)  # 필수. 현재 라운드와 같을 때만 처리한다(이전 라운드의 지연 요청 차단). 누락 422, 불일치 409 stale_round


class VoteBody(RequestBody):
    target: str | None  # 필수 키. null = 명시적 기권


def _fp(path: str, body: RequestBody) -> str:
    try:
        return idempotency.fingerprint("POST", path, body.fp_body())
    except (UnicodeError, ValueError):
        raise ApiError(422, "invalid_request", "요청 형식이 올바르지 않습니다.") from None


def _path(code: str, tail: str) -> str:
    return f"/api/rooms/{normalize_code(code)}/{tail}"


def _action(ctx, who, res: ActionResult) -> ActionResponse:
    with closing(ctx.connect()) as conn:
        try:
            state = build_state(conn, ctx, who.room_id, who.player_id, connected=ctx.presence(who.room_id))
        except LookupError:
            state = None
    return ActionResponse(duplicate=res.duplicate, state=state)


@router.post("/rooms/{code}/round/ready", response_model=ActionResponse)
def round_ready(code: str, body: ReadyBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with game_write_guard(ctx, who, body.requestId, _fp(_path(code, "round/ready"), body)):
        with closing(ctx.connect()) as conn:
            res = svc.round_ready(conn, ctx, who, request_id=body.requestId, fp=_fp(_path(code, "round/ready"), body),
                                  round_index=body.roundIndex)
    return _action(ctx, who, res)


@router.post("/rooms/{code}/round/unready", response_model=ActionResponse)
def round_unready(code: str, body: ReadyBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with game_write_guard(ctx, who, body.requestId, _fp(_path(code, "round/unready"), body)):
        with closing(ctx.connect()) as conn:
            res = svc.round_ready(conn, ctx, who, request_id=body.requestId, fp=_fp(_path(code, "round/unready"), body),
                                  agree=False, round_index=body.roundIndex)
    return _action(ctx, who, res)


@router.post("/rooms/{code}/pause", response_model=ActionResponse)
def pause(code: str, body: EmptyBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with game_write_guard(ctx, who, body.requestId, _fp(_path(code, "pause"), body)):
        with closing(ctx.connect()) as conn:
            res = svc.pause(conn, ctx, who, request_id=body.requestId, fp=_fp(_path(code, "pause"), body))
    return _action(ctx, who, res)


@router.post("/rooms/{code}/resume", response_model=ActionResponse)
def resume(code: str, body: EmptyBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with game_write_guard(ctx, who, body.requestId, _fp(_path(code, "resume"), body)):
        with closing(ctx.connect()) as conn:
            res = svc.resume(conn, ctx, who, request_id=body.requestId, fp=_fp(_path(code, "resume"), body))
    return _action(ctx, who, res)


@router.post("/rooms/{code}/vote", response_model=ActionResponse)
def vote(code: str, body: VoteBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with game_write_guard(ctx, who, body.requestId, _fp(_path(code, "vote"), body)):
        with closing(ctx.connect()) as conn:
            res = svc.cast_vote(conn, ctx, who, request_id=body.requestId, fp=_fp(_path(code, "vote"), body), target=body.target)
    return _action(ctx, who, res)
