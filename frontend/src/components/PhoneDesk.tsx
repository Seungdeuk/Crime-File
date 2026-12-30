import { useState } from 'react'
import './PhoneDesk.css'

type Message = { from: string; to: string; time: string; body: string }

function parseLine(line: string): Message {
  const cut = line.indexOf(': ')
  const head = cut < 0 ? '' : line.slice(0, cut)
  const time = head.match(/\((\d{1,2}:\d{2})\)$/)
  const [from = '', to = ''] = head.replace(/\s*\(\d{1,2}:\d{2}\)$/, '').split(/\s*→\s*/)
  return { from, to, time: time?.[1] ?? '', body: cut < 0 ? line : line.slice(cut + 2) }
}

function threads(lines: string[]) {
  const groups = new Map<string, (Message & { outgoing: boolean })[]>()
  const items = lines.map(parseLine)
  const directed = items.filter(m => m.to)
  const names = new Set(items.map(m => m.from))
  const paired = !directed.length && names.size === 2 && items.every(m => m.from && !m.time)
  // 여러 상대가 있으면 공통 참여자, 단일 대화 사본이면 첫 수신자 시점으로 읽는다.
  const owner = directed.length
    ? ['나', directed[0].to, directed[0].from].find(name => directed.every(m => m.to === name || m.from === name))
    : paired ? items.find(m => m.from !== items[0].from)?.from : undefined
  for (const item of items) {
    const outgoing = item.from === owner || item.from === '발송 예약'
    const peer = item.to ? (outgoing ? item.to : item.from)
      : paired ? items.find(m => m.from !== owner)?.from : item.from
    const id = peer || '메시지'
    const group = groups.get(id) ?? []
    group.push({ ...item, outgoing })
    groups.set(id, group)
  }
  return Array.from(groups, ([title, messages]) => ({ title, messages }))
}

function Signals() {
  return <div className="pd-status" aria-hidden="true">
    <svg width="25" height="12" viewBox="0 0 25 12" fill="currentColor">
      <rect x="1" y="8" width="3" height="4" rx="1"/><rect x="6" y="6" width="3" height="6" rx="1"/>
      <rect x="11" y="3" width="3" height="9" rx="1"/><rect x="16" width="3" height="12" rx="1"/>
    </svg>
    <i/>
    <svg width="41" height="12" viewBox="0 0 41 12" fill="currentColor">
      <path d="M0 4Q7 -2 14 4L12 6Q7 2 2 6ZM3 7Q7 4 11 7L9 9Q7 7 5 9ZM5.6 10Q7 8.5 8.4 10L7 12Z"/>
      <rect x="20" y="2" width="18" height="9" rx="2" fill="none" stroke="currentColor"/>
      <rect x="21.5" y="3.5" width="15" height="6" rx="1"/><path d="M39.5 5v3q2-1.5 0-3"/>
    </svg>
  </div>
}

export function PhoneDesk({ rows }: { rows: string[] }) {
  const lines = rows.map(line => line.trim().replace(/(\d{1,2}:\d{2}):\d{2}\b/g, '$1'))
  const calendar = lines.length > 1 && /^•/.test(lines[lines.length - 1]) && !lines[lines.length - 1].includes(': ')
  const directed = lines.some(line => line.includes(' → '))
  const records = lines.filter(line => directed && !line.includes(' → ') || line.includes('발신 메모'))
  const notes = records.filter(line => line.includes('메모'))
  const files = records.filter(line => !notes.includes(line))
  const chats = threads((calendar ? lines.slice(0, -1) : lines).filter(line => !records.includes(line)))
  const extra = calendar || records.length > 0
  const [page, show] = useState<'home' | 'messages' | 'calendar' | 'notes' | 'files'>(extra ? 'home' : 'messages')
  const [thread, select] = useState<number | null>(null)
  const [query, search] = useState('')
  const active = page === 'messages' ? chats[thread ?? -1] : undefined
  const filtered = chats.filter(c => [c.title, ...c.messages.flatMap(x => [x.time, x.body])].some(x => x.includes(query.trim())))
  function back() {
    if (active) select(null)
    else { search(''); show('home') }
  }
  return <section className="pd-shell" aria-label="휴대전화">
    <div className={'pd-display pd-' + page}>
      <Signals />
      {page === 'home' ? <div className="pd-launcher">
        {chats.length > 0 && <button type="button" onClick={() => show('messages')}>
          <svg viewBox="0 0 60 60" aria-hidden="true"><path fill="white" d="M30 10C4 10 1 36 17 44Q16 48 12 51Q20 51 25 47C60 52 62 10 30 10Z"/></svg>
          메시지
        </button>}
        {calendar && <button type="button" onClick={() => show('calendar')}>
          <svg viewBox="0 0 60 60" aria-hidden="true"><path fill="currentColor" d="M0 0H60V17H0Z"/>
            <path stroke="white" strokeWidth="3" strokeLinecap="round" d="M16 5V11M44 5V11"/>
            <path stroke="currentColor" strokeWidth="5" strokeLinecap="round" strokeDasharray="0 10" d="M15 27H47M15 37H47M15 47H47"/>
            <circle cx="35" cy="37" r="5" fill="currentColor"/>
          </svg>
          캘린더
        </button>}
        {files.length > 0 && <button type="button" className="pd-files" onClick={() => show('files')}>
          <svg viewBox="0 0 60 60" aria-hidden="true"><path fill="#77d4ff" d="M6 12h18l5 5h25v30H6Z"/><path fill="#fff" d="M9 20h42v20H9Z"/><path fill="#1586f1" d="M5 24h50v21q0 4-4 4H9q-4 0-4-4Z"/></svg>
          첨부 기록
        </button>}
        {notes.length > 0 && <button type="button" className="pd-notes" onClick={() => show('notes')}>
          <svg viewBox="0 0 60 60" aria-hidden="true"><path fill="#ffca33" d="M0 0H60V18H0Z"/><path stroke="#b4b6bb" strokeWidth="1.5" d="M6 26H54M6 36H54M6 46H54"/></svg>
          메모
        </button>}
      </div> : <>
        <div className="pd-top">
          {(active || extra) && <button type="button" onClick={back}>
            <span aria-hidden="true">‹</span>{active ? '목록' : '홈'}
          </button>}
          <b>{page === 'notes' ? '메모' : page === 'files' ? '첨부 기록' : page === 'calendar' ? '캘린더' : active ? '대화' : '메시지'}</b>
        </div>
        {page === 'notes' || page === 'files' ? <div className="pd-documents">
          {(page === 'notes' ? notes : files).map((line,i) => {
            const quotes = Array.from(line.matchAll(/(\d+:\d+) '([^']+)'/g))
            const cut = line.indexOf(': ')
            return <article key={i}>{quotes.length > 0
              ? <><b>{line.match(/(\S+ 발신 메모)/)?.[1] ?? '발신 메모'}</b>
                {quotes.map((m,j) => <p key={j}><time>{m[1]}</time>{m[2]}</p>)}</>
              : <>{cut > 0 && <b>{line.slice(0,cut)}</b>}<p>{cut > 0 ? line.slice(cut+2) : line}</p></>}
            </article>
          })}
        </div> : page === 'calendar' ? <div className="pd-event">
          <span>예정된 일정</span><div><b>출국 예정</b>{lines[lines.length - 1].replace(/^•\s*/, '')}</div>
        </div> : active ? <div className="pd-chat">
          <div className="pd-peer"><i aria-hidden="true">{active.title.charAt(0)}</i>{active.title}</div>
          {active.messages.map((msg, i) => <div key={i} className={msg.outgoing ? 'pd-reply' : ''}>
            {msg.time && <span>{msg.time}</span>}
            <div className="pd-bubble" aria-label={msg.outgoing ? '보낸 메시지' : '받은 메시지'}>{msg.body}</div>
          </div>)}
        </div> : <div className="pd-list">
          <input type="search" aria-label="메시지 검색" placeholder="메시지 검색" value={query} onChange={e => search(e.target.value)} />
          {filtered.length === 0 && <div>일치하는 메시지가 없습니다.</div>}
          {filtered.map(c => <button type="button" key={c.title} onClick={() => select(chats.indexOf(c))}>
            <i aria-hidden="true">{c.title.charAt(0)}</i>
            <span><b>{c.title}</b><span>{c.messages[c.messages.length - 1].body}</span></span>
            <span>{c.messages[0].time || (c.messages.length > 1 ? c.messages.length + '건' : '')} ›</span>
          </button>)}
        </div>}
      </>}
      {extra && page !== 'home' ? <button type="button" className="pd-bar" aria-label="홈 화면으로" onClick={() => { select(null); search(''); show('home') }} /> : <div className="pd-bar" />}
    </div>
  </section>
}
