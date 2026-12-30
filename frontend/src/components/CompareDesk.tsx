import { useRestoration } from './useRestoration.ts'
import { useRef, useState, type PointerEvent } from 'react'
import type { EvidenceCardDTO } from '../api/types.ts'
import { evidenceTitle } from './evidenceUtils.ts'
import { IMAGE_FAIL_TEXT, useAuthImage } from './useAuthImage.ts'
import './CompareDesk.css'

type Input = { card: EvidenceCardDTO; token: string }

function Lens({ card, token }: Input) {
  const image = card.content.image
  const { objectUrl, failed, retry } = useAuthImage(image?.url ?? '', token, !!image)
  const view = useRef<HTMLDivElement>(null)
  const [scale, setScale] = useState(1)
  const start = useRef<{ x: number; y: number } | null>(null)

  function magnify(next: number) {
    const node = view.current
    if (!node) return
    const x = (node.scrollLeft + node.clientWidth / 2) * next / scale
    const y = (node.scrollTop + node.clientHeight / 2) * next / scale
    setScale(next)
    requestAnimationFrame(() => {
      node.scrollLeft = x - node.clientWidth / 2
      node.scrollTop = y - node.clientHeight / 2
    })
  }
  function drag(e: PointerEvent<HTMLDivElement>) {
    if (!start.current || !e.currentTarget.hasPointerCapture(e.pointerId)) return
    e.currentTarget.scrollLeft = start.current.x - e.clientX
    e.currentTarget.scrollTop = start.current.y - e.clientY
  }
  return (
    <section className="cd-lens" aria-label={evidenceTitle(card)}>
      <strong>{evidenceTitle(card)}</strong>
      {failed && <button type="button" onClick={retry}>{IMAGE_FAIL_TEXT} 다시 시도</button>}
      {objectUrl && <>
        <div className="cd-window" tabIndex={0} ref={view}
          onPointerDown={e => {
            if (e.pointerType !== 'mouse' || e.button !== 0) return
            const el = e.currentTarget
            start.current = { x: el.scrollLeft + e.clientX, y: el.scrollTop + e.clientY }
            el.setPointerCapture(e.pointerId)
          }}
          onPointerMove={drag} onLostPointerCapture={() => { start.current = null }}>
          <img alt={image?.alt ?? card.title} src={objectUrl} draggable={false} style={{ width: scale * 100 + '%' }} />
        </div>
        <div className="cd-tools">
          <button type="button" aria-label="축소" disabled={scale <= 1} onClick={() => magnify(scale - 1)}>−</button>
          <button type="button" aria-label="원래 배율" onClick={() => magnify(1)}>{scale}×</button>
          <button type="button" aria-label="확대" disabled={scale >= 5} onClick={() => magnify(scale + 1)}>＋</button>
        </div>
      </>}
    </section>
  )
}

// 복원용 카드의 도해 영역만 사용한다. 1000px 원본에서 (50, 240)부터 900 × 360.
// 3 × 2 조각을 같은 곡선으로 자른다. 경계 양쪽의 홈과 돌기가 정확히 맞물린다.
const initialOrder = [4, 2, 3, 1, 5, 0]
const border = 40
const w = 300, h = 180
function silhouette(piece: number) {
  const x = piece % 3, y = Math.floor(piece / 3)
  const points: string[] = []
  function edge(ax: number, ay: number, bx: number, by: number, sign: number) {
    const horizontal = ay === by
    const length = horizontal ? w : h
    function point(t: number, d: number) {
      const px = ax + (bx - ax) * t + (horizontal ? 0 : sign * d)
      const py = ay + (by - ay) * t + (horizontal ? sign * d : 0)
      points.push((px + border) / (w + 2 * border) * 100 + '% ' + (py + border) / (h + 2 * border) * 100 + '%')
    }
    point(0, 0)
    if (sign) {
      for (let i = 0; i <= 32; i++) {
        const a = (i / 32 - 0.5) * 1.52 * Math.PI
        point(0.5 + 21 * Math.sin(a) / length, 15 + 20.58 * Math.cos(a))
      }
    }
  }
  edge(0, 0, w, 0, y ? (x === 1 ? -1 : 1) : 0)
  edge(w, 0, w, h, x === 2 ? 0 : (x === y ? 1 : -1))
  edge(w, h, 0, h, y ? 0 : (x === 1 ? -1 : 1))
  edge(0, h, 0, 0, x ? (x - 1 === y ? 1 : -1) : 0)
  return 'polygon(' + points.join(',') + ')'
}
const outlines = initialOrder.map((_, i) => silhouette(i))
function Fragments({ card, token, onSolved }: Input & { onSolved: (value: boolean) => void }) {
  const image = card.content.image
  const { objectUrl, failed, retry } = useAuthImage(image?.url ?? '', token, !!image)
  const { refs } = useRestoration()
  const [order, setOrder] = useState(() => refs.has(card.ref) ? initialOrder.map((_, i) => i) : initialOrder)
  const [selected, select] = useState<number | null>(null)
  const [over, hover] = useState<number | null>(null)
  const solved = order.every((value, i) => value === i)
  const origin = useRef<{ x: number; y: number } | null>(null)
  const row = useRef<HTMLDivElement>(null)

  function slot(e: PointerEvent) {
    const rect = row.current?.getBoundingClientRect()
    if (!rect || e.clientY < rect.top || e.clientY > rect.bottom) return null
    const idx = Math.floor(3 * (e.clientX - rect.left) / rect.width)
    return idx >= 0 && idx < 3 ? idx + (e.clientY >= rect.top + rect.height / 2 ? 3 : 0) : null
  }
  function swap(a: number, b: number) {
    const next = order.map((v, i) => i === a ? order[b] : i === b ? order[a] : v)
    setOrder(next)
    const complete = next.every((v, i) => v === i)
    onSolved(complete)
    select(null)
  }
  function pick(i: number) {
    if (selected === null) select(i)
    else swap(selected, i)
  }
  if (failed) return <button type="button" onClick={retry}>{IMAGE_FAIL_TEXT} 다시 시도</button>
  if (!objectUrl) return null
  return (
    <section>
      <strong>{evidenceTitle(card)} · 도해 맞추기</strong>
      <p role="status">{solved ? '도해를 모두 맞췄습니다.' : '조각을 끌거나 두 조각을 차례로 눌러 위치를 바꿔 보세요.'}</p>
      <div className="cd-pieces" data-solved={solved} ref={row}>
        {order.map((piece, i) => (
          <button type="button" key={i} aria-label={i + 1 + '번째 조각'} aria-pressed={selected === i}
            data-target={over === i} disabled={solved}
            onPointerDown={e => {
              if (!e.isPrimary || e.button !== 0) return
              e.currentTarget.setPointerCapture(e.pointerId)
              origin.current = { x: e.clientX, y: e.clientY }
              hover(i)
            }}
            onPointerMove={e => {
              if (!origin.current || !e.isPrimary || !e.currentTarget.hasPointerCapture(e.pointerId)) return
              const { x, y } = origin.current
              e.currentTarget.style.transform = 'translate(' + (e.clientX - x) + 'px,' + (e.clientY - y) + 'px)'
              hover(slot(e))
            }}
            onPointerUp={e => {
              if (!e.isPrimary || e.button !== 0) return
              const to = slot(e)
              origin.current = null
              e.currentTarget.style.transform = ''
              hover(null)
              if (to === i) pick(i)
              else if (to !== null) swap(i, to)
            }}
            onPointerCancel={e => { origin.current = null; e.currentTarget.style.transform = ''; hover(null) }}
            onClick={e => { if (e.detail === 0) pick(i) }}>
            <span style={{ clipPath: outlines[piece] }}>
              <img src={objectUrl} draggable={false} alt="" style={{
                left: (border - 50 - w * (piece % 3)) / (w + 2 * border) * 100 + '%',
                top: (border - 240 - h * Math.floor(piece / 3)) / (h + 2 * border) * 100 + '%',
              }} />
            </span>
          </button>
        ))}
      </div>
      <button type="button" onClick={() => { setOrder(initialOrder); select(null); onSolved(false) }}>처음 배치로</button>
    </section>
  )
}

export function CompareDesk({ card, cards, token }: Input & { cards: EvidenceCardDTO[] }) {
  const { refs, change } = useRestoration()
  const [picked, setPicked] = useState('')
  // 이전 렌더의 원문을 상태에 보관하지 않고 매번 현재 권한 목록에서 조회한다.
  const options = Array.from(new Map(cards.filter(c => c.ref !== card.ref && c.content.image && (c.content.interaction !== 'restore' || refs.has(c.ref)) && c.content.interaction !== 'audio')
    .map(c => [c.ref, c])).values())
  const canCompare = card.content.interaction !== 'restore' || refs.has(card.ref)
  const other = canCompare ? options.find(c => c.ref === picked) : undefined
  return (
    <div className="cd-desk">
      {card.content.interaction === 'restore' && <Fragments key={card.ref} card={card} token={token} onSolved={ok => change(card.ref, ok)} />}
      {canCompare && <label>나란히 비교
        <select disabled={!options.length} value={other?.ref ?? ''} onChange={e => setPicked(e.target.value)}>
          <option value="">{options.length ? '비교할 증거 선택' : '비교할 다른 증거가 없습니다'}</option>
          {options.map(c => <option value={c.ref} key={c.ref}>{evidenceTitle(c)} · {c.locationName}</option>)}
        </select>
      </label>}
      {other && <>
        <p>각 자료를 확대하고 손으로 밀어 살펴보세요.</p>
        <div className="cd-pair">
          <Lens card={card} key={card.ref} token={token} />
          <Lens card={other} key={other.ref} token={token} />
        </div>
      </>}
    </div>
  )
}
