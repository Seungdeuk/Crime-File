"""조사·증거 공유 REST (계약 §3.2, §3.3). 응답은 ActionResponse(duplicate, state)."""
from contextlib import closing

from fastapi import APIRouter
from pydantic import Field, StrictInt

from ..auth import normalize_code
from ..services import investigation as svc
from ..views.common import ActionResponse
from .deps import Authed, Ctx, RequestBody, game_write_guard
from .rooms import _action, _fp

router = APIRouter()


class InvestigateBody(RequestBody):
    roundIndex: StrictInt = Field(ge=0, le=64)  # 필수. 현재 라운드가 아니면 409 stale_round (지연 요청이 다음 라운드 기회를 쓰지 않게)
    locationId: str | None = None
    evidenceRef: str | None = None
    hotspotRef: str | None = None


class ShareBody(RequestBody):
    evidenceRef: str


def _path(code: str, tail: str) -> str:
    return f"/api/rooms/{normalize_code(code)}/{tail}"


@router.post("/rooms/{code}/investigate", response_model=ActionResponse)
def investigate(code: str, body: InvestigateBody, who: Authed, ctx: Ctx) -> ActionResponse:
    fp = _fp("POST", _path(code, "investigate"), body)
    with game_write_guard(ctx, who, body.requestId, fp):
        with closing(ctx.connect()) as conn:
            res = svc.investigate(conn, ctx, who, request_id=body.requestId, fp=fp,
                                  location_id=body.locationId, evidence_ref=body.evidenceRef,
                                  round_index=body.roundIndex, hotspot_ref=body.hotspotRef)
    return _action(ctx, who, res)


@router.post("/rooms/{code}/evidence/share", response_model=ActionResponse)
def share_evidence(code: str, body: ShareBody, who: Authed, ctx: Ctx) -> ActionResponse:
    fp = _fp("POST", _path(code, "evidence/share"), body)
    with game_write_guard(ctx, who, body.requestId, fp):
        with closing(ctx.connect()) as conn:
            res = svc.share_evidence(conn, ctx, who, request_id=body.requestId, fp=fp, evidence_ref=body.evidenceRef)
    return _action(ctx, who, res)
