import { createContext, useContext } from 'react'

/** Phase 11 계약 §7: 화면의 문장 속 시각은 시:분까지만 보인다. 원문 데이터는 바꾸지 않는다. */
const SECONDS = /(^|[^\d:])(\d{1,2}:[0-5]\d):[0-5]\d(?![\d:])/g
const HAS_SECONDS = /(^|[^\d:])\d{1,2}:[0-5]\d:[0-5]\d(?![\d:])/

export function trimSeconds(text: string): string {
  return text.replace(SECONDS, '$1$2')
}

/** 문자열·배열·객체 안 어딘가에 `HH:mm:ss` 가 있는가. */
export function hasSeconds(value: unknown): boolean {
  if (typeof value === 'string') return HAS_SECONDS.test(value)
  if (Array.isArray(value)) return value.some(hasSeconds)
  if (value && typeof value === 'object') return Object.values(value).some(hasSeconds)
  return false
}

/** 줄 중간에서 끊기면 안 되는 시각·시간대. */
export const TIME_TOKEN = /((?:(?:오전|오후|새벽|밤) ?)?\d{1,2}:\d{2}(?::\d{2})?(?: ?[~∼〜–—-] ?\d{1,2}:\d{2}(?::\d{2})?)?|\d{1,2}시 \d{1,2}분)/

/** null: 바깥에 "초 단위 보기" 묶음이 없다. */
export const SecondsCtx = createContext<boolean | null>(null)

/** 속성(aria-label 등)에 쓰는 글자 변환. */
export function useTimeFormat(): (text: string) => string {
  const full = useContext(SecondsCtx) === true
  return (text) => (full ? text : trimSeconds(text))
}
