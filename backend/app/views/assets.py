"""이미지 URL 과 ImagesDTO 빌더.

URL 형식: /api/rooms/{CODE}/assets/{kind}/{key}
kind: victim, briefing, sitemap, round(key=roundId), locprev(key=locationId), locdetail(key=locationId),
      pu(key=개인 정보 ref, 본인 것만), portrait(key=캐릭터 ref, 시작 후 모두), truth, ending(key=characterId), evidence(key=증거 ref)

여기서 만드는 URL 은 열람 조건을 이미 만족하는 이미지의 것뿐이다 (조건 자체는 services.asset_access.can_view_asset 이 판단하고,
라우트가 다시 검사한다). 이미지 파일 경로는 나가지 않는다.
"""
from ..scenario.models import RoundType
from ..context import AppContext
from ..scenario.models import ResolvedVariant
from .game_dto import ImageDTO, ImagesDTO, RoundImageDTO


def asset_url(code: str, kind: str, key: str | None = None) -> str:
    return f"/api/rooms/{code}/assets/{kind}" + (f"/{key}" if key else "")


def make_image(code: str, rv: ResolvedVariant, rel_path: str | None, kind: str, key: str | None = None) -> ImageDTO | None:
    """rel_path(시나리오 경로)가 있을 때만 ImageDTO. alt 는 `rv.imageAlt[경로]`."""
    if not rel_path:
        return None
    return ImageDTO(url=asset_url(code, kind, key), alt=rv.imageAlt.get(rel_path))


def build_images(ctx: AppContext, rv: ResolvedVariant, room) -> ImagesDTO | None:
    """게임 시작 후 공개 이미지: 피해자 초상화·브리핑·배치도, 도달한 라운드의 이미지(지난 라운드 포함)."""
    if room["status"] == "LOBBY":
        return None
    code = room["code"]
    dto = ImagesDTO(victimPortrait=make_image(code, rv, rv.victimPortrait, "victim"),
                    briefing=make_image(code, rv, rv.briefingImage, "briefing"),
                    siteMap=make_image(code, rv, rv.siteMap, "sitemap"))
    rounds = [RoundImageDTO(roundId=r.id, image=make_image(code, rv, r.image, "round", r.id))
              for i, r in enumerate(rv.rounds) if r.image and i <= room["round_index"]]
    if rounds:
        dto.rounds = rounds
        scene_ids = {r.id for r in rv.rounds if r.type == RoundType.scene}
        dto.scene = next((x.image for x in rounds if x.roundId in scene_ids), None)
    if dto.victimPortrait is None and dto.briefing is None and dto.siteMap is None and not rounds:
        return None
    return dto
