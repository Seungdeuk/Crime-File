import { evidenceTitle } from '../../components/evidenceUtils.ts'
import { useId, useRef, useState } from 'react'
import type { EvidenceCardDTO } from '../../api/types.ts'
import { EvidenceDetail } from '../../components/EvidenceDetail.tsx'
import { Badge, Button, Icon, Marker } from '../../ui/index.tsx'
import { Tm } from '../../ui/TimeText.tsx'
import './investigation.css'

/**
 * 이미 얻은 증거 목록(재열람 가능). 모든 카드가 같은 모양이다. "이번 라운드 새 증거" 표시는 획득 라운드 기준일 뿐
 * 증거의 중요도를 뜻하지 않는다. 번호는 목록 순서(서버 순서)다.
 */
export function FoundEvidence({
  cards,
  token,
  currentRound,
  label,
  onShare,
  sharingRef,
}: {
  cards: EvidenceCardDTO[]
  token: string
  /** 지금 라운드 제목. 같은 제목으로 얻은 증거에 "이번 라운드 새 증거" 표시를 붙인다. */
  currentRound?: string | null
  label: string
  /** 있으면 아직 공개하지 않은 증거를 이 자리에서 공개할 수 있다 (확인은 부르는 쪽이 받는다). */
  onShare?: (card: EvidenceCardDTO) => void
  sharingRef?: string | null
}) {
  if (cards.length === 0) return null
  return (
    <ul className="inv-found" aria-label={label}>
      {cards.map((c, i) => (
        <FoundItem key={c.ref} card={c} index={i} token={token} isNew={!!currentRound && c.acquiredRound === currentRound} onShare={onShare} sharing={sharingRef === c.ref} />
      ))}
    </ul>
  )
}

function FoundItem({
  card,
  index,
  token,
  isNew,
  onShare,
  sharing,
}: {
  card: EvidenceCardDTO
  index: number
  token: string
  isNew: boolean
  onShare?: (card: EvidenceCardDTO) => void
  sharing: boolean
}) {
  const [open, setOpen] = useState(false)
  const panel = useId()
  const toggleRef = useRef<HTMLButtonElement>(null)
  const fold = () => {
    setOpen(false)
    toggleRef.current?.focus({ preventScroll: true })
    toggleRef.current?.scrollIntoView?.({ block: 'center' })
  }
  return (
    <li className={`inv-found-item${isNew ? ' inv-found-item--new' : ''}`}>
      <button ref={toggleRef} type="button" className="inv-found-toggle" aria-expanded={open} aria-controls={panel} onClick={() => setOpen((o) => !o)}>
        <Marker>{index + 1}</Marker>
        <span className="inv-found-text">
          <span className="inv-found-title"><Tm text={evidenceTitle(card)} /></span>
          <span className="inv-found-meta">획득 라운드 {card.acquiredRound}</span>
        </span>
        {isNew && <Badge tone="host">이번 라운드 새 증거</Badge>}
        {card.shared && <Badge tone="ok">공개됨</Badge>}
      </button>
      <div id={panel} hidden={!open}>
        {open && <EvidenceDetail card={card} token={token} />}
        {open && onShare && !card.shared && (
          <Button small block disabled={sharing} onClick={() => onShare(card)}>
            <Icon name="eye" size={18} /> 공용 증거함에 공개
          </Button>
        )}
        {open && (
          <Button small block tone="ghost" onClick={fold} aria-label={`${evidenceTitle(card)} 접기`}>접기</Button>
        )}
      </div>
    </li>
  )
}
