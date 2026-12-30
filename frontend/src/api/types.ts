// Mirrors docs/PHASE2_CONTRACT.md §4 / §7 / §8. Single source of API types.

export interface ApiErrorBody {
  error: { code: string; message: string }
}

export interface ConfigDTO {
  publicBaseUrl: string
}

export interface ScenarioSummaryDTO {
  id: string
  episode: string | number
  title: string
  publicSynopsis: string
  genres: string[]
  /** 제작 예정(coming_soon)은 null 일 수 있다 (Phase 11 계약 §2). */
  difficulty: string | number | null
  estimatedMinutes: number | string | { min?: number; max?: number } | null
  version?: string | null
  /** 없으면 플레이 가능으로 본다. */
  availability?: 'available' | 'coming_soon'
  supportedPlayers: number[]
  props: unknown
  rules: unknown
  /** 백엔드가 공개 포스터를 제공할 때만 true (`/api/scenarios/{id}/poster`). 없으면 없는 것으로 취급. */
  hasPoster?: boolean
}

export interface CreateRoomRequest {
  scenarioId: string
  players: number
  nickname: string
}

export interface CreateRoomResponse {
  roomCode: string
  playerId: string
  token: string
  seatNo: number
  joinUrl: string
  duplicate?: boolean
}

export interface PreviewDTO {
  status: string
  scenarioTitle: string
  targetPlayers: number
  joined: number
}

export interface JoinResponse {
  playerId: string
  token: string
  seatNo: number
  duplicate?: boolean
}

export interface RecoverResponse {
  playerId: string
  token: string
}

export interface RecoveryCodeResponse {
  recoveryCode: string
  expiresAt: number
}

export interface RoomInfo {
  code: string
  status: string
  scenarioId: string
  scenarioTitle: string
  targetPlayers: number
  joinUrl?: string
}

export interface YouDTO {
  playerId: string
  seatNo: number
  nickname: string
  isHost: boolean
  ready: boolean
  characterId?: string
}

export interface PlayerDTO {
  playerId: string
  seatNo: number
  nickname: string
  isHost: boolean
  ready: boolean
  connected: boolean
  // Public character info, only after start. Exact field names are an assumption
  // (contract §7 lists publicName, job, age, publicBio).
  characterId?: string
  publicName?: string
  publicAlibi?: string | null
  job?: string
  age?: number
  publicBio?: string
  publicRelations?: { to: string; text: string; label?: string | null }[]
  /** 피해자와의 공개 관계 한 줄 (Phase 11 계약 §3). 게임 시작 뒤에만. */
  victimTie?: string | null
  /** 용의자 초상화 (백엔드가 보내면 표시, 없으면 생략). */
  portrait?: ImageDTO | null
}

export interface PhaseDTO {
  roundIndex: number
  roundId: string
  type: string
  title: string
  mcText: string
  durationSec: number
  endsAt?: number | null
  stage: PhaseStage
  advanceMode: AdvanceMode
  /** 전체 라운드 수 (Phase 7 계약 §1.2). roundIndex 는 0 부터. */
  roundCount?: number
  /** 진행 안내용 분류와 현재까지 시작한 조사 수. 미래 제목·본문은 포함하지 않는다. */
  nextType?: string | null
  investigationCount?: number
  paused: boolean
  pausedRemainingMs?: number | null
}

export interface StateDTO {
  version: number
  serverTime: number
  room: RoomInfo
  you: YouDTO
  players: PlayerDTO[]
  phase?: PhaseDTO | null
  canStart?: boolean
  /** 게임 시작 뒤에만 (Phase 11 계약 §3). */
  victim?: VictimDTO | null
  images?: ImagesDTO | null
  roundReady?: RoundReadyDTO | null
  investigation?: InvestigationDTO | null
  evidence?: EvidenceBoxesDTO | null
  vote?: VoteDTO | null
  result?: ResultDTO | null
  /** 사건 기록 (Phase 6 계약 §2). 게임 시작 후에만 온다. */
  caseFile?: CaseFileDTO | null
  /** 끝난 수사 라운드의 장소 방문 기록 (Phase 8 계약 §3.2). hotspot 라운드를 쓰는 시나리오에서만 온다. */
  investigationLog?: InvestigationLogRoundDTO[] | null
  /** 내가 발견한 퍼즐 (퍼즐 계약 §4.1). 진행 중의 수사·토론 라운드에서만 오고, 없으면 키가 없다. */
  puzzles?: PuzzleDTO[] | null
}

export interface VictimDTO {
  name: string
  intro?: string | null
}

export interface PuzzleDTO {
  ref: string
  title: string
  locationName: string
  objectName: string
  solved: boolean
  /** 지금 정답·힌트를 보낼 수 있는가. */
  canSolve: boolean
  /** false 면 prompt·image·hints 가 없다. */
  viewable: boolean
  prompt?: string[] | null
  image?: ImageDTO | null
  input?: { type: 'digits' | 'text'; length?: number | null } | null
  /** 내가 연 힌트만. */
  hints?: string[] | null
  hintsLeft: number
  /** 제출 제한에 걸려 있을 때만. */
  retryAfterSec?: number | null
  /** 풀었을 때만 값이 있다. 본문은 evidence.mine 에서 ref 로 찾는다. */
  rewardRefs: string[]
}

/** 종료 후 퍼즐 기록 (퍼즐 계약 §4.3). */
export interface PuzzleRecordDTO {
  title: string
  locationName: string
  objectName: string
  prompt: string[]
  image?: ImageDTO | null
  answers: string[]
  explanation: string[]
  discoveredBy: string[]
  solvedBy: string[]
  rewards: { ref: string; title: string }[]
}

export interface InvestigationLogEntryDTO {
  playerId: string
  /** 인물 이름(닉네임). */
  name: string
  /** 장소 이름 (작성 순서). */
  locations: string[]
}

export interface InvestigationLogRoundDTO {
  roundIndex: number
  roundTitle: string
  entries: InvestigationLogEntryDTO[]
}

export interface CaseRecordDTO {
  title: string
  paragraphs: string[]
}

export interface CaseRoundDTO {
  roundIndex: number
  title: string
  mcText: string
}

export interface CaseFileDTO {
  synopsis: string
  rules: string[]
  records: CaseRecordDTO[]
  rounds: CaseRoundDTO[]
}

// ───── Phase 3 (mirrors backend/app/views/game_dto.py + state.py) ─────

/** Server values: status is uppercase; phase.type / stage are lowercase. */
export type RoomStatus = 'LOBBY' | 'RUNNING' | 'RESULT' | 'FINISHED' | 'ABORTED'
export type PhaseStage = 'main' | 'revote_discussion' | 'revote'
export type AdvanceMode = 'timer' | 'all_ready'

export interface ImageDTO {
  url: string
  alt?: string | null
}

export interface ChatMessageDTO {
  sender: string
  text: string
  time?: string | null
}

/** 증거 표현 힌트 (Phase 7 계약 §1.2). 없으면 기본 모양. */
export type EvidencePresentation = 'document' | 'receipt' | 'photo' | 'object' | 'letter'

export interface EvidenceContentDTO {
  interaction?: 'phone' | 'timeline' | 'compare' | 'restore' | 'audio' | null
  audioUrl?: string | null
  audioCaption?: string | null
  assemblyHint?: string | null
  presentation?: EvidencePresentation | null
  paragraphs?: string[] | null
  image?: ImageDTO | null
  caption?: string | null
  transcript?: string | null
  participants?: string[] | null
  messages?: ChatMessageDTO[] | null
  heading?: string | null
  lines?: string[] | null
}

export interface EvidenceCardDTO {
  ref: string
  title: string
  type: 'text' | 'image' | 'chat' | 'record'
  locationId: string
  locationName: string
  acquiredRound: string
  content: EvidenceContentDTO
  shared: boolean
}

export interface PlaceDTO {
  id: string
  name: string
  description: string
  image?: ImageDTO | null
  detailImage?: ImageDTO | null
}

export interface EvidenceBoxesDTO {
  mine: EvidenceCardDTO[]
  shared: EvidenceCardDTO[]
  places: PlaceDTO[]
}

export interface SealedCardDTO {
  ref: string
  title: string
  teaser: string
  opened: boolean
}

/** 원본 그림에 대한 비율 좌표 0~1 (Phase 8 계약 §1). */
export interface RectDTO {
  x: number
  y: number
  w: number
  h: number
}

export interface HotspotResultDTO {
  note?: string | null
  zoomImage?: ImageDTO | null
  /** 증거 내용은 `evidence.mine` 에서 ref 로 찾는다. */
  evidenceRefs: string[]
}

export interface HotspotObjectDTO extends RectDTO {
  ref: string
  label: string
  /** 이번 라운드에 조사함. */
  checked: boolean
  /** 지난 라운드에 조사한 적 있음 (본인만의 기록). */
  checkedBefore: boolean
  /** checked 일 때만 온다. */
  result?: HotspotResultDTO | null
  /** 내가 발견한 퍼즐이 걸린 오브젝트에만 온다 (라운드·checked 와 무관). */
  puzzleRef?: string | null
}

export interface HotspotDetailDTO {
  image?: ImageDTO | null
  objectsLeft: number
  objects: HotspotObjectDTO[]
}

export interface InvestigationLocationDTO {
  id: string
  name: string
  description: string
  image?: ImageDTO | null
  visited: boolean
  cards?: SealedCardDTO[] | null
  /** hotspot 방식 */
  mapArea?: RectDTO | null
  /** hotspot 방식: 이번 라운드에 입장한 장소에만 있다. */
  detail?: HotspotDetailDTO | null
}

export interface InvestigationDTO {
  mode: 'evidence' | 'location' | 'hotspot'
  /** hotspot 방식에서는 장소 횟수. */
  chargesTotal: number
  chargesLeft: number
  /** hotspot 방식 */
  objectsPerLocation?: number
  roundNo?: number
  siteMap?: ImageDTO | null
  locations: InvestigationLocationDTO[]
}

export interface ReadyMemberDTO {
  characterId: string
  ready: boolean
  connected: boolean
}

export interface RoundReadyDTO {
  requiredCount?: number | null
  you: boolean
  count: number
  total: number
  members: ReadyMemberDTO[]
}

export interface RoundImageDTO {
  roundId: string
  image: ImageDTO
}

export interface ImagesDTO {
  victimPortrait?: ImageDTO | null
  briefing?: ImageDTO | null
  siteMap?: ImageDTO | null
  rounds?: RoundImageDTO[] | null
  /** 사건 현장 이미지. `scene` 라운드에 도달하면 온다 (rounds 에도 같은 항목이 있다). */
  scene?: ImageDTO | null
}

export interface VoteDTO {
  voteRound: 1 | 2
  candidates: string[]
  youVoted: boolean
  youTarget?: string | null
  votedCount: number
  total: number
}

export interface VoteCountDTO {
  characterId: string
  count: number
}

export interface BallotDTO {
  voterId: string
  targetId?: string | null
}

export interface KeyEvidenceDTO {
  title: string
  explanation: string
}

export interface TimelineEntryDTO {
  time: string
  text: string
}

export interface EndingDTO {
  characterId: string
  text: string
  image?: ImageDTO | null
}

export interface TruthDTO {
  motive: string
  story: string[]
  timeline: TimelineEntryDTO[]
  keyEvidence: KeyEvidenceDTO[]
  endings: EndingDTO[]
  truthImage?: ImageDTO | null
  /** 아래 두 항목은 시나리오가 제공할 때만 온다 (Phase 6 계약 §4). */
  characterSecrets?: CharacterSecretDTO[] | null
  evidenceRecord?: EvidenceRecordDTO | null
  /** 퍼즐이 있는 시나리오만. */
  puzzles?: PuzzleRecordDTO[] | null
}

export interface CharacterSecretDTO {
  characterId: string
  secrets: string[]
  relationships: string[]
  motive?: string | null
  notes: string[]
}

export type EvidenceRecordStatus = 'shared' | 'unshared' | 'auto' | 'missed'

export interface EvidenceRecordItemDTO {
  ref: string
  title: string
  type: EvidenceCardDTO['type']
  locationName: string
  /** 조사할 수 있던 라운드의 제목. */
  rounds: string[]
  status: EvidenceRecordStatus
  content: EvidenceContentDTO
  meaning?: string | null
  category?: string | null
  explanation?: string | null
  /** 연결된 증거의 ref. 화면에는 제목만 쓴다. */
  links: string[]
  /** 찾은 사람 이름 (Phase 8 계약 §3.3). */
  foundBy?: string[] | null
  /** hotspot 에 연결된 증거의 오브젝트 이름. */
  objectName?: string | null
}

export interface EvidenceRecordDTO {
  total: number
  found: number
  autoRevealed: number
  missed: number
  items: EvidenceRecordItemDTO[]
}

export interface ResultDTO {
  step: number
  final: boolean
  counts?: VoteCountDTO[] | null
  ballots?: BallotDTO[] | null
  accusedId?: string | null
  culpritId?: string | null
  winner?: 'suspects' | 'culprit' | null
  truth?: TruthDTO | null
}

/** Body of every game POST: { duplicate, state }. */
export interface ActionResponse {
  duplicate?: boolean
  state: StateDTO
}

export interface DuplicateStateResponse {
  duplicate: true
  state: StateDTO
}

export interface RoleCharacterDTO {
  id: string
  name: string
  age: number
  job: string
  persona: string
  publicBio: string
}

export interface RoleRelationDTO {
  to: string
  text: string
  public?: boolean
  label?: string | null
}

export interface PrivateUpdateDTO {
  id: string
  title: string
  body: string
  image?: ImageDTO
}

export interface RoleTimelineDTO {
  /** 원고 표현 그대로의 문자열. */
  time: string
  place?: string | null
  text: string
  /** 그때 만난 인물 characterId (Phase 11 계약 §1). */
  met?: string[] | null
}

export interface RoleCardDTO {
  firstLine?: string
  actionGuide?: string
  culpritTip?: string
  publicAlibi?: string
  character: RoleCharacterDTO
  relationToVictim: string
  relations: RoleRelationDTO[]
  whereabouts: string
  knownFacts: string[]
  secrets: string[]
  goal: string
  actingNotes: string
  culpritBrief?: string
  privateUpdates: PrivateUpdateDTO[]
  // ── Phase 7 계약 §1.1: 값이 없으면 키 자체가 없다 ──
  summary?: string[] | null
  timeline?: RoleTimelineDTO[] | null
  heard?: string[] | null
  guesses?: string[] | null
  unknowns?: string[] | null
  answerGuide?: string | null
  fullScript?: string[] | null
}

export type WsServerMessage =
  | { type: 'state'; payload: StateDTO }
  | { type: 'ping' }
