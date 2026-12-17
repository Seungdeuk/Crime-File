import { useEffect, useId, useRef, useState } from 'react'
import type { EvidenceRecordDTO, EvidenceRecordItemDTO, EvidenceRecordStatus } from '../../../api/types.ts'
import { EvidenceBody } from '../../../components/EvidenceDetail.tsx'
import { Badge, Button, Chip, Fieldset, Marker } from '../../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../../ui/TimeText.tsx'

const STATUS: Record<EvidenceRecordStatus, { label: string; tone: 'default' | 'host' | 'ok' | 'case' }> = {
  shared: { label: '공용 공개', tone: 'ok' },
  unshared: { label: '발견·미공유', tone: 'host' },
  auto: { label: '자동 공개', tone: 'default' },
  missed: { label: '미발견', tone: 'case' },
}
const STATUS_ORDER: EvidenceRecordStatus[] = ['shared', 'unshared', 'auto', 'missed']

const CATEGORY: Record<string, string> = {
  decisive: '결정적 증거',
  connective: '연결 단서',
  alibi: '알리바이',
  red_herring: '레드 헤링',
  macguffin: '맥거핀',
  narrative: '이야기 단서',
}

type Filter = 'all' | EvidenceRecordStatus

/**
 * 종료 후 전체 증거 기록. 처음에는 모두 접혀 있고, 내용·이미지는 펼친 항목만 렌더링한다(그 전에는 이미지 요청도 없다).
 */
export function EvidenceRecord({ token, record }: { token: string; record: EvidenceRecordDTO }) {
  const [filter, setFilter] = useState<Filter>('all')
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set<string>())
  const [jump, setJump] = useState<{ ref: string } | null>(null)
  const [place, setPlace] = useState('')
  const topRef = useRef<HTMLDivElement>(null)
  const toggles = useRef(new Map<string, HTMLButtonElement>())
  const filterName = useId()
  const items = record.items
  const byRef = new Map(items.map((x, i) => [x.ref, { item: x, no: i + 1 }]))
  const shown = items.filter((x) => (filter === 'all' || x.status === filter) && (!place || x.locationName === place))
  const places = [...new Set(items.map((x) => x.locationName))]
  const setAll = (expand: boolean) =>
    setOpen((prev) => {
      const next = new Set(prev)
      for (const x of shown) {
        if (expand) next.add(x.ref)
        else next.delete(x.ref)
      }
      return next
    })
  const toTop = () => {
    topRef.current?.focus({ preventScroll: true })
    topRef.current?.scrollIntoView?.({ block: 'start' })
  }

  const toggle = (ref: string) =>
    setOpen((prev) => {
      const next = new Set(prev)
      if (!next.delete(ref)) next.add(ref)
      return next
    })

  // 연결된 증거로 이동: 거르기에 가려 있으면 전체로 바꾸고 펼친 뒤 그 항목에 포커스를 둔다.
  const goTo = (target: EvidenceRecordItemDTO) => {
    if (filter !== 'all' && target.status !== filter) setFilter('all')
    if (place && target.locationName !== place) setPlace('')
    setOpen((prev) => new Set(prev).add(target.ref))
    setJump({ ref: target.ref })
  }
  useEffect(() => {
    if (!jump) return
    const el = toggles.current.get(jump.ref)
    el?.focus()
    el?.scrollIntoView?.({ block: 'start' })
  }, [jump])

  const choices: { id: Filter; label: string; count: number }[] = [
    { id: 'all', label: '전체', count: items.length },
    ...STATUS_ORDER.map((s) => ({ id: s, label: STATUS[s].label, count: items.filter((x) => x.status === s).length })),
  ]

  return (
    <>
      <div ref={topRef} tabIndex={-1} className="rec-top" />
      <dl className="rec-counts">
        {[
          ['총', record.total],
          ['발견', record.found],
          ['자동 공개', record.autoRevealed],
          ['미발견', record.missed],
        ].map(([label, n]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{n}개</dd>
          </div>
        ))}
      </dl>
      <Fieldset legend="상태별 거르기" className="rec-filter">
        <div className="cf-choices">
          {choices.map((c) => (
            <Chip key={c.id} name={filterName} value={c.id} checked={filter === c.id} onChange={() => setFilter(c.id)}>
              {c.label} {c.count}
            </Chip>
          ))}
        </div>
      </Fieldset>
      <select className="rec-place" value={place} onChange={(e) => setPlace(e.target.value)} aria-label="장소별 거르기">
        <option value="">모든 장소</option>
        {places.map((p) => (
          <option key={p} value={p}>{p}</option>
        ))}
      </select>
      <div className="rec-tools">
        <Button small disabled={shown.every((x) => open.has(x.ref))} onClick={() => setAll(true)}>모두 펼치기</Button>
        <Button small disabled={!shown.some((x) => open.has(x.ref))} onClick={() => setAll(false)}>모두 접기</Button>
      </div>
      {shown.length === 0 ? (
        <p className="muted">조건에 맞는 증거가 없습니다.</p>
      ) : (
        <ul className="rec-list" aria-label="전체 증거 목록">
          {shown.map((item) => {
            const expanded = open.has(item.ref)
            const category = item.category ? CATEGORY[item.category] : undefined
            const links = item.links.flatMap((r) => byRef.get(r) ?? [])
            return (
              <li key={item.ref} className="rec-item">
                <button
                  type="button"
                  className="rec-toggle"
                  aria-expanded={expanded}
                  onClick={() => toggle(item.ref)}
                  ref={(el) => {
                    if (el) toggles.current.set(item.ref, el)
                    else toggles.current.delete(item.ref)
                  }}
                >
                  <Marker>{byRef.get(item.ref)?.no}</Marker>
                  <span className="rec-text">
                    <span className="rec-title"><Tm text={item.title} /></span>
                    <span className="rec-badges">
                      <Badge tone={STATUS[item.status].tone}>{STATUS[item.status].label}</Badge>
                      {category && <Badge>{category}</Badge>}
                    </span>
                  </span>
                  <span className="rec-more" aria-hidden="true">{expanded ? '접기' : '펼치기'}</span>
                </button>
                {expanded && (
                  <div className="rec-body">
                    <SecondsGroup source={[item.content, item.meaning, item.explanation]}>
                    <p className="muted">
                      장소: {item.locationName}
                      {item.objectName && <> · 오브젝트: {item.objectName}</>}
                      {item.rounds.length > 0 && <> · 조사 라운드: {item.rounds.join(', ')}</>}
                    </p>
                    {item.foundBy && <p className="muted">찾은 사람: {item.foundBy.length > 0 ? item.foundBy.join(', ') : '아무도 찾지 못함'}</p>}
                    <EvidenceBody card={item} token={token} />
                    {item.meaning && (
                      <>
                        <h4>이 증거의 의미</h4>
                        <p><Tm text={item.meaning} /></p>
                      </>
                    )}
                    {item.explanation && (
                      <>
                        <h4>해설</h4>
                        <p><Tm text={item.explanation} /></p>
                      </>
                    )}
                    {links.length > 0 && (
                      <>
                        <h4>연결된 증거</h4>
                        <div className="rec-links">
                          {links.map(({ item: target, no }) => (
                            <Button key={target.ref} small onClick={() => goTo(target)}>
                              {no}. {target.title}
                            </Button>
                          ))}
                        </div>
                      </>
                    )}
                    </SecondsGroup>
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {shown.length > 5 && (
        <div className="rec-up">
          <Button small onClick={toTop}>목록 맨 위로</Button>
        </div>
      )}
    </>
  )
}
