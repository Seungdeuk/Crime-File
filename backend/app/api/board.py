"""개인 수사 기록 라우터 (계약 §4). 인증된 본인 것만. 플레이어 ID 를 받는 경로·필드 없음."""
from contextlib import closing

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt

from ..services import board as svc
from ..views.game_dto import BoardDTO
from .deps import Authed, Body, Ctx

router = APIRouter()


class _NoteBody(BaseModel):
    # 제어 문자·lone surrogate 는 서비스에서 400 invalid_note 로 거부한다 (Body 의 422 검증을 쓰지 않는다)
    model_config = ConfigDict(extra="forbid")
    text: str
    baseRev: StrictInt
    requestId: str | None = None  # 공용 post() 클라이언트가 붙인다 (무시: 메모 저장은 baseRev 로 멱등)


class _StarBody(Body):
    ref: str
    starred: StrictBool
    requestId: str | None = None  # 무시 (집합 의미라 자체로 멱등)


class _MemoBody(BaseModel):
    # _NoteBody 와 같은 이유로 문자 검증은 서비스에서 한다 (400 invalid_note)
    model_config = ConfigDict(extra="forbid")
    ref: str
    text: str
    requestId: str | None = None  # 무시 (같은 내용 재전송은 멱등)


class _SuspectBody(Body):
    suspectId: str | None
    requestId: str | None = None  # 무시


@router.get("/rooms/{code}/me/board", response_model=BoardDTO)
def get_board(code: str, who: Authed, ctx: Ctx) -> BoardDTO:
    with closing(ctx.connect()) as conn:
        return svc.get_board(conn, ctx, who)


@router.post("/rooms/{code}/me/notes", response_model=BoardDTO)
def save_note(code: str, body: _NoteBody, who: Authed, ctx: Ctx):
    with closing(ctx.connect()) as conn:
        try:
            return svc.save_note(conn, ctx, who, body.text, body.baseRev)
        except svc.NoteConflict as e:
            return JSONResponse(
                {"error": {"code": "note_conflict", "message": "다른 기기에서 메모가 바뀌었습니다."},
                 "board": e.board.model_dump(mode="json")}, status_code=409)


@router.post("/rooms/{code}/me/star", response_model=BoardDTO)
def star(code: str, body: _StarBody, who: Authed, ctx: Ctx) -> BoardDTO:
    with closing(ctx.connect()) as conn:
        return svc.set_star(conn, ctx, who, body.ref, body.starred)


@router.post("/rooms/{code}/me/evidence-memo", response_model=BoardDTO)
def evidence_memo(code: str, body: _MemoBody, who: Authed, ctx: Ctx) -> BoardDTO:
    with closing(ctx.connect()) as conn:
        return svc.set_memo(conn, ctx, who, body.ref, body.text)


@router.post("/rooms/{code}/me/suspect", response_model=BoardDTO)
def suspect(code: str, body: _SuspectBody, who: Authed, ctx: Ctx) -> BoardDTO:
    with closing(ctx.connect()) as conn:
        return svc.set_suspect(conn, ctx, who, body.suspectId)
