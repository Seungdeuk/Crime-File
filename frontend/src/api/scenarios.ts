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
  if (typeof m === 'string') {
    const value = m.trim()
    return value && !value.endsWith('분') ? value + '분' : value
  }
  if (typeof m === 'number') return m > 0 ? m + '분' : ''
  if (m?.min && m.max) return m.min + '~' + m.max + '분'
  return m?.min ? m.min + '분' : ''
}

/** 기존 세 등급과 숫자 별칭의 뜻을 보존한다. 별 개수는 표시용이다. */
const levels = ['입문', '초급', '중급', '고급', '전문가'] as const
const grades = new Map<string, number>([
  ['intro', 1],
  ['beginner', 2], ['easy', 2], ['1', 2],
  ['intermediate', 3], ['normal', 3], ['medium', 3], ['2', 3],
  ['advanced', 4], ['hard', 4], ['3', 4],
  ['expert', 5],
])

export function difficultyGrade(d: ScenarioSummaryDTO['difficulty']) {
  const key = String(d ?? '').trim().toLowerCase()
  if (!key) return null
  const stars = grades.get(key) ?? 0
  return { stars, label: levels[stars - 1] ?? '미정' }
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
