import { messageMode } from './messageMode.ts'
import { useContext, useState } from 'react'
import type { EvidenceCardDTO } from '../api/types.ts'
import { Tm } from '../ui/TimeText.tsx'
import { trimSeconds } from '../ui/time.ts'
import { PhoneDesk } from './PhoneDesk.tsx'
import { CompareDesk } from './CompareDesk.tsx'
import { VisibleCards } from './visibleCards.ts'
import './investigationDesk.css'

function chronological(rows: string[]) {
  const notes: string[] = []
  const events: { at: string; text: string }[] = []
  for (const source of rows) {
    const line = source.replace(/^\s*•\s*/, '')
    const pair = line.match(/^(\d{1,2}:\d\d)\s+(.+?)\s+(\S+ 통로 진입|통로로 들어감),\s*(\d{1,2}:\d\d)\s+(돌아나옴.*)$/)
    if (pair) {
      const [, start, who, enter, end, leave] = pair
      events.push({ at: start, text: who + ' ' + enter }, { at: end, text: who + ' ' + leave })
      continue
    }
    const parts = line.split(/(?<=\.)\s+(?=\d{1,2}:\d\d\s)/)
    for (const part of parts) {
      const match = part.match(/^(\d{1,2}:\d\d)(?:\s+|(?=[~–-]))(.+)$/)
      if (match) events.push({ at: match[1], text: match[2] })
      else notes.push(part)
    }
  }
  return { notes, events: events.sort((a,b) => a.at.padStart(5,'0').localeCompare(b.at.padStart(5,'0'))) }
}

function Records({ rows }: { rows: string[] }) {
  const { notes, events } = chronological(rows)
  const [focus, mark] = useState(-1)
  return <section className="ie-device" aria-label="기록 탐색">
    <div className="ie-transport"><strong>전체 기록</strong><small>{events.length}개 시각</small></div>
    <ul className="ie-log">
      {events.map(({at,text},i) => <li key={i}>
        <button type="button" aria-pressed={focus === i} title="해당 기록 표시" onClick={() => mark(focus === i ? -1 : i)}>
          <time>{at}</time><span><Tm text={text} /></span>
        </button>
      </li>)}
      {notes.map((line,i) => <li key={'note'+i}><Tm text={line} /></li>)}
    </ul>
  </section>
}

export function InvestigationDesk({ card, token }: { card: EvidenceCardDTO; token: string }) {
  const cards = useContext(VisibleCards)
  const mode = messageMode(card.content)
  const rows = trimSeconds(card.content.transcript ?? '').split(/\r?\n/).filter(s => s.trim())
  if (!mode || mode === 'audio') return null
  return <>
    {mode === 'phone' && rows.length > 0 && <PhoneDesk rows={rows} />}
    {mode === 'timeline' && rows.length > 0 && <Records rows={rows} />}
    {mode !== 'phone' && <CompareDesk card={card} cards={cards} token={token} />}
  </>
}
