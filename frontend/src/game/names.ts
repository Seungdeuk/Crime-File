import type { PlayerDTO, StateDTO } from '../api/types.ts'

export function playerLabel(p: Pick<PlayerDTO, 'nickname' | 'publicName' | 'characterId'>): string {
  return p.characterId && p.publicName ? `${p.nickname}(${p.publicName})` : p.nickname
}

/** Character id -> display label via state.players (publicName + nickname). */
export function characterLabel(state: StateDTO, id: string | null | undefined): string {
  if (!id) return '기권'
  const p = state.players.find((x) => x.characterId === id)
  if (!p) return id
  const base = playerLabel(p)
  return p.playerId === state.you.playerId ? `${base} — 나` : base
}

export const PHASE_LABEL: Record<string, string> = {
  role_read: '역할 확인',
  briefing: '사건 브리핑',
  introduction: '인물 소개',
  scene: '사건 현장',
  investigation: '조사',
  discussion: '토론',
  midgame: '사건 전개',
  final_defense: '최종 변론',
  vote: '투표',
}

/** 상태 바·전환 안내에 쓰는 라운드 종류 이름 (재투표 단계 포함). */
export function phaseLabel(state: StateDTO): string {
  const phase = state.phase
  if (!phase) return ''
  if (phase.stage === 'revote') return '재투표'
  if (phase.stage === 'revote_discussion') return '재토론'
  return PHASE_LABEL[phase.type] ?? ''
}

export type ScreenKind =
  | 'role_read'
  | 'briefing'
  | 'introduction'
  | 'scene'
  | 'investigation'
  | 'discussion'
  | 'midgame'
  | 'final_defense'
  | 'vote'
  | 'other'

/** The screen to show while RUNNING. Revote stages override the round type. */
export function screenKind(state: StateDTO): ScreenKind {
  const phase = state.phase
  if (!phase) return 'other'
  if (phase.stage === 'revote') return 'vote'
  if (phase.stage === 'revote_discussion') return 'discussion'
  switch (phase.type) {
    case 'role_read':
    case 'briefing':
    case 'introduction':
    case 'scene':
    case 'investigation':
    case 'discussion':
    case 'midgame':
    case 'final_defense':
    case 'vote':
      return phase.type
    default:
      return 'other'
  }
}

/** The evidence board is offered from the investigation on, and after the game. */
export function boardAvailable(state: StateDTO): boolean {
  const s = state.room.status
  if (s === 'RESULT' || s === 'FINISHED') return true
  const k = screenKind(state)
  return k === 'investigation' || k === 'discussion' || k === 'midgame' || k === 'final_defense' || k === 'vote'
}

/** all_ready 라운드의 동의 버튼 이름 (Phase 7 계약 §2.3). */
const CONSENT_LABEL: Partial<Record<ScreenKind, string>> = {
  role_read: '역할 확인 완료',
  briefing: '브리핑 건너뛰기',
  introduction: '자기소개 마침',
  scene: '수사 시작',
  investigation: '조사 종료 동의',
  discussion: '토론 마침 동의',
  midgame: '사건 전개 확인',
  final_defense: '최종 변론 마침',
}

export function untimedOpening({ phase }: StateDTO): boolean {
  return !!phase && phase.stage === 'main' && phase.advanceMode === 'all_ready' &&
    phase.endsAt == null && !phase.paused &&
    ((phase.roundIndex === 0 && phase.type === 'briefing') ||
      (phase.roundIndex === 1 && phase.type === 'role_read'))
}

export function consentLabel(state: StateDTO): string {
  if (state.phase?.type === 'introduction' && state.phase.nextType === 'investigation') return '대화 마치고 조사 시작'
  if (untimedOpening(state) && state.phase?.type === 'briefing') return '브리핑 확인 완료'
  if (state.phase?.stage === 'revote_discussion') return '재토론 마치고 재투표'
  if (screenKind(state) === 'discussion') {
    if (state.phase?.nextType === 'investigation') return '단서 회의 완료'
    if (state.phase?.nextType === 'vote') return '최종 토론 완료'
  }
  return CONSENT_LABEL[screenKind(state)] ?? '진행 동의'
}

/** 미래 라운드의 이름이나 본문을 받지 않고 공개된 분류만 안내한다. */
export function nextStep(state: StateDTO): string {
  const p = state.phase
  if (!p || state.room.status !== 'RUNNING') return ''
  if (untimedOpening(state) && p.nextType === 'introduction') return '자기소개와 자유 대화'
  if (p.stage === 'revote') return '결과 발표'
  if (p.stage === 'revote_discussion') return '재투표'
  if (p.type === 'vote') return '결과 발표 · 동률 시 재토론'
  if (p.nextType === 'investigation' && p.investigationCount != null) return `${p.investigationCount + 1}차 조사`
  if (p.nextType === 'discussion') return p.roundCount === p.roundIndex + 3 ? '최종 토론' : '단서 회의'
  return p.nextType ? PHASE_LABEL[p.nextType] ?? '' : ''
}

const hasBatchim = (word: string): boolean => {
  const code = word.charCodeAt(word.length - 1) - 0xac00
  return code >= 0 && code <= 11171 && code % 28 !== 0
}

/** 받침이 있으면 '을', 없으면 '를'. */
export function objectParticle(word: string): '을' | '를' {
  return hasBatchim(word) ? '을' : '를'
}

/** 받침이 있으면 '이', 없으면 '가' (한글이 아니면 '가'). */
export function subjectParticle(word: string): '이' | '가' {
  return hasBatchim(word) ? '이' : '가'
}
