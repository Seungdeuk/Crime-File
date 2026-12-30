import { useRestoration } from './useRestoration.ts'
import { messageMode } from './messageMode.ts'
import { useCallback, useState, useContext } from 'react'
import type { EvidenceCardDTO } from '../api/types.ts'
import { Button, Doc, Icon, Sheet } from '../ui/index.tsx'
import { SecondsCtx } from '../ui/time.ts'
import { Tm } from '../ui/TimeText.tsx'
import { NameText } from '../ui/NameHighlight.tsx'
import ImageViewer from './ImageViewer.tsx'
import { cardImages, evidenceExcerpt, evidenceTitle, splitRecordLine, timedRows } from './evidenceUtils.ts'
import { FactList } from './FactList.tsx'
import './board.css'
import { InvestigationDesk } from './InvestigationDesk.tsx'
import { VisibleCards } from './visibleCards.ts'
import { ListeningDesk } from './ListeningDesk.tsx'

/**
 * 증거 상세(종이 문서). 내용 형식별로 읽기 쉽게: 글(문단), 이미지(확대 뷰어+판독 텍스트), 대화(말풍선), 기록(표).
 * 형식 이름·내부 ID 는 화면에 쓰지 않는다. 표현 힌트(presentation)는 틀만 바꾸고 원문 글자는 그대로다.
 */
function Recordings({card,token}: {card: BodyCard;token:string}) {
  const visible = useContext(VisibleCards)
  const [picked, pick] = useState('')
  const available = [card, ...visible.filter(c => c.content.audioCaption && c.content.audioUrl && c.content.audioUrl !== card.content.audioUrl)]
  const selected = available.find(c => c.content.audioUrl === picked) ?? card
  return <>
    {available.length > 1 && <label>녹음 전환
      <select style={{maxWidth:'100%',minHeight:44}} value={selected.content.audioUrl ?? ''} onChange={e=>pick(e.target.value)}>
        {available.map(c=><option key={c.content.audioUrl} value={c.content.audioUrl ?? ''}>{c.title}</option>)}
      </select></label>}
    <ListeningDesk key={selected.content.audioUrl} url={selected.content.audioUrl!} token={token}
      caption={selected.content.audioCaption ? selected.content.transcript : undefined} />
  </>
}

export function EvidenceDetail({ card, token }: { card: EvidenceCardDTO; token: string }) {
  const [brief, setBrief] = useState(false)
  const [zoom, setZoom] = useState(false)
  const close = useCallback(() => setZoom(false), [])
  const k = card.content
  const title = evidenceTitle(card)
  const excerpt = k.image || k.interaction ? '' : evidenceExcerpt(card)
  const hasText = !k.image && !k.interaction && !!(k.heading || k.paragraphs?.length || k.lines?.length || k.messages?.length || k.transcript || k.caption)
  return (
    <SecondsCtx.Provider value={false}>
      {excerpt && (
        <Button small block aria-pressed={brief} onClick={() => setBrief(v => !v)}>
          {brief ? '전체 원문 보기' : '요약 보기'}
        </Button>
      )}
      <Doc>
        <p className="eb-doc-meta">
          발견 장소: <NameText text={card.locationName} /> · 획득 라운드: {card.acquiredRound}
        </p>
        {title !== card.title && <p className="eb-doc-meta">자료 표기 · <Tm text={card.title} /></p>}
        {brief && excerpt ? (
          <>
            <h4>요약 · 첫 항목 발췌</h4>
            <p><Tm text={excerpt} /></p>
          </>
        ) : <><InvestigationDesk key={card.ref} card={card} token={token} /><Original card={card} token={token} /></>}
      </Doc>
      {hasText && (
        <Button small block onClick={() => setZoom(true)}>
          <Icon name="zoomin" size={18} /> 글 크게 보기
        </Button>
      )}
      <Sheet open={zoom} onClose={close} title={title}>
        {/* 그림은 자체 확대 뷰어가 있으므로 글만 키운다 (같은 그림을 다시 받지 않는다). */}
        <Doc className="eb-zoom">
          <EvidenceBody card={card} token={token} textOnly />
        </Doc>
      </Sheet>
    </SecondsCtx.Provider>
  )
}

function Original({card, token}: {card: EvidenceCardDTO; token: string}) {
  const k = card.content
  const { refs } = useRestoration()
  if (k.interaction === 'restore' && !refs.has(card.ref)) return null
  const original = <EvidenceBody card={card} token={token} />
  return k.interaction === 'timeline' || messageMode(k) === 'phone'
    ? <details className="ie-original"><summary>원본 자료 보기</summary>{original}</details>
    : original
}

type BodyCard = Pick<EvidenceCardDTO, 'title' | 'content'> & { locationName?: string }

/** 증거 내용만(종이 틀 없음). 결과 화면의 전체 증거 기록처럼 이미 문서 안에 있을 때 쓴다. */
export function EvidenceBody({ card, token, textOnly = false }: { card: BodyCard; token: string; textOnly?: boolean }) {
  const k = card.content
  const images = textOnly ? [] : cardImages(card)
  const participants = k.participants ?? []
  const look = k.presentation ?? null
  const body = (
    <>
      {!textOnly && k.audioUrl && <Recordings key={k.audioUrl} card={card} token={token} />}
      {k.heading && <h4><Tm text={k.heading} /></h4>}
      {(k.paragraphs ?? []).map((p, i) => (
        <FactList key={`p${i}`} text={p} />
      ))}
      {images.length > 0 && <ImageViewer images={images} token={token} variant="large" />}
      {!k.image && !k.interaction && k.caption && <p className="eb-caption"><Tm text={k.caption} /></p>}
      {k.transcript && !k.audioCaption && (
        <div className={k.image && !textOnly ? "sr-only" : "eb-transcript"}>
          {k.audioUrl ? <h4>기록 시각</h4> : <h4>판독 텍스트</h4>}
          <p><Tm text={k.transcript} /></p>
        </div>
      )}
      {k.messages && k.messages.length > 0 && (
        <div className="eb-chat" role="list" aria-label="대화 내용">
          {participants.length > 0 && <p className="eb-chat-who">대화 참여: <NameText text={participants.join(', ')} /></p>}
          {k.messages.map((m, i) => (
            <div key={`m${i}`} role="listitem" className={`eb-bubble ${participants.length > 0 && m.sender !== participants[0] ? 'eb-bubble--b' : 'eb-bubble--a'}`}>
              <span className="eb-bubble-name">
                <NameText text={m.sender} />
                {m.time ? <span className="eb-bubble-time"><Tm text={m.time} /></span> : null}
              </span>
              <p className="eb-bubble-text"><Tm text={m.text} /></p>
            </div>
          ))}
        </div>
      )}
      {k.lines && k.lines.length > 0 && (
        look === 'document' && k.lines.length > 1 && !timedRows(k.lines) && k.lines.every(l => splitRecordLine(l).length === 1)
          ? <ul className="cf-facts">{k.lines.map((line, i) => <li key={i}><Tm text={line} /></li>)}</ul>
          : <RecordTable lines={k.lines} caption={k.heading ?? '기록'} receipt={look === 'receipt'} />
      )}
    </>
  )
  if (look === 'document' || look === 'receipt' || look === 'photo' || look === 'letter') return <div className={`eb-pres eb-pres--${look}`}>{body}</div>
  if (look === 'object') {
    return (
      <div className="eb-pres eb-pres--object">
        <table className="eb-tag" aria-label="발견 물품">
          <caption>발견 물품</caption>
          <tbody>
            <tr>
              <th scope="row">품명</th>
              <td><NameText text={card.title} /></td>
            </tr>
            {card.locationName && (
              <tr>
                <th scope="row">발견 장소</th>
                <td><NameText text={card.locationName} /></td>
              </tr>
            )}
          </tbody>
        </table>
        {body}
      </div>
    )
  }
  return body
}

/** 기록: 모든 줄이 시각으로 시작하면 시각/항목 표, 아니면 번호 표. 영수증은 번호 없이 줄만. */
function RecordTable({ lines, caption, receipt }: { lines: string[]; caption: string; receipt: boolean }) {
  const timed = receipt ? null : timedRows(lines)
  const rows = timed ?? lines.map(splitRecordLine)
  const cols = Math.max(...rows.map((r) => r.length))
  return (
    <table className={`eb-record${timed ? ' eb-record--timed' : ''}`}>
      <caption className="sr-only">{caption}</caption>
      {timed && (
        <thead>
          <tr>
            <th scope="col">시각</th>
            <th scope="col" colSpan={cols - 1}>항목</th>
          </tr>
        </thead>
      )}
      <tbody>
        {rows.map((cells, i) => (
          <tr key={`l${i}`}>
            {!timed && !receipt && <th scope="row">{i + 1}</th>}
            {cells.map((c, j) => (
              <td key={j} colSpan={j === cells.length - 1 && cells.length < cols ? cols - j : undefined}>
                <Tm text={c} />
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
