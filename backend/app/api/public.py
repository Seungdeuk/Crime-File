import logging
import re
import sqlite3
from contextlib import closing

from fastapi import APIRouter, Response

from ..scenario.loader import Package
from ..services.errors import ApiError
from ..services.scenarios import get_announcement, get_package, listed_entries, poster_file
from ..views.common import ConfigDTO, EstimatedMinutesDTO, HealthDTO, ScenarioSummaryDTO
from .deps import Ctx

router = APIRouter()
log = logging.getLogger("crimefile")

_SCENARIO_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
POSTER_CACHE = "public, max-age=3600"


@router.get("/health", response_model=HealthDTO)
def health(ctx: Ctx) -> HealthDTO:
    """프록시·서비스 감시용. DB 를 읽을 수 있으면 200 {"ok":true}, 아니면 503. 버전·경로·방 수 등은 담지 않는다."""
    try:
        with closing(ctx.connect()) as conn:
            if isinstance(conn, sqlite3.Connection):
                conn.execute("PRAGMA busy_timeout = 1000")  # 감시 요청은 오래 기다리지 않는다
            conn.execute("SELECT 1 FROM rooms LIMIT 1").fetchone()
    except (sqlite3.Error, OSError) as e:
        log.error("health check failed: %s", type(e).__name__)
        raise ApiError(503, "unavailable", "서버를 사용할 수 없습니다.", {"Cache-Control": "no-store"}) from None
    return HealthDTO(ok=True)


@router.get("/config", response_model=ConfigDTO)
def config(ctx: Ctx) -> ConfigDTO:
    return ConfigDTO(publicBaseUrl=ctx.settings.public_base_url)


def _minutes(m) -> EstimatedMinutesDTO | None:
    return EstimatedMinutesDTO(min=m.min, max=m.max) if m else None


def _summary(ctx, entry) -> ScenarioSummaryDTO:
    """시나리오 패키지 또는 제작 예정 카드 → 공개 메타데이터만."""
    available = isinstance(entry, Package)
    s = entry.scenario if available else entry.announcement
    return ScenarioSummaryDTO(
        id=s.id, episode=s.episode, title=s.title, publicSynopsis=s.publicSynopsis, genres=list(s.genres),
        difficulty=s.difficulty.value if s.difficulty else None, estimatedMinutes=_minutes(s.estimatedMinutes),
        supportedPlayers=sorted(s.supportedPlayers), props=list(s.props) if available else [],
        rules=list(s.rules) if available else [], hasPoster=poster_file(ctx, entry) is not None,
        version=s.version if available else None, availability="available" if available else "coming_soon")


def _entry_or_404(ctx, scenario_id: str):
    entry = None
    if _SCENARIO_ID_RE.match(scenario_id):
        entry = get_package(ctx, scenario_id) or get_announcement(ctx, scenario_id)
    if entry is None:
        raise ApiError(404, "not_found", "찾을 수 없습니다.")
    return entry


@router.get("/scenarios", response_model=list[ScenarioSummaryDTO])
def scenarios(ctx: Ctx) -> list[ScenarioSummaryDTO]:
    return [_summary(ctx, e) for e in listed_entries(ctx)]


@router.get("/scenarios/{scenario_id}", response_model=ScenarioSummaryDTO)
def scenario_detail(scenario_id: str, ctx: Ctx) -> ScenarioSummaryDTO:
    return _summary(ctx, _entry_or_404(ctx, scenario_id))


@router.get("/scenarios/{scenario_id}/poster", response_model=None)
def scenario_poster(scenario_id: str, ctx: Ctx) -> Response:
    """공개 포스터. 인증 불필요·캐시 허용. `assets/public/` 의 포스터만 (비공개 이미지·다른 경로는 어떤 경우에도 나가지 않는다)."""
    found = poster_file(ctx, _entry_or_404(ctx, scenario_id))
    if found is None:
        raise ApiError(404, "not_found", "찾을 수 없습니다.")
    path, media = found
    try:
        data = path.read_bytes()
    except OSError:
        raise ApiError(404, "not_found", "찾을 수 없습니다.") from None
    return Response(content=data, media_type=media, headers={"Cache-Control": POSTER_CACHE})
