import { useCallback, useState } from 'react'
import type { EvidenceCardDTO } from '../api/types.ts'
import { Button, Card, Sheet } from '../ui/index.tsx'
import { SecondsGroup, Tm } from '../ui/TimeText.tsx'
import { EvidenceDetail } from './EvidenceDetail.tsx'
import { evidenceTitle, mentionsPerson } from './evidenceUtils.ts'

interface Event {
  card: EvidenceCardDTO
  time: string
  order: number
  source: string
  text: string
}

// 한 줄에 여러 시각이 있으면 첫 시각을 정렬 기준으로만 쓴다. 장소·날짜·행위자는 추정하지 않는다.
const clock = /(?<![\d:])(?:(오전|오후|새벽|아침|낮|저녁|밤)\s*)?([01]?\d|2[0-3])(?::([0-5]\d)(?::([0-5]\d))?|시(?:\s*(\d{1,2})분|(반))?)(?![\d:]|간)/

/** 타임라인은 현재 열린 증거 문구의 색인이다. 정답·역할 대본·비공개 행적을 읽지 않는다. */
function evidenceEvents(cards: EvidenceCardDTO[], person = '') {
  const entries: Event[] = []
  for (const card of cards) {
    const k = card.content
    if (k.interaction === 'restore') continue
    const add = (text: string, source: string, stamp?: string | null) => {
      if (person && !mentionsPerson([card.title, k.heading, text].join('\n'), person)) return
      const match = clock.exec(stamp || text)
      if (!match) return
      const [time, period, hours, mins, seconds, minutes, half] = match
      let h = Number(hours)
      const m = Number(mins ?? minutes ?? (half ? 30 : 0))
      if (m >= 60 || (period && h > 12)) return
      if (period) {
        if (h === 12) h = 0
        if (['오후', '낮', '저녁', '밤'].includes(period) && !(period === '밤' && h === 0)) h += 12
      }
      entries.push({ card, time, order: h * 3600 + m * 60 + Number(seconds ?? 0), source, text })
    }
    for (const line of k.lines ?? []) add(line, card.type === 'record' ? '자료 기록' : '진술·서술')
    for (const paragraph of k.paragraphs ?? []) {
      for (const line of paragraph.split('\n')) add(line, '진술·서술')
    }
    for (const msg of k.messages ?? []) {
      add(`${msg.sender} · ${msg.text}`, msg.time ? '전송 시각 · 대화' : '대화 속 진술', msg.time)
    }
    if (k.caption) add(k.caption, '그림 설명')
    for (const line of k.transcript?.split('\n') ?? []) add(line, '판독 기록')
  }
  return entries.sort((a, b) => a.order - b.order)
}

export function EvidenceTimeline({ cards, person, token }: { cards: EvidenceCardDTO[]; person: string; token: string }) {
  const [selected, select] = useState<string | null>(null)
  const close = useCallback(() => select(null), [])
  const events = evidenceEvents(cards, person)
  const active = events.find(e => e.card.ref === selected)?.card
  return (
    <Card className="eb-zone" aria-label="사건 타임라인">
      <h3 className="eb-zone-title">사건 타임라인</h3>
      <p className="eb-note-hint">열람한 단서에서 시각이 나온 부분을 시간순으로 모았습니다. 날짜는 원문에서 확인하세요. 전송 기록은 메시지를 보낸 시각만 보여 줍니다. 진술 내용은 별도 확인이 필요합니다.</p>
      {!events.length && <p className="eb-empty">조건에 맞는 시각 기록이 없습니다. 새로 열람할 수 있는 단서가 생기면 여기에 반영됩니다.</p>}
      <SecondsGroup source={events.map(e => [e.time, e.text])}>
        <ol className="eb-timeline">
          {events.map(({ card, time, source, text }, index) => (
            <li key={index}>
              <div className="eb-when"><strong><Tm text={time} /></strong> {source}</div>
              <p><Tm text={text} /></p>
              <Button small onClick={() => select(card.ref)}>원문 열기 · <Tm text={evidenceTitle(card)} /></Button>
            </li>
          ))}
        </ol>
      </SecondsGroup>
      <Sheet open={!!active} title={active ? evidenceTitle(active) : '증거 원문'} onClose={close}>
        {active && <EvidenceDetail key={active.ref} card={active} token={token} />}
      </Sheet>
    </Card>
  )
}
