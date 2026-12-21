import { evidenceTitle } from '../../components/evidenceUtils.ts'
import type { EvidenceCardDTO } from '../../api/types.ts'
import { EvidenceDetail } from '../../components/EvidenceDetail.tsx'
import { BoardMemo } from '../../components/MemoField.tsx'
import { Badge, Button, Icon } from '../../ui/index.tsx'
import './investigation.css'

/** 방금 얻은 증거: 내용 · 공개 · 메모. 조사 결과 시트와 퍼즐 시트가 같이 쓴다. `onShare` 가 없으면 지금은 공개할 수 없다. */
export function EvidenceClaim({
  card,
  token,
  shared,
  onShare,
  sharing,
}: {
  card: EvidenceCardDTO
  token: string
  shared: boolean
  onShare?: (card: EvidenceCardDTO) => void
  sharing: boolean
}) {
  return (
    <section className="hs-evidence" aria-label={evidenceTitle(card)}>
      <h4>{evidenceTitle(card)}</h4>
      <EvidenceDetail card={card} token={token} />
      {shared ? (
        <Badge tone="ok">공개됨</Badge>
      ) : (
        onShare && (
          <Button small block disabled={sharing} onClick={() => onShare(card)}>
            <Icon name="eye" size={18} /> 공용 증거함에 공개
          </Button>
        )
      )}
      <BoardMemo card={card} />
    </section>
  )
}
