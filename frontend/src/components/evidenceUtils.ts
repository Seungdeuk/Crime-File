import type { EvidenceCardDTO } from '../api/types.ts'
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
  parts.push(...(k.paragraphs ?? []), ...(k.lines ?? []), ...(k.participants ?? []))
  if (k.heading) parts.push(k.heading)
  if (k.caption) parts.push(k.caption)
  if (k.transcript) parts.push(k.transcript)
  for (const m of k.messages ?? []) parts.push(m.sender, m.text)
  return parts.join('\n').toLowerCase()
}
