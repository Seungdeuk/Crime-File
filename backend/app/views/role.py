"""RoleCardDTO — 본인 역할만. `isCulprit` 키는 없고, 범인만 `culpritBrief` 키를 가진다."""
from ..context import AppContext
from ..engine import rules
from ..services.refs import private_update_ref
from ..services.scenarios import get_pinned_variant
from .assets import asset_url
from .base import DTO
from .game_dto import ImageDTO


class RoleCharacterDTO(DTO):
    id: str
    name: str
    age: int
    job: str
    persona: str
    publicBio: str


class RoleRelationDTO(DTO):
    to: str
    text: str
    public: bool
    label: str | None = None


class PrivateUpdateDTO(DTO):
    id: str  # 방별 불투명 ref (시나리오 원본 ID 가 아니다). 목록 key·이미지 URL 에만 쓴다
    title: str
    body: str
    image: ImageDTO | None = None  # 본인 역할의 개인 정보 이미지 (공개 라운드에 도달한 뒤에만 목록에 포함됨)


class RoleTimelineDTO(DTO):
    time: str
    place: str | None = None
    text: str
    met: list[str] | None = None  # 그때 만난 인물의 캐릭터 ID (쓴 경우에만)


class RoleCardDTO(DTO):
    character: RoleCharacterDTO
    relationToVictim: str
    relations: list[RoleRelationDTO]
    whereabouts: str
    knownFacts: list[str]
    secrets: list[str]
    goal: str
    actingNotes: str
    firstLine: str | None = None
    publicAlibi: str | None = None
    actionGuide: str | None = None
    culpritTip: str | None = None
    culpritBrief: str | None = None
    privateUpdates: list[PrivateUpdateDTO]
    summary: list[str] | None = None  # 아래 7개는 작가가 쓴 경우에만 키가 있다
    timeline: list[RoleTimelineDTO] | None = None
    heard: list[str] | None = None
    guesses: list[str] | None = None
    unknowns: list[str] | None = None
    answerGuide: str | None = None
    fullScript: list[str] | None = None


class RoleUnavailable(Exception):
    """게임 시작 전이거나 시나리오를 찾을 수 없다."""


def build_role_card(conn, ctx: AppContext, room_id: str, player_id: str) -> RoleCardDTO:
    room = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    me = conn.execute("SELECT character_id FROM players WHERE id = ? AND room_id = ?", (player_id, room_id)).fetchone()
    if room is None or me is None or not me["character_id"]:
        raise RoleUnavailable("not_started")
    rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"])
    if rv is None:
        raise RoleUnavailable("scenario_unavailable")
    c = rv.character(me["character_id"])
    role = c.role
    card = RoleCardDTO(
        character=RoleCharacterDTO(id=c.id, name=c.name, age=c.age, job=c.job, persona=c.persona, publicBio=c.publicBio),
        relationToVictim=role.relationToVictim,
        relations=[RoleRelationDTO(to=r.to, text=r.text, public=r.public, label=r.label) for r in role.relations],
        whereabouts=role.whereabouts, knownFacts=list(role.knownFacts), secrets=list(role.secrets),
        goal=role.goal, actingNotes=role.actingNotes,
        privateUpdates=[
            PrivateUpdateDTO(id=(ref := private_update_ref(ctx, room_id, u.id)), title=u.title, body=u.body,
                             image=ImageDTO(url=asset_url(room["code"], "pu", ref), alt=rv.imageAlt.get(u.image)) if u.image else None)
            for u in rules.visible_private_updates(role, rv, room["round_index"])],
    )
    for field in ("summary", "heard", "guesses", "unknowns", "fullScript"):
        if getattr(role, field):
            setattr(card, field, list(getattr(role, field)))
    if role.timeline:
        card.timeline = [RoleTimelineDTO(time=t.time, place=t.place, text=t.text, met=list(t.met) or None) for t in role.timeline]
    if role.answerGuide:
        card.answerGuide = role.answerGuide
    for field in ("firstLine", "publicAlibi", "actionGuide"):
        if getattr(role, field):
            setattr(card, field, getattr(role, field))
    if role.isCulprit and role.culpritTip:
        card.culpritTip = role.culpritTip
    if role.isCulprit and role.culpritBrief:
        card.culpritBrief = role.culpritBrief
    return card
