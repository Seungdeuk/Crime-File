import { get } from './client.ts'
import type { ConfigDTO, ScenarioSummaryDTO } from './types.ts'

export async function fetchScenarios(): Promise<ScenarioSummaryDTO[]> {
  const sc = await get<ScenarioSummaryDTO[] | { scenarios: ScenarioSummaryDTO[] }>('/scenarios')
  return Array.isArray(sc) ? sc : sc.scenarios
}

export function fetchConfig(): Promise<ConfigDTO> {
  return get<ConfigDTO>('/config')
}

export function minutesText(m: ScenarioSummaryDTO['estimatedMinutes']): string {
  if (typeof m === 'number' || typeof m === 'string') return `${m}분`
  if (m && typeof m === 'object') {
    if (m.min !== undefined && m.max !== undefined) return `${m.min}~${m.max}분`
    if (m.min !== undefined) return `${m.min}분`
  }
  return ''
}

/** 서버 난이도 값(beginner 등, 또는 숫자)을 한글로. 모르는 값은 원문을 노출하지 않고 '미정' 으로 둔다. */
export function difficultyText(d: ScenarioSummaryDTO['difficulty'] | null | undefined): string {
  const key = typeof d === 'string' ? d.trim().toLowerCase() : d
  switch (key) {
    case 'beginner':
    case 'easy':
    case 1:
    case '1':
      return '초급'
    case 'intermediate':
    case 'normal':
    case 'medium':
    case 2:
    case '2':
      return '중급'
    case 'advanced':
    case 'hard':
    case 3:
    case '3':
      return '고급'
    default:
      return '미정'
  }
}

/** props/rules 처럼 서버가 unknown 으로 주는 값에서 문자열 목록만 꺼낸다 (공개용 필드). */
export function textList(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && x.trim() !== '').map((x) => x.trim()) : []
}

/** `availability` 가 없는 응답은 플레이 가능으로 본다. */
export const isComingSoon = (s: Pick<ScenarioSummaryDTO, 'availability'>): boolean => s.availability === 'coming_soon'

export function posterUrl(id: string): string {
  return `/api/scenarios/${encodeURIComponent(id)}/poster`
}
