"""StateDTO — REST(GET /state, 중복 응답)와 WS 가 같은 빌더를 쓴다. 항상 viewer 기준."""
from ..context import AppContext
from ..scenario.models import ResolvedVariant, RoundType
from ..services.refs import portrait_ref
from ..services.scenarios import get_package, get_pinned_variant
from .assets import asset_url, build_images
from .casefile import build_case_file
from .base import DTO
from .evidence import build_evidence_boxes, build_investigation, build_investigation_log
from .game_dto import ImageDTO, CaseFileDTO, EvidenceBoxesDTO, ImagesDTO, InvestigationDTO, LogRoundDTO, PuzzleDTO, ResultDTO, RoundReadyDTO, VoteDTO
from .phase import build_round_ready, build_vote
from .puzzles import build_puzzles
from .result import build_result

REVOTE_DISCUSSION_MC = "동률입니다. 동률 후보들을 두고 다시 토론하세요. 모두 동의하거나 시간이 끝나면 재투표합니다."
REVOTE_MC = "재투표입니다. 동률 후보 중에서 지목하세요. 또 동률이면 범인이 이깁니다."


class RoomInfoDTO(DTO):
    code: str
    status: str
    scenarioId: str
    scenarioTitle: str
    targetPlayers: int
    joinUrl: str | None = None


class YouDTO(DTO):
    playerId: str
    seatNo: int
    nickname: str
    isHost: bool
    ready: bool
    characterId: str | None = None


class PublicRelationDTO(DTO):
    to: str
    text: str
    label: str | None = None


class VictimDTO(DTO):
    name: str
    intro: str | None = None


class PlayerDTO(DTO):
    playerId: str
    seatNo: int
    nickname: str
    isHost: bool
    ready: bool
    connected: bool
    # 시작 후에만. 공개 정보뿐이다 (역할·비밀·범인 여부 없음).
    characterId: str | None = None
    publicName: str | None = None
    job: str | None = None
    age: int | None = None
    publicBio: str | None = None
    publicAlibi: str | None = None
    publicRelations: list[PublicRelationDTO] | None = None
    victimTie: str | None = None  # 피해자와의 공개 관계 (비공개인 역할의 relationToVictim 과 별개)
    portrait: ImageDTO | None = None  # 시작 후, 초상화가 있는 시나리오만


class PhaseDTO(DTO):
    roundIndex: int
    roundId: str
    type: str
    title: str
    mcText: str
    durationSec: int
    endsAt: int | None = None
    stage: str = "main"  # main | revote_discussion | revote
    advanceMode: str = "timer"  # timer | all_ready
    paused: bool = False
    pausedRemainingMs: int | None = None  # 일시정지 중 남은 시간
    roundCount: int = 0  # 전체 라운드 수 ("n/전체" 표시용. 이후 라운드의 제목·내용은 담지 않는다)
    nextType: RoundType | None = None  # 다음 단계의 고정 분류만 전달한다.
    investigationCount: int = 0  # 현재 단계까지 시작한 조사 횟수


class StateDTO(DTO):
    version: int
    serverTime: int
    room: RoomInfoDTO
    you: YouDTO
    players: list[PlayerDTO]
    phase: PhaseDTO | None = None
    canStart: bool | None = None
    images: ImagesDTO | None = None
    roundReady: RoundReadyDTO | None = None
    investigation: InvestigationDTO | None = None
    investigationLog: list[LogRoundDTO] | None = None
    evidence: EvidenceBoxesDTO | None = None
    puzzles: list[PuzzleDTO] | None = None
    vote: VoteDTO | None = None
    result: ResultDTO | None = None
    caseFile: CaseFileDTO | None = None
    victim: VictimDTO | None = None  # 게임 시작 후에만. 초상화는 images.victimPortrait


def _player_dto(row, rv: ResolvedVariant | None, host_id: str | None, connected: set[str], ctx=None, room=None) -> PlayerDTO:
    d = PlayerDTO(playerId=row["id"], seatNo=row["seat_no"], nickname=row["nickname"], isHost=row["id"] == host_id,
                  ready=bool(row["ready"]), connected=row["id"] in connected)
    cid = row["character_id"]
    if cid:
        d.characterId = cid
        if rv is not None:
            try:
                c = rv.character(cid)
            except KeyError:
                return d
            d.publicName, d.job, d.age, d.publicBio = c.name, c.job, c.age, c.publicBio
            d.publicRelations = [PublicRelationDTO(to=r.to, text=r.text, label=r.label) for r in c.role.relations if r.public]
            d.victimTie = c.victimTie
            if c.role.publicAlibi:
                d.publicAlibi = c.role.publicAlibi
            if c.portrait and ctx is not None and room is not None:
                d.portrait = ImageDTO(url=asset_url(room["code"], "portrait", portrait_ref(ctx, room["id"], cid)),
                                      alt=rv.imageAlt.get(c.portrait))
    return d


def build_state(conn, ctx: AppContext, room_id: str, player_id: str, *, connected: set[str]) -> StateDTO:
    ctx.ensure_current(conn, room_id)  # 시각이 지난 전이를 먼저 따라잡는다 (Game 에이전트가 구현)
    room = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if room is None:
        raise LookupError("room")
    rows = conn.execute("SELECT * FROM players WHERE room_id = ? ORDER BY seat_no", (room_id,)).fetchall()
    me = next((r for r in rows if r["id"] == player_id), None)
    if me is None:
        raise LookupError("player")
    rv = get_pinned_variant(ctx, room["scenario_id"], room["variant"], room["scenario_hash"])
    # 제목은 공개 정보다: 고정 해시가 달라도(파일 수정 후 재시작) 패키지가 있으면 보여준다. 내용(rv)은 해시가 같을 때만 쓴다.
    pkg = get_package(ctx, room["scenario_id"])
    host_id = room["host_player_id"]
    started = room["status"] != "LOBBY"

    info = RoomInfoDTO(code=room["code"], status=room["status"], scenarioId=room["scenario_id"],
                       scenarioTitle=pkg.scenario.title if pkg else room["scenario_id"], targetPlayers=room["variant"])
    if room["status"] == "LOBBY":
        info.joinUrl = f"{ctx.settings.public_base_url}/r/{room['code']}"

    you = YouDTO(playerId=me["id"], seatNo=me["seat_no"], nickname=me["nickname"], isHost=me["id"] == host_id,
                 ready=bool(me["ready"]))
    if me["character_id"]:
        you.characterId = me["character_id"]

    state = StateDTO(version=room["version"], serverTime=ctx.clock.now_ms(), room=info, you=you,
                     players=[_player_dto(r, rv if started else None, host_id, connected, ctx, room) for r in rows])
    if started and rv is not None and 0 <= room["round_index"] < len(rv.rounds):
        r = rv.rounds[room["round_index"]]
        sub = room["sub"]
        title, mc, dur, adv = r.title, r.mcText, r.durationSec, r.advance.mode.value
        if sub == "revote_discussion":
            title, mc, dur, adv = "재토론", REVOTE_DISCUSSION_MC, rv.options.revoteDiscussionSec, "all_ready"
        elif sub == "revote":
            title, mc, dur, adv = "재투표", REVOTE_MC, rv.options.revoteSec, "timer"
        paused = room["paused_remaining_ms"] is not None
        following = room["round_index"] + 1
        show_next = room["status"] == "RUNNING" and sub == "main" and following < len(rv.rounds)
        state.phase = PhaseDTO(roundIndex=room["round_index"], roundId=r.id, type=r.type.value, title=title,
                               nextType=rv.rounds[following].type if show_next else None,
                               investigationCount=sum(step.type == RoundType.investigation for step in rv.rounds[:following]),
                               mcText=mc, durationSec=dur, endsAt=room["ends_at"], stage=sub, advanceMode=adv,
                               paused=paused, pausedRemainingMs=room["paused_remaining_ms"] if paused else None,
                               roundCount=len(rv.rounds))
    if you.isHost and room["status"] == "LOBBY":
        state.canStart = len(rows) == room["variant"] and all(r["ready"] for r in rows)
    if started and rv is not None:
        state.images = build_images(ctx, rv, room)
        state.roundReady = build_round_ready(conn, ctx, rv, room, player_id, connected)
        state.investigation = build_investigation(conn, ctx, rv, room, player_id)
        state.investigationLog = build_investigation_log(conn, rv, room)
        state.evidence = build_evidence_boxes(conn, ctx, rv, room, player_id)
        state.puzzles = build_puzzles(conn, ctx, rv, room, player_id)
        state.vote = build_vote(conn, ctx, rv, room, player_id)
        state.result = build_result(conn, ctx, rv, room, player_id)
        state.caseFile = build_case_file(rv, pkg, room)
        if rv.victim:
            state.victim = VictimDTO(name=rv.victim.name, intro=rv.victim.intro)
    return state
