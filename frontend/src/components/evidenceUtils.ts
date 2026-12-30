import type { EvidenceCardDTO, StateDTO } from '../api/types.ts'
import type { ViewerImage } from './ImageViewer.tsx'

/** 이미지 증거 → 뷰어 입력. alt 는 서버가 준 alt, 없으면 캡션, 없으면 제목(경로·ID 아님). */
export function cardImages(c: Pick<EvidenceCardDTO, 'title' | 'content'>): ViewerImage[] {
  const im = c.content.image
  if (!im) return []
  return [{ url: im.url, alt: im.alt ?? c.content.caption ?? c.title, transcript: c.content.transcript ?? null }]
}

/** 기록 한 줄을 표 칸으로: 탭 또는 " | " 로 나뉘어 있으면 여러 칸, 아니면 한 칸. */
export function splitRecordLine(line: string): string[] {
  const cells = line.split(/\t| \| /).map((s) => s.trim())
  return cells.filter(Boolean).length > 1 ? cells : [line]
}

const TIME = /^(?:\d{1,4}[./-]\d{1,2}(?:[./-]\d{1,2})?\.?\s+)?(?:(?:오전|오후|새벽|아침|낮|저녁|밤)\s*)?(?:\d{1,2}:\d{2}(?::\d{2})?|\d{1,2}시(?:\s?(?:\d{1,2}분|반))?)(?:경|쯤)?/

/**
 * 모든 줄이 "시각 + 항목" 이면 [시각, 항목…] 행들, 아니면 null. 글자는 바꾸지 않고 칸만 나눈다
 * (칸 구분으로 쓰는 것은 공백·탭·" | " 뿐이고, "21:00 ~ 21:30" 같은 구간은 나누지 않는다).
 */
export function timedRows(lines: string[]): string[][] | null {
  const rows: string[][] = []
  for (const line of lines) {
    const cells = splitRecordLine(line)
    if (cells.length > 1) {
      if (TIME.exec(cells[0])?.[0] !== cells[0]) return null
      rows.push(cells)
      continue
    }
    const time = TIME.exec(line)?.[0]
    const rest = time ? /^\s+(?![~\-–—])(\S[\s\S]*)$/.exec(line.slice(time.length)) : null
    if (!time || !rest) return null
    rows.push([time, rest[1]])
  }
  return rows.length > 0 ? rows : null
}

/** 카드에 보이는 글을 소문자로 모은 검색 대상. 형식과 무관하게 구조만 본다. */
export function searchText(c: EvidenceCardDTO): string {
  const k = c.content
  const parts: string[] = [c.title, c.locationName]
  if (k.interaction === 'restore') return parts.join(' ').toLowerCase()
  parts.push(...(k.paragraphs ?? []), ...(k.lines ?? []))
  if (k.messages?.length) parts.push(...(k.participants ?? []))
  if (k.heading) parts.push(k.heading)
  if (k.caption) parts.push(k.caption)
  if (k.transcript) parts.push(k.transcript)
  for (const m of k.messages ?? []) parts.push(m.sender, m.text)
  return parts.join('\n').toLowerCase()
}

/** 제목에 붙은 서류 번호는 자료 표기로 확인한다. 의미 있는 숫자나 본문은 바꾸지 않는다. */
export function evidenceTitle(card: EvidenceCardDTO): string {
  const clean = (title: string) => title.trim()
    .replace(/^(?:\[?[A-Z]{1,4}-\d+\]?)(?:$|[\s·:–—-]+)/, '')
    .replace(/\s+[[(][A-Z]{1,4}-\d+[\])]$/, '')
    .trim()
  return clean(card.title) || clean(card.content.heading ?? '') || `${card.locationName}에서 발견한 자료`
}

/** 어떤 개인 메모나 숨겨진 태그도 검색하지 않는다. 공개 이름이 실제 자료에 나온 경우만 연결한다. */
export function mentionsPerson(text: string, name: string): boolean {
  if (!name.trim()) return false
  const word = name.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`(?<![\\p{L}\\p{N}_])${word}(?=(?:씨|님)?(?:은|는|이|가|의|을|를|에게서?|한테|께|와|과|도|만|에|로|으로|부터|까지|이라고|라고)?(?:[^\\p{L}\\p{N}_]|$))`, 'iu').test(text)
}

export function relatedEvidence(state: StateDTO, characterId: string): EvidenceCardDTO[] {
  const name = state.players.find(p => p.characterId === characterId)?.publicName
  if (!name || !state.evidence) return []
  const cards = [...state.evidence.mine, ...state.evidence.shared]
  return [...new Map(cards.filter(card => mentionsPerson(searchText(card), name)).map(card => [card.ref, card])).values()]
}

/** 임의로 줄이거나 해석하지 않고 원문의 첫 단위만 발췌한다. */
export function evidenceExcerpt(card: EvidenceCardDTO): string {
  const k = card.content
  const first = k.messages?.[0]
  return k.caption || k.paragraphs?.[0] || k.lines?.[0] || k.transcript?.split('\n')[0] ||
    (first ? [first.time, first.sender, first.text].filter(Boolean).join(' · ') : '') || k.heading || ''
}
