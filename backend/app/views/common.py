"""시나리오와 무관한 단순 응답 DTO."""
from typing import Literal

from pydantic import model_serializer

from .base import DTO
from .state import StateDTO


class HealthDTO(DTO):
    ok: bool


class ConfigDTO(DTO):
    publicBaseUrl: str


class EstimatedMinutesDTO(DTO):
    min: int
    max: int


class ScenarioSummaryDTO(DTO):
    id: str
    episode: int
    title: str
    publicSynopsis: str
    genres: list[str]
    difficulty: str | None  # 제작 예정 카드는 null 일 수 있다
    estimatedMinutes: EstimatedMinutesDTO | None
    supportedPlayers: list[int]
    props: list[str]
    rules: list[str]
    hasPoster: bool = False  # 공개 포스터가 있으면 GET /api/scenarios/{id}/poster (경로는 노출하지 않는다)
    version: str | None  # 작가가 적은 판 번호 (없으면 null)
    availability: Literal["available", "coming_soon"]

    @model_serializer(mode="wrap")
    def _drop_none(self, handler):
        """목록 계약은 값이 없어도 키를 남긴다 (null). 다른 DTO 와 달리 None 을 지우지 않는다."""
        return handler(self)


class PreviewDTO(DTO):
    status: str
    scenarioTitle: str
    targetPlayers: int
    joined: int


class CreateRoomResponse(DTO):
    roomCode: str
    playerId: str
    token: str
    seatNo: int
    joinUrl: str
    duplicate: bool | None = None


class JoinResponse(DTO):
    playerId: str
    token: str
    seatNo: int
    duplicate: bool | None = None


class RecoverResponse(DTO):
    playerId: str
    token: str


class RecoveryCodeResponse(DTO):
    """평문 코드는 최초 응답에서만. 중복 요청(duplicate)에서는 코드 없이 state 만 돌려준다."""

    recoveryCode: str | None = None
    expiresAt: int | None = None
    duplicate: bool | None = None
    state: StateDTO | None = None


class ActionResponse(DTO):
    duplicate: bool
    state: StateDTO | None = None
