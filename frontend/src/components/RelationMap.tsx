import { useState, type ReactNode } from 'react'
import type { ImageDTO } from '../api/types.ts'
import { Sheet } from '../ui/index.tsx'
import { Avatar } from './GameImage.tsx'
import './relationmap.css'

export interface MapNode {
  id: string
  name: string
  image?: ImageDTO | null
}

export interface MapEdge {
  from: string
  to: string
  label?: string | null
  /** 나만 아는 관계. 색이 아니라 글자로만 표시한다. */
  own?: boolean
}

type Pt = { x: number; y: number }
const CENTER: Pt = { x: 50, y: 50 }
const RADIUS = 38
const r1 = (v: number) => Math.round(v * 10) / 10

/** 가운데 잇는 선은 곧게, 둘레끼리 잇는 선은 가운데 인물을 비켜 굽힌다. 반대 방향의 선은 반대쪽으로 굽는다. */
function curve(a: Pt, b: Pt, spoke: boolean): string {
  const m = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
  const dx = b.x - a.x
  const dy = b.y - a.y
  const len = Math.hypot(dx, dy) || 1
  const bend = spoke ? 0 : Math.hypot(m.x - CENTER.x, m.y - CENTER.y) < 12 ? 26 : 9
  const c = { x: m.x - (dy / len) * bend, y: m.y + (dx / len) * bend }
  return `M ${r1(a.x)} ${r1(a.y)} Q ${r1(c.x)} ${r1(c.y)} ${r1(b.x)} ${r1(b.y)}`
}

/**
 * 관계도. 둘레의 인물은 받은 순서대로 같은 간격이고, 모든 인물과 선은 같은 모양이다.
 * 그림은 보조 수단이며 부르는 쪽이 같은 내용을 글 목록으로 함께 보여 준다.
 */
export function RelationMap({
  center,
  others,
  edges,
  token,
  label,
  detail,
}: {
  center: MapNode
  others: MapNode[]
  edges: MapEdge[]
  token: string
  label: string
  detail: (id: string) => ReactNode
}) {
  const [picked, setPicked] = useState<string | null>(null)
  const nodes = [center, ...others]
  const at = new Map<string, Pt>([[center.id, CENTER]])
  others.forEach((n, i) => {
    const angle = (i / others.length) * Math.PI * 2 - Math.PI / 2
    at.set(n.id, { x: r1(CENTER.x + RADIUS * Math.cos(angle)), y: r1(CENTER.y + RADIUS * Math.sin(angle)) })
  })
  const lines = edges.flatMap((e) => {
    const a = at.get(e.from)
    const b = at.get(e.to)
    if (!a || !b || e.from === e.to) return []
    return [{ ...e, d: curve(a, b, e.from === center.id || e.to === center.id) }]
  })
  const descriptions = lines.filter(l => l.label || l.own)
  const names = new Map(nodes.map(n => [n.id, n.name]))
  const chosen = nodes.find((n) => n.id === picked) ?? null
  return (
    <div className="rm-group" role="group" aria-label={label}>
      <div className="rm">
        <svg className="rm-lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {lines.map((l, i) => (
            <path key={i} className="rm-line" d={l.d} />
          ))}
        </svg>
        {nodes.map((n) => {
          const p = at.get(n.id)!
          return (
            <button key={n.id} type="button" className="rm-node" style={{ left: `${p.x}%`, top: `${p.y}%` }} onClick={() => setPicked(n.id)} aria-label={`${n.name} 자세히 보기`}>
              <Avatar image={n.image} token={token} name={n.name} />
              <span className="rm-node__name">{n.name}</span>
            </button>
          )
        })}
      </div>
      {descriptions.length > 0 && (
        <details className="rm-key">
          <summary>관계선 설명 · {descriptions.length}개</summary>
          <ul>
            {descriptions.map((l, i) => (
              <li key={i}>
                <span>{names.get(l.from)} → {names.get(l.to)}</span>
                <span className="rm-label">
                  {l.label && <span>{l.label}</span>}
                  {l.own && <span className="rm-label__own">나만 봄</span>}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <Sheet open={chosen !== null} onClose={() => setPicked(null)} title={chosen?.name ?? ''}>
        {chosen && <div className="rm-detail">{detail(chosen.id)}</div>}
      </Sheet>
    </div>
  )
}
