import type { EvidenceCardDTO } from '../api/types.ts'
import { Button, Sheet } from '../ui/index.tsx'
import './board.css'

/** 공용 증거함 공개 확인. 증거함과 조사 화면이 같은 창을 쓴다. */
export function ShareSheet({
  card,
  onClose,
  onConfirm,
}: {
  card: EvidenceCardDTO | null
  onClose: () => void
  onConfirm: (card: EvidenceCardDTO) => void
}) {
  return (
    <Sheet open={card !== null} onClose={onClose} title="공용 증거함에 공개">
      {card && (
        <>
          <p className="eb-sheet-text">
            <strong>{card.title}</strong>을(를) 모든 참가자가 보는 공용 증거함에 공개합니다.
          </p>
          <p className="eb-sheet-text">공개하면 회수할 수 없고, 누가 공개했는지는 표시되지 않습니다. 공개할까요?</p>
          <div className="eb-actions">
            <Button tone="primary" onClick={() => onConfirm(card)}>공개하기</Button>
            <Button onClick={onClose}>취소</Button>
          </div>
        </>
      )}
    </Sheet>
  )
}
