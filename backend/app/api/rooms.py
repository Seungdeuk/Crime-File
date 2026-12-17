"""방 REST 엔드포인트 (계약 §4). 응답은 views DTO 이고 response_model 로 고정된다 (이미지 바이트 제외)."""
from contextlib import closing

from fastapi import APIRouter, Request, Response

from ..auth import normalize_code
from ..db.connection import is_busy
from ..security import idempotency
from ..services import rooms as svc
from ..services.errors import ApiError
from ..services.scenarios import get_package
from ..views.common import (ActionResponse, CreateRoomResponse, JoinResponse, PreviewDTO, RecoverResponse,
                            RecoveryCodeResponse)
from ..views.role import RoleCardDTO, RoleUnavailable, build_role_card
from ..views.state import StateDTO, build_state
from .deps import (Authed, Body, Ctx, CreateRoomBody, EmptyBody, JoinBody, ReadyBody, RecoverBody, TransferBody,
                   client_ip)

router = APIRouter()


def _fp(method: str, path: str, body: Body) -> str:
    try:
        return idempotency.fingerprint(method, path, body.fp_body())  # type: ignore[attr-defined]
    except (UnicodeError, ValueError):
        raise ApiError(422, "invalid_request", "요청 형식이 올바르지 않습니다.") from None


def _rate_limited(wait: int) -> ApiError:
    return ApiError(429, "rate_limited", "요청이 너무 많습니다. 잠시 후 다시 시도하세요.", {"Retry-After": str(max(1, wait))})


def _guard_lookup(request: Request, ctx) -> str:
    ip = client_ip(request, ctx)
    wait = ctx.throttle.check_lookup(ip)
    if wait:
        raise _rate_limited(wait)
    return ip


def _state(ctx, who) -> StateDTO | None:
    with closing(ctx.connect()) as conn:
        try:
            return build_state(conn, ctx, who.room_id, who.player_id, connected=ctx.presence(who.room_id))
        except LookupError:
            return None


def _action(ctx, who, res: svc.ActionResult) -> ActionResponse:
    return ActionResponse(duplicate=res.duplicate, state=_state(ctx, who))


# ───────────────────────── 생성 / 미리보기 / 입장 ─────────────────────────


@router.post("/rooms", response_model=CreateRoomResponse, status_code=201)
def create_room(body: CreateRoomBody, request: Request, response: Response, ctx: Ctx) -> CreateRoomResponse:
    fp = _fp("POST", "/api/rooms", body)
    ip = client_ip(request, ctx)
    wait = ctx.create_limiter.retry_after(ip)
    if wait:
        raise _rate_limited(wait)
    with closing(ctx.connect()) as conn:
        r = svc.create_room(conn, ctx, request_id=body.requestId, fp=fp, scenario_id=body.scenarioId,
                            players=body.players, nickname=body.nickname, ip=ip)
    if r.duplicate:
        response.status_code = 200
    else:
        ctx.create_limiter.record(ip)
    return CreateRoomResponse(roomCode=r.room_code, playerId=r.player_id, token=r.token, seatNo=r.seat_no,
                              joinUrl=svc.join_url(ctx, r.room_code), duplicate=True if r.duplicate else None)


@router.get("/rooms/{code}/preview", response_model=PreviewDTO)
def preview(code: str, request: Request, ctx: Ctx) -> PreviewDTO:
    ip = _guard_lookup(request, ctx)
    with closing(ctx.connect()) as conn:
        room = svc._room_by_code(conn, code)
        if room is None:
            ctx.throttle.record_lookup_miss(ip)
            raise ApiError(404, "room_not_found", "방을 찾을 수 없습니다.")
        joined = conn.execute("SELECT COUNT(*) FROM players WHERE room_id = ?", (room["id"],)).fetchone()[0]
    pkg = get_package(ctx, room["scenario_id"])
    return PreviewDTO(status=room["status"], scenarioTitle=pkg.scenario.title if pkg else room["scenario_id"],
                      targetPlayers=room["variant"], joined=joined)


@router.post("/rooms/{code}/join", response_model=JoinResponse, status_code=201)
def join(code: str, body: JoinBody, request: Request, response: Response, ctx: Ctx) -> JoinResponse:
    ip = _guard_lookup(request, ctx)
    fp = _fp("POST", f"/api/rooms/{normalize_code(code)}/join", body)
    with closing(ctx.connect()) as conn:
        try:
            r = svc.join_room(conn, ctx, code, request_id=body.requestId, fp=fp, nickname=body.nickname)
        except ApiError as e:
            if e.code == "room_not_found":
                ctx.throttle.record_lookup_miss(ip)
            raise
    if r.duplicate:
        response.status_code = 200
    return JoinResponse(playerId=r.player_id, token=r.token, seatNo=r.seat_no, duplicate=True if r.duplicate else None)


# ───────────────────────── 상태 / 로비 행동 ─────────────────────────


@router.get("/rooms/{code}/state", response_model=StateDTO)
def get_state(code: str, who: Authed, ctx: Ctx) -> StateDTO:
    state = _state(ctx, who)
    if state is None:
        raise ApiError(401, "unauthorized", "인증이 필요합니다.", {"WWW-Authenticate": "Bearer"})
    return state


def _path(code: str, tail: str) -> str:
    return f"/api/rooms/{normalize_code(code)}/{tail}"


@router.post("/rooms/{code}/ready", response_model=ActionResponse)
def ready(code: str, body: ReadyBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with closing(ctx.connect()) as conn:
        res = svc.set_ready(conn, ctx, who, request_id=body.requestId, fp=_fp("POST", _path(code, "ready"), body), ready=body.ready)
    return _action(ctx, who, res)


@router.post("/rooms/{code}/start", response_model=ActionResponse)
def start(code: str, body: EmptyBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with closing(ctx.connect()) as conn:
        res = svc.start_game(conn, ctx, who, request_id=body.requestId, fp=_fp("POST", _path(code, "start"), body))
    return _action(ctx, who, res)


@router.post("/rooms/{code}/leave", response_model=ActionResponse)
def leave(code: str, body: EmptyBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with closing(ctx.connect()) as conn:
        res = svc.leave(conn, ctx, who, request_id=body.requestId, fp=_fp("POST", _path(code, "leave"), body))
    return _action(ctx, who, res)


@router.post("/rooms/{code}/transfer-host", response_model=ActionResponse)
def transfer_host(code: str, body: TransferBody, who: Authed, ctx: Ctx) -> ActionResponse:
    with closing(ctx.connect()) as conn:
        res = svc.transfer_host(conn, ctx, who, request_id=body.requestId,
                                fp=_fp("POST", _path(code, "transfer-host"), body), to_player_id=body.toPlayerId)
    return _action(ctx, who, res)


# ───────────────────────── 내 정보 ─────────────────────────


@router.get("/rooms/{code}/me/role", response_model=RoleCardDTO)
def my_role(code: str, who: Authed, ctx: Ctx) -> RoleCardDTO:
    with closing(ctx.connect()) as conn:
        try:
            return build_role_card(conn, ctx, who.room_id, who.player_id)
        except RoleUnavailable as e:
            if str(e) == "not_started":
                raise ApiError(409, "not_started", "게임이 시작된 뒤에 볼 수 있습니다.") from None
            raise ApiError(409, "scenario_changed", "시나리오를 불러올 수 없습니다.") from None


@router.post("/rooms/{code}/me/recovery-code", response_model=RecoveryCodeResponse)
def recovery_code(code: str, body: EmptyBody, who: Authed, ctx: Ctx) -> RecoveryCodeResponse:
    with closing(ctx.connect()) as conn:
        dup, plain, expires = svc.issue_recovery_code(conn, ctx, who, request_id=body.requestId,
                                                      fp=_fp("POST", _path(code, "me/recovery-code"), body))
    if dup:
        return RecoveryCodeResponse(duplicate=True, state=_state(ctx, who))
    return RecoveryCodeResponse(recoveryCode=plain, expiresAt=expires)


@router.post("/rooms/{code}/recover", response_model=RecoverResponse)
def recover(code: str, body: RecoverBody, request: Request, ctx: Ctx) -> RecoverResponse:
    ip = client_ip(request, ctx)
    room_key = normalize_code(code)  # 방 존재 여부와 무관하게 같은 키 → 존재 여부 비노출
    wait = max(ctx.throttle.check_lookup(ip), ctx.throttle.check_recover(room_key, body.seatNo, ip))
    if wait:
        raise _rate_limited(wait)
    res = None
    with closing(ctx.connect()) as conn:
        if 1 <= body.seatNo <= 6:  # 범위 밖 좌석은 DB 에 보내지 않고 일반 실패로 처리 (오류 형태 동일)
            try:
                res = svc.redeem_recovery(conn, ctx, code, body.seatNo, body.recoveryCode)
            except Exception as e:  # noqa: BLE001 - 어떤 내부 오류도 존재 여부 오라클이 되면 안 된다
                # 잠금 오류는 예외: 방을 찾기 전 BEGIN IMMEDIATE 에서 나므로 존재 여부와 무관하다. 503 으로 알려야
                # 올바른 코드가 '틀린 코드'로 보이거나 실패 횟수(잠금)에 쌓이지 않는다.
                if is_busy(e):
                    raise
                res = None
        exists = res is not None or svc._room_by_code(conn, code) is not None
    if res is None:
        ctx.throttle.record_recover_failure(room_key, body.seatNo, ip)
        if not exists:
            ctx.throttle.record_lookup_miss(ip)
        raise ApiError(400, "invalid_recovery", "복구 코드가 올바르지 않거나 만료되었습니다.")
    ctx.throttle.record_recover_success(room_key, body.seatNo, ip)
    return RecoverResponse(playerId=res.player_id, token=res.token)
