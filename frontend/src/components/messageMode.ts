import type { EvidenceContentDTO } from '../api/types.ts'

// 판독문 안에 독립적으로 전사된 대화만 대상으로 한다. 메모나 다른 자료에서 추정하지 않는다.
export function messageMode(c: EvidenceContentDTO) {
  if (c.interaction) return c.interaction
  const text = c.transcript ?? ''
  if (/^[^\n:]+ → [^\n:]+: /.test(text) || (/발신 메모/.test(text) && /\d+:\d+ '[^']+'/.test(text))) return 'phone'
  return undefined
}
