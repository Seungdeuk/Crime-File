"""Phase 3 게임 진행 DTO — **Lead 소유, 계약(docs/PHASE3_CONTRACT.md)과 같은 내용**. 에이전트는 이 파일을 고치지 않는다.

모든 DTO 는 `extra=forbid`, None 필드는 응답에서 빠진다 (views.base.DTO). 여기에 없는 필드는 클라이언트로 나갈 수 없다.
- 증거의 분류(kind)·pointsTo·mandatory·availableRounds·내부 증거 ID 는 어떤 DTO 에도 없다.
- 증거 ref 는 방마다 다른 불투명 문자열이다 (services/refs.py).
- 이미지는 항상 `ImageDTO.url` (인증이 필요한 방 라우트). 파일 경로는 나가지 않는다.
"""
from typing import Literal

from .base import DTO


class ImageDTO(DTO):
    url: str  # /api/rooms/{CODE}/assets/{kind}/{key}
    alt: str | None = None


# ───────────────────────── 증거 ─────────────────────────


class ChatMessageDTO(DTO):
    sender: str
    text: str
    time: str | None = None


class EvidenceContentDTO(DTO):
    """type 에 따라 해당하는 키만 채워진다 (text: paragraphs / image: image·caption·transcript / chat: participants·messages / record: heading·lines)."""

    paragraphs: list[str] | None = None
    image: ImageDTO | None = None
    caption: str | None = None
    transcript: str | None = None
    interaction: Literal["phone", "compare", "restore", "timeline", "audio"] | None = None
    audioUrl: str | None = None
    audioCaption: str | None = None
    assemblyHint: str | None = None
    participants: list[str] | None = None
    messages: list[ChatMessageDTO] | None = None
    heading: str | None = None
    lines: list[str] | None = None
    presentation: str | None = None  # document | receipt | photo | object | letter


class EvidenceCardDTO(DTO):
    """열람 권한이 있는 증거(개인 증거함·공용 증거함). 중요도·분류·공개 사유 표시 없음. 모든 증거 카드는 같은 모양이다."""

    ref: str
    title: str
    type: Literal["text", "image", "chat", "record"]  # 내용 형식일 뿐 중요도가 아니다
    locationId: str
    locationName: str
    acquiredRound: str  # 라운드 제목. 개인 증거함 = 내가 발견한 라운드, 내가 갖지 않은 공용 증거 = 공개된 라운드
    content: EvidenceContentDTO
    shared: bool  # 공용 증거함에도 올라가 있는가 (개인 증거함 카드에만 의미 있음)


class PlaceDTO(DTO):
    """내가 조사한 적 있는 장소 (장소 상세 이미지는 여기서만 나간다)."""

    id: str
    name: str
    description: str
    image: ImageDTO | None = None
    detailImage: ImageDTO | None = None


class EvidenceBoxesDTO(DTO):
    mine: list[EvidenceCardDTO]  # 발견한 순서
    shared: list[EvidenceCardDTO]  # 공개된 순서. 누가/왜 공개했는지는 표시하지 않는다
    places: list[PlaceDTO]  # 조사한 적 있는 장소 (조사한 순서)


# ───────────────────────── 사건 기록 (게임 시작 후, 공개 정보만) ─────────────────────────


class CaseRecordDTO(DTO):
    title: str
    paragraphs: list[str]


class CaseRoundDTO(DTO):
    roundIndex: int
    title: str
    mcText: str


class CaseFileDTO(DTO):
    synopsis: str
    rules: list[str]
    records: list[CaseRecordDTO]  # 공개 라운드에 도달한 것만
    rounds: list[CaseRoundDTO]  # 0 ~ 현재 라운드. 시작하지 않은 라운드는 없다


# ───────────────────────── 조사 ─────────────────────────


class SealedCardDTO(DTO):
    """evidence 모드에서 아직 열지 않은(또는 연) 카드. 제목·힌트만."""

    ref: str
    title: str
    teaser: str
    opened: bool


class AreaDTO(DTO):
    x: float
    y: float
    w: float
    h: float


class ObjectResultDTO(DTO):
    """조사한 오브젝트의 결과. note·zoomImage 가 없고 evidenceRefs 가 비면 '특별한 단서 없음'."""

    note: str | None = None
    zoomImage: ImageDTO | None = None
    evidenceRefs: list[str]


class HotspotDTO(DTO):
    """조사 전에는 증거 유무와 무관하게 모두 같은 모양이다."""

    ref: str
    label: str
    x: float
    y: float
    w: float
    h: float
    checked: bool  # 이번 라운드에 조사함
    checkedBefore: bool  # 지난 라운드에 조사한 적 있음
    puzzleRef: str | None = None  # 내가 발견한 퍼즐이 걸린 오브젝트에만
    result: ObjectResultDTO | None = None  # checked 일 때만


class LocationDetailDTO(DTO):
    image: ImageDTO | None = None
    objectsLeft: int
    objects: list[HotspotDTO]


class InvestigationLocationDTO(DTO):
    id: str
    name: str
    description: str
    image: ImageDTO | None = None  # 미리보기(공개)
    visited: bool  # location 모드: 이번 라운드에 이 장소를 골랐다
    cards: list[SealedCardDTO] | None = None  # evidence 모드에서만. location 모드는 고르기 전에 증거 정보가 전혀 나가지 않는다.
    mapArea: AreaDTO | None = None  # hotspot 모드: 평면도 위 영역
    detail: LocationDetailDTO | None = None  # hotspot 모드: 이번 라운드에 들어간 장소만


class InvestigationDTO(DTO):
    mode: Literal["evidence", "location", "hotspot"]
    chargesTotal: int
    chargesLeft: int
    locations: list[InvestigationLocationDTO]
    objectsPerLocation: int | None = None  # hotspot 모드
    roundNo: int | None = None  # hotspot 모드: 몇 번째 수사 라운드인가 (1부터)
    siteMap: ImageDTO | None = None  # hotspot 모드: 평면도


class PuzzleInputDTO(DTO):
    type: Literal["digits", "text"]
    length: int | None = None


class PuzzleDTO(DTO):
    """내가 발견한 퍼즐. 정답·해설·열지 않은 힌트·풀기 전 보상은 어떤 필드에도 담지 않는다."""

    ref: str
    title: str
    locationName: str
    objectName: str
    solved: bool
    canSolve: bool
    viewable: bool
    prompt: list[str] | None = None
    image: ImageDTO | None = None
    input: PuzzleInputDTO | None = None
    hints: list[str] | None = None
    hintsLeft: int
    retryAfterSec: int | None = None
    rewardRefs: list[str]


class PuzzleRewardDTO(DTO):
    ref: str
    title: str


class PuzzleRecordDTO(DTO):
    """게임 종료(FINISHED) 후에만."""

    title: str
    locationName: str
    objectName: str
    prompt: list[str]
    image: ImageDTO | None = None
    answers: list[str]
    explanation: list[str]
    discoveredBy: list[str]
    solvedBy: list[str]
    rewards: list[PuzzleRewardDTO]


class LogEntryDTO(DTO):
    playerId: str
    name: str  # 인물 이름 (닉네임)
    locations: list[str]  # 장소 이름. 오브젝트·증거·시각은 담지 않는다


class LogRoundDTO(DTO):
    roundIndex: int
    roundTitle: str
    entries: list[LogEntryDTO]


# ───────────────────────── 진행 ─────────────────────────


class ReadyMemberDTO(DTO):
    characterId: str
    ready: bool  # 진행에 동의했는가 (공개 정보: 범인·일반 용의자 모두 동일)
    connected: bool  # 접속이 끊긴 참가자는 자동 동의로 치지 않는다


class RoundReadyDTO(DTO):
    """착석한 참가자 기준. requiredCount 생략 시 전원 동의가 필요하다."""

    you: bool
    count: int
    total: int
    members: list[ReadyMemberDTO]
    requiredCount: int | None = None


class RoundImageDTO(DTO):
    roundId: str
    image: ImageDTO


class ImagesDTO(DTO):
    victimPortrait: ImageDTO | None = None
    briefing: ImageDTO | None = None
    siteMap: ImageDTO | None = None
    rounds: list[RoundImageDTO] | None = None  # 시작된 라운드의 이미지 (지난 라운드 포함)
    scene: ImageDTO | None = None  # 도달한 `scene` 라운드의 사건 현장 이미지 (rounds 에도 같은 항목이 있다)


class VoteDTO(DTO):
    voteRound: Literal[1, 2]
    candidates: list[str]  # 내가 고를 수 있는 캐릭터 ID (자기 자신 제외)
    youVoted: bool
    youTarget: str | None = None  # 내 선택 (본인에게만). 기권이면 youVoted=True 에 youTarget 없음
    votedCount: int  # 제출한 사람 수 (누가 누구에게인지는 결과 공개 전까지 비공개)
    total: int


# ───────────────────────── 결과 ─────────────────────────


class VoteCountDTO(DTO):
    characterId: str
    count: int


class BallotDTO(DTO):
    voterId: str  # 캐릭터 ID
    targetId: str | None = None  # None = 기권


class KeyEvidenceDTO(DTO):
    title: str
    explanation: str


class TimelineEntryDTO(DTO):
    time: str
    text: str


class EndingDTO(DTO):
    characterId: str
    text: str
    image: ImageDTO | None = None


class CharacterSecretDTO(DTO):
    """작가가 종료 후 공개용으로 쓴 인물 해설 (역할 대본이 아니다)."""

    characterId: str
    secrets: list[str]
    relationships: list[str]
    motive: str | None = None
    notes: list[str]


class EvidenceRecordItemDTO(DTO):
    """종료 후 전체 증거 기록의 한 항목. 분류·해설은 작가가 `solution.evidenceNotes` 에 공개용으로 쓴 것만."""

    ref: str
    title: str
    type: Literal["text", "image", "chat", "record"]
    locationName: str
    rounds: list[str]  # 발견할 수 있던 라운드 제목
    status: Literal["shared", "unshared", "auto", "missed"]
    content: EvidenceContentDTO
    meaning: str | None = None
    category: Literal["decisive", "connective", "alibi", "red_herring", "macguffin", "narrative"] | None = None
    explanation: str | None = None  # solution.keyEvidence 해설
    links: list[str]  # 연결된 증거 ref
    foundBy: list[str]  # 직접 조사해 찾은 사람 (좌석 순)
    objectName: str | None = None  # hotspot 라운드의 증거가 있던 오브젝트


class EvidenceRecordDTO(DTO):
    total: int
    found: int  # 누군가 직접 조사
    autoRevealed: int  # 아무도 조사하지 않았지만 자동 공개
    missed: int
    items: list[EvidenceRecordItemDTO]


class TruthDTO(DTO):
    """결과 공개 4단계가 끝나 FINISHED 가 된 뒤에만."""

    motive: str
    story: list[str]
    timeline: list[TimelineEntryDTO]
    keyEvidence: list[KeyEvidenceDTO]
    endings: list[EndingDTO]
    truthImage: ImageDTO | None = None
    characterSecrets: list[CharacterSecretDTO] | None = None
    evidenceRecord: EvidenceRecordDTO | None = None
    puzzles: list[PuzzleRecordDTO] | None = None  # 퍼즐이 있는 시나리오만


class ResultDTO(DTO):
    """RESULT 단계는 revealStep 까지만, FINISHED 는 전부.
    step>=1 counts·(revealVoters 이면 ballots), step>=2 accusedId(동률 재투표 실패 시 없음), step>=3 culpritId, step>=4 winner.
    """

    step: int
    final: bool
    counts: list[VoteCountDTO] | None = None
    ballots: list[BallotDTO] | None = None
    accusedId: str | None = None
    culpritId: str | None = None
    winner: Literal["suspects", "culprit"] | None = None
    truth: TruthDTO | None = None


# ───────────────────────── 개인 수사 기록 (본인 전용, WS·공용 상태에 포함하지 않음) ─────────────────────────


class EvidenceMemoDTO(DTO):
    ref: str
    text: str


class BoardDTO(DTO):
    """GET/POST /rooms/{code}/me/board|notes|star|suspect 의 응답. 본인에게만. 별표·메모·임시 지목은 플레이어 본인의 판단일 뿐이다."""

    note: str
    noteRev: int
    suspectId: str | None = None  # 개인 임시 지목 (None = 보류). 최종 투표와 독립
    starred: list[str]  # 별표한 증거 ref (개인 증거함 + 열람 가능한 공용 증거)
    memos: list[EvidenceMemoDTO]  # 증거별 내 메모
