"""퍼즐 REST (docs/PUZZLE_CONTRACT.md §3)."""
import hmac
from contextlib import closing

from fastapi import APIRouter
from pydantic import Field, StrictInt, StrictStr

from ..auth import normalize_code
from ..services import puzzles as svc
from ..services.rooms import ActionResult
from ..views.common import ActionResponse
from .deps import Authed, Ctx, RequestBody, game_write_guard
from .rooms import _action, _fp

router = APIRouter()


class HintBody(RequestBody):
    roundIndex: StrictInt = Field(ge=0, le=64)


class AnswerBody(HintBody):
    answer: StrictStr = Field(min_length=1, max_length=64)


class PuzzleAnswerResponse(ActionResponse):
    correct: bool


def _path(code: str, ref: str, tail: str) -> str:
    return f"/api/rooms/{normalize_code(code)}/puzzles/{ref}/{tail}"


class _Masked:
    """요청 지문용: 답 대신 서버 비밀키 HMAC 을 넣는다 (짧은 답은 일반 해시로 저장하면 되짚을 수 있다)."""

    def __init__(self, body: AnswerBody, secret: bytes) -> None:
        self._data = {**body.fp_body(), "answer": hmac.new(secret, body.answer.encode(), "sha256").hexdigest()}

    def fp_body(self) -> dict:
        return self._data


@router.post("/rooms/{code}/puzzles/{ref}/answer", response_model=PuzzleAnswerResponse)
def answer(code: str, ref: str, body: AnswerBody, who: Authed, ctx: Ctx) -> PuzzleAnswerResponse:
    fp = _fp("POST", _path(code, ref, "answer"), _Masked(body, ctx.settings.server_secret))
    with game_write_guard(ctx, who, body.requestId, fp):
        with closing(ctx.connect()) as conn:
            res = svc.answer(conn, ctx, who, request_id=body.requestId, fp=fp, ref=ref,
                             round_index=body.roundIndex, text=body.answer)
    done = _action(ctx, who, ActionResult(res.duplicate))
    return PuzzleAnswerResponse(duplicate=done.duplicate, state=done.state, correct=res.correct)


@router.post("/rooms/{code}/puzzles/{ref}/hint", response_model=ActionResponse)
def hint(code: str, ref: str, body: HintBody, who: Authed, ctx: Ctx) -> ActionResponse:
    fp = _fp("POST", _path(code, ref, "hint"), body)
    with game_write_guard(ctx, who, body.requestId, fp):
        with closing(ctx.connect()) as conn:
            duplicate = svc.hint(conn, ctx, who, request_id=body.requestId, fp=fp, ref=ref, round_index=body.roundIndex)
    return _action(ctx, who, ActionResult(duplicate))
