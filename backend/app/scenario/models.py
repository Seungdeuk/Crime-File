"""시나리오 데이터 모델 (Pydantic v2) — 시나리오 형식의 **유일한 정의**.

- 모든 모델은 알 수 없는 필드를 거부한다 (extra="forbid").
- JSON Schema(docs/*.schema.json)와 필드 레퍼런스(docs/SCENARIO_GUIDE.md)는 이 파일에서 자동 생성한다.
- 여기서는 '필드 하나하나의 형식'만 검사한다. 참조 무결성(ID가 실제로 있는지 등)은 checks.py 가
  병합이 끝난 ResolvedVariant 를 대상으로 검사한다.
"""
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

ID_PATTERN = r"^[a-z0-9][a-z0-9-]{0,47}$"
SUPPORTED_PLAYER_COUNTS = (4, 5, 6)

# 문자열 별칭 (JSON Schema 에 제약이 그대로 드러나도록 Annotated 사용)
Id = Annotated[str, Field(pattern=ID_PATTERN, description="소문자 영문/숫자/하이픈, 최대 48자. 예: `owner`, `r-inv1`")]
Text = Annotated[str, Field(min_length=1)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Difficulty(str, Enum):
    beginner = "beginner"
    intermediate = "intermediate"
    advanced = "advanced"


class RoundType(str, Enum):
    role_read = "role_read"
    briefing = "briefing"
    introduction = "introduction"
    scene = "scene"
    investigation = "investigation"
    discussion = "discussion"
    vote = "vote"


class AdvanceMode(str, Enum):
    timer = "timer"
    all_ready = "all_ready"


class InvestigationMode(str, Enum):
    evidence = "evidence"
    location = "location"
    hotspot = "hotspot"


class EvidenceKind(str, Enum):
    """증거 분류. `tags.kind` 로 쓴 값은 서버 전용이며 응답에 넣지 않는다. 종료 후 공개할 분류는 `solution.evidenceNotes` 에 따로 적는다."""

    decisive = "decisive"
    connective = "connective"
    alibi = "alibi"
    red_herring = "red_herring"
    macguffin = "macguffin"
    narrative = "narrative"


class EvidenceType(str, Enum):
    text = "text"
    image = "image"
    chat = "chat"
    record = "record"


# ───────────────────────── 공통 정의 (scenario.json) ─────────────────────────


class EstimatedMinutes(Strict):
    min: int = Field(ge=1, le=600, description="예상 최소 플레이 시간(분)")
    max: int = Field(ge=1, le=600, description="예상 최대 플레이 시간(분). `min` 이상이어야 한다.")


class Options(Strict):
    revealVoters: bool = Field(True, description="결과 공개 시 누가 누구에게 투표했는지도 공개할지 여부")
    revoteDiscussionSec: int = Field(90, ge=10, le=900, description="동률일 때 재토론 시간(초)")
    revoteSec: int = Field(60, ge=10, le=600, description="재투표 제한 시간(초)")
    revealStepSec: int = Field(5, ge=1, le=60, description="결과 공개 1~4단계 각각의 표시 시간(초)")
    revealAllEvidenceAfterGame: bool = Field(False, description="`true`면 결과가 모두 공개된 뒤(게임 종료) 발견 여부와 상관없이 **모든 증거**의 원문·이미지·장소·라운드·해설을 열람할 수 있다. 게임 중에는 영향이 없다.")


_Pos = Annotated[float, Field(ge=0, lt=1)]
_Size = Annotated[float, Field(gt=0, le=1)]


class Area(Strict):
    """그림 위의 누르는 영역. 모두 **원본 그림 크기에 대한 비율**이다 (왼쪽 위가 0, 0). `x+w`, `y+h` 는 1 이하."""

    x: _Pos = Field(description="왼쪽 위 x (0~1)")
    y: _Pos = Field(description="왼쪽 위 y (0~1)")
    w: _Size = Field(description="너비 (0~1)")
    h: _Size = Field(description="높이 (0~1)")


class Hotspot(Area):
    """장소 상세 그림 위의 조사할 수 있는 오브젝트. 증거가 있든 없든 같은 방식으로 쓴다."""

    id: Id = Field(description="오브젝트 ID. 그 장소 안에서 유일. 증거의 `hotspotId` 가 참조한다. 정답을 암시하지 않는 이름을 쓴다.")
    label: Text = Field(description="화면에 보이는 오브젝트 이름. 그림에서 보이는 것을 중립적으로 부른다 (예: `서랍`).")
    note: Text | None = Field(None, description="조사했을 때만 보이는 객관적인 설명 (선택). 증거가 아닌 일반 소품에도 쓸 수 있다.")
    zoomImage: str | None = Field(None, description="조사했을 때만 보이는 확대 그림 (선택). `assets/` 기준, 반드시 `private/`으로 시작.")


class Location(Strict):
    id: Id = Field(description="장소 ID. 시나리오 안에서 유일.")
    name: Text = Field(description="화면에 표시되는 장소 이름")
    description: Text = Field(description="장소 설명 (조사 화면에 표시)")
    image: str | None = Field(None, description="장소 **미리보기** 이미지 경로(조사 전에도 보임, 단서를 담지 말 것). `assets/` 기준 상대경로이며 반드시 `public/`으로 시작. 예: `public/lane.png`")
    detailImage: str | None = Field(None, description="장소 **상세** 이미지 경로. 그 장소를 조사한 참가자에게만 보인다. `assets/` 기준, 반드시 `private/`으로 시작.")
    mapArea: Area | None = Field(None, description="평면도(`siteMap`)에서 이 장소를 누르는 영역. `hotspot` 방식 라운드의 장소에는 필수.")
    hotspots: list[Hotspot] = Field(default_factory=list, description="상세 그림 위의 오브젝트 목록. `hotspot` 방식 라운드의 장소에는 필수.")


class Character(Strict):
    """공통 캐릭터 풀의 **공개** 정보. 비공개 정보는 Variant 의 roles 에 둔다."""

    id: Id = Field(description="캐릭터 ID. 시나리오 안에서 유일.")
    name: Text = Field(description="캐릭터 이름")
    age: int = Field(ge=0, le=120, description="나이")
    job: Text = Field(description="직업")
    persona: Text = Field(description="성격 및 말투 (연기 가이드)")
    publicBio: Text = Field(description="모두에게 공개되는 자기소개")
    portrait: str | None = Field(None, description="캐릭터 이미지 경로. `assets/` 기준, 반드시 `public/`으로 시작.")
    victimTie: Text | None = Field(None, description="피해자와의 **공개** 관계 한 줄 (짧게, 선택). 게임 시작 후 모두에게 보인다. 비공개인 역할의 `relationToVictim` 과 별개이며 비밀을 쓰지 않는다.")


class Victim(Strict):
    """관계도 가운데에 놓는 피해자의 공개 정보. 게임 시작 후 모두에게 보인다."""

    name: Text = Field(description="피해자(사건의 피해 대상) 이름")
    intro: Text | None = Field(None, description="짧은 소개 (선택). 비밀을 쓰지 않는다.")


class CharacterPatch(Strict):
    """Variant 에서 공통 캐릭터의 공개 정보 일부를 덮어쓴다. 쓴 필드만 바뀐다. `id` 는 바꿀 수 없다."""

    name: Text | None = None
    age: int | None = Field(None, ge=0, le=120)
    job: Text | None = None
    persona: Text | None = None
    publicBio: Text | None = None
    portrait: str | None = None
    victimTie: Text | None = None


class Advance(Strict):
    mode: AdvanceMode = Field(
        AdvanceMode.timer,
        description="`timer`: 시간이 다 되면 다음으로. `all_ready`: 착석한 참가자 전원이 진행에 동의하면 시간 전에도 다음으로 (접속이 끊긴 참가자는 자동 동의 아님, 시간 상한은 항상 적용). `vote` 라운드는 `timer`만 가능.",
    )


class Investigation(Strict):
    mode: InvestigationMode = Field(
        InvestigationMode.evidence,
        description="`evidence`(생략 시 기본): 장소의 봉인된 증거 카드를 1장씩 열어본다. `location`: 장소를 고르면 그 장소의 해당 라운드 증거를 전부 본다. `hotspot`: 평면도에서 장소를 고른 뒤 상세 그림의 오브젝트를 하나씩 조사해 증거를 찾는다.",
    )
    charges: int | None = Field(None, ge=1, le=10, description="이 라운드에서 참가자 1명이 쓸 수 있는 조사 횟수. `evidence` 모드: 열어볼 증거 카드 수 (**필수**). `location`·`hotspot` 모드: 조사할 장소 수 (생략하면 **2**).")
    objectsPerLocation: int | None = Field(None, ge=1, le=10, description="`hotspot` 모드 전용: 고른 장소마다 조사할 수 있는 오브젝트 수 (생략하면 **3**).")
    locations: list[Id] = Field(min_length=1, description="이 라운드에서 조사할 수 있는 장소 ID 목록")

    @model_validator(mode="after")
    def _charges_default(self) -> "Investigation":
        # location 모드는 생략 시 2. 검증 후에는 항상 정수라서 엔진·해시는 명시한 2 와 생략을 구분하지 않는다.
        if self.charges is None:
            if self.mode in (InvestigationMode.location, InvestigationMode.hotspot):
                self.charges = 2
            else:
                raise ValueError("`evidence` 모드에서는 charges 가 필수입니다.")
        if self.mode == InvestigationMode.hotspot:
            if self.objectsPerLocation is None:
                self.objectsPerLocation = 3
        elif self.objectsPerLocation is not None:
            raise ValueError("objectsPerLocation 은 `hotspot` 모드에서만 씁니다.")
        return self


class Round(Strict):
    id: Id = Field(description="라운드 ID. 시나리오 안에서 유일. 증거·privateUpdates 가 이 ID를 참조한다.")
    type: RoundType = Field(description="라운드 유형. 엔진이 지원하는 값만 가능.")
    title: Text = Field(description="화면에 표시되는 라운드 이름")
    mcText: Text = Field(description="자동 MC 안내문 (라운드 시작 때 표시). 공통 사건 변화는 여기에 쓴다.")
    durationSec: int = Field(ge=5, le=3600, description="제한 시간(초). 모든 라운드에 필수이며 진행이 멈추지 않도록 하는 상한이다.")
    advance: Advance = Field(default_factory=Advance, description="라운드 진행 방식")
    image: str | None = Field(None, description="라운드 시작 때 보여줄 이미지 경로. `assets/` 기준, 반드시 `public/`으로 시작. `scene` 라운드에서는 이 그림이 '사건 현장' 이미지다(모두에게 공개되므로 수사로 얻을 단서를 담지 말 것).")
    investigation: Investigation | None = Field(None, description="`investigation` 유형 라운드에서만 필수, 그 외에는 쓰면 안 된다.")


class InvestigationPatch(Strict):
    charges: int | None = Field(None, ge=1, le=10)
    objectsPerLocation: int | None = Field(None, ge=1, le=10)
    locations: list[Id] | None = Field(None, min_length=1)


class AdvancePatch(Strict):
    mode: AdvanceMode | None = None


class RoundPatch(Strict):
    """Variant 에서 라운드의 일부 값을 덮어쓴다. 허용 필드는 아래뿐이며 `id`/`type`/`title` 은 바꿀 수 없다."""

    durationSec: int | None = Field(None, ge=5, le=3600)
    mcText: Text | None = None
    advance: AdvancePatch | None = None
    investigation: InvestigationPatch | None = None


class CaseRecord(Strict):
    """게임 중 "사건 기록" 화면에서 모든 참가자가 다시 볼 수 있는 공개 정보 (감식 결과, 공통 사건 정보). **비밀을 쓰지 말 것.**"""

    id: Id = Field(description="기록 ID. 공통 + Variant 를 합쳐 유일해야 한다.")
    title: Text = Field(description="제목 (예: `1차 감식 결과`)")
    paragraphs: list[Text] = Field(min_length=1, description="본문 문단")
    visibleFromRound: Id | None = Field(None, description="이 라운드가 시작되는 시점부터 공개. 생략하면 게임 시작부터.")


class Scenario(Strict):
    schemaVersion: Literal[1] = Field(description="스키마 버전. 현재 1 고정.")
    id: Id = Field(description="시나리오 ID. 폴더 이름과 같게 쓰는 것을 권장.")
    episode: int = Field(ge=0, description="에피소드 번호 (테스트용 예시는 0)")
    title: Text = Field(description="시나리오 제목")
    publicSynopsis: Text = Field(description="**공개용** 사건 소개. 시나리오 목록에 보이므로 범인·진상을 절대 쓰지 말 것.")
    genres: list[Text] = Field(min_length=1, description="장르 목록")
    difficulty: Difficulty = Field(description="추리 난이도")
    estimatedMinutes: EstimatedMinutes = Field(description="예상 플레이 시간")
    supportedPlayers: list[int] = Field(
        min_length=1,
        description="지원 인원. 4·5·6 중에서 고르며, 각 인원마다 `variants/<인원>.json` 파일이 정확히 하나씩 있어야 한다.",
    )
    props: list[Text] = Field(default_factory=list, description="게임 준비물")
    poster: str | None = Field(None, description="대표 이미지 경로. `assets/` 기준, 반드시 `public/`으로 시작. 없으면 기본 포스터 사용.")
    victimPortrait: str | None = Field(None, description="피해자 초상화 경로. 게임 시작 후 모두에게 보인다. `assets/` 기준, 반드시 `public/`으로 시작.")
    briefingImage: str | None = Field(None, description="사건 브리핑 이미지 경로. 게임 시작 후 모두에게 보인다. `assets/` 기준, 반드시 `public/`으로 시작.")
    siteMap: str | None = Field(None, description="전체 현장 배치도 경로. 게임 시작 후 모두에게 보인다(조사 전에도). 단서를 담지 말 것. `assets/` 기준, 반드시 `public/`으로 시작.")
    imageAlt: dict[str, Text] = Field(default_factory=dict, description="이미지 대체 텍스트. 키 = 이 파일(scenario.json)에 쓴 이미지 경로, 값 = 대체 텍스트. 화면 읽기·이미지 로딩 실패 시 표시된다.")
    rules: list[Text] = Field(min_length=1, description="화면에 표시되는 규칙 문구 목록")
    options: Options = Field(default_factory=Options, description="게임 옵션")
    locations: list[Location] = Field(min_length=1, description="조사 장소 목록")
    characters: list[Character] = Field(min_length=4, description="공통 캐릭터 풀 (Variant 의 cast 가 이 중에서 출연자를 고른다)")
    rounds: list[Round] = Field(min_length=2, description="라운드 목록 (진행 순서). `vote` 라운드는 정확히 1개이고 마지막이어야 한다.")
    caseRecords: list[CaseRecord] = Field(default_factory=list, description="모든 인원판에 공통인 공개 사건 기록(감식 결과 등). 선택.")
    version: Text | None = Field(None, description="작가가 적는 판 번호 (선택, 예: `1.0`). 시나리오 목록에 보인다. 방 고정은 이 값이 아니라 내용 해시로 한다.")
    victim: Victim | None = Field(None, description="관계도 가운데에 놓는 피해자 (선택). 게임 시작 후 모두에게 보인다. 초상화는 `victimPortrait`.")


class Announcement(Strict):
    """제작 예정 에피소드 카드 (`<id>/announcement.json`, `scenario.json` 이 없는 폴더). **전부 공개 정보**이며 방은 만들 수 없다."""

    id: Id = Field(description="에피소드 ID. 나중에 만들 시나리오 ID 와 같게 쓴다.")
    episode: int = Field(ge=0, description="에피소드 번호")
    title: Text = Field(description="제목")
    publicSynopsis: Text = Field(description="공개용 소개")
    genres: list[Text] = Field(default_factory=list, description="장르 목록 (선택)")
    difficulty: Difficulty | None = Field(None, description="추리 난이도 (선택)")
    estimatedMinutes: EstimatedMinutes | None = Field(None, description="예상 플레이 시간 (선택)")
    supportedPlayers: list[int] = Field(default_factory=list, description="지원 예정 인원 (선택, 4·5·6 중)")
    poster: str | None = Field(None, description="대표 이미지 경로 (선택). `assets/` 기준, 반드시 `public/`으로 시작.")


# ───────────────────────── Variant (variants/<인원>.json) ─────────────────────────


class Relation(Strict):
    to: Id = Field(description="관계 상대 캐릭터 ID (cast 안에 있어야 함, 자기 자신 불가)")
    text: Text = Field(description="관계 설명")
    public: bool = Field(False, description="`true`면 모든 참가자에게 공개되는 관계, `false`면 본인에게만 보임")
    label: Text | None = Field(None, description="관계도 선 위에 쓰는 짧은 설명 (선택). 공개 범위는 이 관계의 `public` 을 따른다.")


class PrivateUpdate(Strict):
    """특정 역할에게만, 지정 라운드가 시작된 뒤부터 열람되는 추가 정보 (중반 반전·스토리 전개용)."""

    id: Id = Field(description="역할 안에서 유일한 ID")
    visibleFromRound: Id = Field(description="이 라운드가 **시작되는 시점부터** 공개. 라운드 ID이며 `vote` 라운드는 불가.")
    title: Text = Field(description="제목")
    body: Text = Field(description="본문")
    image: str | None = Field(None, description="이 개인 정보에 딸린 이미지 경로. 해당 역할에게만 보인다. `assets/` 기준, 반드시 `private/`으로 시작.")


class RoleTimelineEntry(Strict):
    """본인이 아는 자기 행적 한 줄 (본인에게만 전달)."""

    time: Text = Field(description="시각 또는 시간대. 원고 표현 그대로 쓴다 (예: `18:40`, `리허설 직후`). 엔진은 해석·정렬하지 않는다.")
    place: Text | None = Field(None, description="장소 (아는 경우만)")
    text: Text = Field(description="직접 한 행동·겪은 일")
    met: list[Id] = Field(default_factory=list, description="그때 만난 인물의 캐릭터 ID (선택). cast 안에 있어야 하며 자기 자신은 쓸 수 없다. 본인에게만 전달.")


class Role(Strict):
    """출연자 1명의 **비공개** 역할 정보. 본인에게만 전달된다."""

    relationToVictim: Text = Field(description="피해자(사건의 피해 대상, 예: 사라진 물건의 주인)와의 관계")
    relations: list[Relation] = Field(default_factory=list, description="다른 출연자와의 관계")
    whereabouts: Text = Field(description="사건 당일 행적")
    knownFacts: list[Text] = Field(default_factory=list, description="본인만 알고 있는 사실")
    secrets: list[Text] = Field(default_factory=list, description="숨기고 싶은 비밀")
    goal: Text = Field(description="개인 목표 (MVP에서는 표시만 하며 점수에 반영하지 않음)")
    actingNotes: str = Field("", description="추가 연기 지침")
    isCulprit: bool = Field(description="범인 여부. Variant 전체에서 정확히 1명만 `true`.")
    firstLine: Text | None = Field(None, description="본인이 읽는 공개 소개 대사")
    publicAlibi: Text | None = Field(None, description="공개 가능한 사실 한 줄. 비밀이나 미공개 단서 제외")
    actionGuide: Text | None = Field(None, description="개인 행동 지침")
    culpritTip: Text | None = Field(None, description="범인 전용 방어 지침")
    culpritBrief: str | None = Field(None, description="범인에게만 제공되는 진상·행동 요령. **범인 역할은 필수, 그 외는 반드시 null/생략.**")
    privateUpdates: list[PrivateUpdate] = Field(default_factory=list, description="라운드 이후 추가로 공개되는 개인 정보 (선택)")
    summary: list[Text] = Field(default_factory=list, description="역할 화면 첫 장의 핵심 요약 (선택). 대본에 없는 사실을 넣지 않는다.")
    timeline: list[RoleTimelineEntry] = Field(default_factory=list, description="개인 행적 (선택, 적은 순서대로 표시)")
    heard: list[Text] = Field(default_factory=list, description="남에게 들은 사실 (선택)")
    guesses: list[Text] = Field(default_factory=list, description="본인의 추측 (선택)")
    unknowns: list[Text] = Field(default_factory=list, description="본인이 모르는 것 (선택)")
    answerGuide: str = Field("", description="말하기 지침 (선택). 범인·무고 모두 쓰는 칸이며 같은 위치에 표시된다.")
    fullScript: list[Text] = Field(default_factory=list, description="상세 대본 원문 문단 (선택)")


class EvidenceTags(Strict):
    """작성 보조용 태그. 린트에만 쓰이며 **클라이언트로 전송되지 않는다.**"""

    pointsTo: list[Id] = Field(default_factory=list, description="이 증거가 가리키는(의심하게 만드는) 캐릭터 ID들")
    kind: EvidenceKind | None = Field(None, description="증거 분류 (decisive/connective/alibi/red_herring/macguffin/narrative). 제작·검수용이며 플레이어에게 전달되지 않는다. 엔진은 분류나 비율을 강제하지 않는다.")


class _EvidenceBase(Strict):
    id: Id = Field(description="증거 ID. 이 Variant 안에서 유일.")
    title: Text = Field(description="증거 제목 (봉인된 카드에도 보임)")
    teaser: Text = Field(description="열어보기 전에 장소 화면에 보이는 짧은 힌트. **내용을 누설하지 말 것.**")
    locationId: Id = Field(description="발견되는 장소 ID")
    hotspotId: Id | None = Field(None, description="`hotspot` 모드: 이 증거가 나오는 오브젝트 ID (그 장소의 `hotspots`). `hotspot` 라운드에서 얻는 증거는 필수.")
    availableRounds: list[Id] = Field(min_length=1, description="조사할 수 있는 라운드 ID 목록 (모두 `investigation` 라운드여야 하고, 그 라운드의 조사 장소에 `locationId`가 포함되어야 함)")
    mandatory: bool = Field(False, description="`true`면 놓치더라도 `mandatoryRevealBy` 라운드가 끝날 때 자동으로 공용 증거함에 공개")
    mandatoryRevealBy: Id | None = Field(None, description="`mandatory`가 `true`일 때 필수. 이 라운드가 끝나면 자동 공개. 최종 토론 이후는 불가.")
    tags: EvidenceTags = Field(default_factory=EvidenceTags, description="작성 보조 태그 (린트용)")
    presentation: Literal["document", "receipt", "photo", "object", "letter"] | None = Field(None, description="화면 표현 힌트 (선택). 내용은 바꾸지 않는다. `document` 문서, `receipt` 영수증, `photo` 사진 틀, `object` 발견 물품, `letter` 편지·일기.")


class TextContent(Strict):
    paragraphs: list[Text] = Field(min_length=1, description="문단 목록")


class ImageContent(Strict):
    asset: str = Field(description="이미지 경로. `assets/` 기준, 반드시 `private/`으로 시작. 인증된 API로만 제공된다.")
    caption: Text = Field(description="이미지 설명")
    transcript: Text | None = Field(None, description="이미지 속 글자·내용을 옮겨 적은 판독 텍스트 (선택). 이미지를 못 보거나 읽기 어려울 때 함께 표시된다.")
    interaction: Literal["phone", "compare", "restore", "timeline", "audio"] | None = Field(
        None, description="획득 후 표시할 탐색 방식. 획득 및 공개 조건에는 영향을 주지 않는다.")
    assemblyHint: Text | None = Field(None, description="복원 완료 시 표시할 해당 증거의 보조 문구")
    listenOnly: bool | None = Field(None, description="녹음 설명과 원본 이미지 대신 시각만 전달")
    audio: Text | None = Field(None, description="audio 방식 전용. private/ 아래의 MP3 파일 (최대 5 MiB).")
    audioCaption: Text | None = Field(None, description="audio 방식 전용 자막. transcript에 연속해서 존재하는 원문.")

    @model_validator(mode="after")
    def validate_audio(self):
        if self.assemblyHint and self.interaction != "restore":
            raise ValueError("복원 증거만 보조 문구를 지원합니다.")
        if self.listenOnly and self.interaction != "audio":
            raise ValueError("음성 증거만 청취 전용으로 설정할 수 있습니다.")
        if self.interaction == "audio":
            if not self.audio or not self.audioCaption or not self.audioCaption.strip() or self.audioCaption not in (self.transcript or ""):
                raise ValueError("음성 증거에는 파일과 판독 원문에 포함된 자막이 필요합니다.")
        elif self.audio is not None or self.audioCaption is not None:
            raise ValueError("음성 파일과 자막은 audio 방식에서만 사용합니다.")
        return self


class ChatMessage(Strict):
    from_: Text = Field(alias="from", description="보낸 사람 이름")
    text: Text = Field(description="메시지 내용")
    time: str | None = Field(None, description="시각 표시 (예: `18:42`)")


class ChatContent(Strict):
    participants: list[Text] = Field(min_length=2, description="대화 참여자 이름")
    messages: list[ChatMessage] = Field(min_length=1, description="메시지 목록 (순서대로)")


class RecordContent(Strict):
    heading: Text = Field(description="문서 제목 (영수증, 통화 기록, 문자 등)")
    lines: list[Text] = Field(min_length=1, description="기록 줄 목록")


class TextEvidence(_EvidenceBase):
    type: Literal["text"]
    content: TextContent


class ImageEvidence(_EvidenceBase):
    type: Literal["image"]
    content: ImageContent


class ChatEvidence(_EvidenceBase):
    type: Literal["chat"]
    content: ChatContent


class RecordEvidence(_EvidenceBase):
    type: Literal["record"]
    content: RecordContent


Evidence = Annotated[
    Union[TextEvidence, ImageEvidence, ChatEvidence, RecordEvidence],
    Field(discriminator="type", description="증거. `type`에 따라 `content` 형식이 달라진다 (text / image / chat / record)."),
]


class PuzzleInput(Strict):
    type: Literal["digits", "text"] = Field(description="`digits` 숫자 자판, `text` 글자 입력")
    length: int | None = Field(None, ge=1, le=64, description="정답 자리 수 (선택). 쓰면 화면에 자리 수가 보여 힌트가 된다.")


class Puzzle(Strict):
    """`hotspot` 방식의 퍼즐형 증거 획득. 오브젝트를 조사하면 문제가 나오고, 맞히면 보상 증거를 얻는다. 정답·해설은 서버 전용."""

    id: Id = Field(description="퍼즐 ID. 이 Variant 안에서 유일.")
    locationId: Id = Field(description="퍼즐이 있는 장소 ID")
    hotspotId: Id = Field(description="퍼즐이 걸린 오브젝트 ID (그 장소의 `hotspots`). 한 오브젝트에 퍼즐 1개.")
    title: Text = Field(description="퍼즐 제목")
    prompt: list[Text] = Field(min_length=1, description="문제 글 (문단 목록)")
    image: str | None = Field(None, description="문제 그림 (선택). `assets/` 기준, 반드시 `private/`으로 시작. 발견한 사람에게만 보인다.")
    input: PuzzleInput = Field(description="입력 방식")
    answers: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(min_length=1, description="허용 정답 목록. NFKC·앞뒤 공백·연속 공백·영문 대소문자를 무시하고 비교한다.")
    ignoreSpaces: bool = Field(False, description="`true`면 비교할 때 모든 공백을 무시")
    discoverRounds: list[Id] = Field(min_length=1, description="조사로 발견할 수 있는 `hotspot` 수사 라운드 ID. 보상 증거의 `availableRounds` 와 같아야 한다.")
    solveRounds: list[Id] = Field(default_factory=list, description="정답을 낼 수 있는 수사 라운드 ID (생략 = `discoverRounds`)")
    discussionAccess: Literal["none", "view", "solve"] = Field("view", description="발견 뒤 토론 라운드에서: `none` 안 보임, `view` 다시 보기, `solve` 정답 제출 가능")
    hints: list[Text] = Field(default_factory=list, max_length=2, description="단계별 힌트 (최대 2개, 순서대로 연다)")
    previewEvidenceId: Id | None = Field(None, description="잠금 해제와 무관하게 같은 물건 조사로 얻는 기록 한 건. 보상과 구분하며 더 이른 조사에서도 얻을 수 있어야 한다.")
    rewards: list[Id] = Field(min_length=1, description="맞히면 받는 증거 ID. 퍼즐과 같은 장소·오브젝트여야 한다.")
    explanation: list[Text] = Field(min_length=1, description="풀이 해설 (게임 종료 후에만 공개)")


class TimelineEntry(Strict):
    time: Text = Field(description="시각 표시")
    text: Text = Field(description="그 시각에 실제로 일어난 일")


class KeyEvidence(Strict):
    evidenceId: Id = Field(description="이 Variant 의 증거 ID")
    explanation: Text = Field(description="이 증거가 사건을 푸는 데 왜 중요한지 해설")


class EvidenceNote(Strict):
    """게임 종료 후 "전체 증거 기록"에 보이는 증거 해설. `options.revealAllEvidenceAfterGame` 이 켜져 있어야 표시된다."""

    meaning: Text = Field(description="이 증거의 실제 의미")
    links: list[Id] = Field(default_factory=list, description="연결되는 다른 증거 ID (이 Variant 안)")
    category: EvidenceKind | None = Field(None, description="종료 후 **공개**할 분류 (decisive, red_herring 등). `tags.kind` 는 자동으로 공개되지 않으므로 보여주려면 여기에 적는다.")


class CharacterReveal(Strict):
    """게임 종료 후 모두에게 공개하려고 **작가가 따로 쓰는** 인물 해설. 역할 대본은 자동 공개되지 않는다."""

    secrets: list[Text] = Field(default_factory=list, description="공개할 비밀")
    relationships: list[Text] = Field(default_factory=list, description="숨겨진 관계")
    motive: Text | None = Field(None, description="실제 행동 동기")
    notes: list[Text] = Field(default_factory=list, description="사건 관련 해설")

    @model_validator(mode="after")
    def _not_empty(self) -> "CharacterReveal":
        if not (self.secrets or self.relationships or self.motive or self.notes):
            raise ValueError("secrets·relationships·motive·notes 중 하나는 써야 합니다.")
        return self


class Solution(Strict):
    """정답. 결과 공개 단계에서만 전달된다."""

    culpritId: Id = Field(description="범인 캐릭터 ID. `isCulprit: true`인 역할과 같아야 한다.")
    motive: Text = Field(description="범행 동기")
    truth: list[Text] = Field(min_length=1, description="사건의 전체 진상 (이야기 문단)")
    timeline: list[TimelineEntry] = Field(min_length=1, description="사건 당일 실제 시간표")
    keyEvidence: list[KeyEvidence] = Field(min_length=1, description="주요 증거 해설")
    endings: dict[Id, Text] = Field(description="캐릭터별 후일담. **cast 전원**에 대해 있어야 한다. 키 = 캐릭터 ID.")
    truthImage: str | None = Field(None, description="사건 진상 이미지 경로. 결과가 모두 공개된 뒤에만 보인다. `assets/` 기준, 반드시 `private/`으로 시작.")
    endingImages: dict[Id, str] = Field(default_factory=dict, description="캐릭터별 엔딩 이미지 경로 (선택). 키 = cast 캐릭터 ID, 값은 `private/` 경로. 결과가 모두 공개된 뒤에만 보인다.")
    evidenceNotes: dict[Id, EvidenceNote] = Field(default_factory=dict, description="종료 후 전체 증거 기록의 해설 (선택). 키 = 증거 ID.")
    characterReveals: dict[Id, CharacterReveal] = Field(default_factory=dict, description="종료 후 인물별 비밀 공개 (선택). 키 = 캐릭터 ID. 하나라도 쓰면 **cast 전원**에 대해 써야 한다.")


class Variant(Strict):
    players: int = Field(ge=4, le=6, description="이 Variant 의 인원 수. 파일 이름(`<인원>.json`)과 같아야 한다.")
    cast: list[Id] = Field(min_length=4, description="이 인원판의 출연자 ID 목록 (공통 캐릭터 풀에서 선택). 길이 = `players`.")
    characterPatches: dict[Id, CharacterPatch] = Field(default_factory=dict, description="출연자의 공개 정보 덮어쓰기 (선택). 키 = 캐릭터 ID (cast 안에 있어야 함).")
    roundPatches: dict[Id, RoundPatch] = Field(default_factory=dict, description="라운드 시간·조사 횟수 등 덮어쓰기 (선택). 키 = 라운드 ID.")
    roles: dict[Id, Role] = Field(description="출연자별 비공개 역할. **cast 전원**에 대해 있어야 한다. 키 = 캐릭터 ID.")
    evidence: list[Evidence] = Field(min_length=1, description="이 인원판의 증거 목록")
    imageAlt: dict[str, Text] = Field(default_factory=dict, description="이 파일(variants/<인원>.json)에 쓴 이미지 경로의 대체 텍스트. 키 = 이미지 경로, 값 = 대체 텍스트.")
    solution: Solution = Field(description="이 인원판의 정답")
    caseRecords: list[CaseRecord] = Field(default_factory=list, description="이 인원판에만 있는 공개 사건 기록 (공통 기록 뒤에 붙는다). 선택.")
    puzzles: list[Puzzle] = Field(default_factory=list, description="퍼즐형 증거 (선택, `hotspot` 방식 전용). 에피소드당 2~3개 권장.")


# ───────────────────────── 병합 결과 (엔진이 보는 유일한 형태) ─────────────────────────


class ResolvedCharacter(BaseModel):
    id: str
    name: str
    age: int
    job: str
    persona: str
    publicBio: str
    portrait: str | None
    victimTie: str | None = None
    role: Role


class ResolvedVariant(BaseModel):
    """공통 정의 + Variant 를 병합한 결과. 엔진·뷰는 이것만 사용한다."""

    scenarioId: str
    players: int
    options: Options
    locations: list[Location]
    rounds: list[Round]
    characters: list[ResolvedCharacter]  # cast 순서
    evidence: list[Evidence]
    solution: Solution
    victimPortrait: str | None = None
    briefingImage: str | None = None
    siteMap: str | None = None
    imageAlt: dict[str, str] = Field(default_factory=dict)  # 공통 + Variant 병합 (경로 → 대체 텍스트)
    caseRecords: list[CaseRecord] = Field(default_factory=list)  # 공통 + Variant
    puzzles: list[Puzzle] = Field(default_factory=list)
    victim: Victim | None = None
    hash: str

    def character(self, character_id: str) -> ResolvedCharacter:
        for c in self.characters:
            if c.id == character_id:
                return c
        raise KeyError(character_id)

    @property
    def cast(self) -> list[str]:
        return [c.id for c in self.characters]
