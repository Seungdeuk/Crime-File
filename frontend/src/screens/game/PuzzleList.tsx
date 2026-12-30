import type { PuzzleDTO } from '../../api/types.ts'
import { Badge, Button, Card, Icon } from '../../ui/index.tsx'
import './investigation.css'
import './puzzle.css'

/** 잠김·열림은 색이 아니라 아이콘과 글자로 구분한다. */
export function LockBadge({ solved }: { solved: boolean }) {
  return (
    <Badge tone={solved ? 'ok' : 'host'}>
      <Icon name={solved ? 'unlock' : 'lock'} size={14} /> {solved ? '열림' : '잠김'}
    </Badge>
  )
}

/** 내가 발견한 퍼즐 목록. 서버가 보내지 않으면 아무것도 그리지 않는다. */
export function PuzzleList({ puzzles, onOpen }: { puzzles?: PuzzleDTO[] | null; onOpen: (ref: string) => void }) {
  if (!puzzles || puzzles.length === 0) return null
  return (
    <Card aria-label="발견한 잠금 장치">
      <h3>발견한 잠금 장치</h3>
      <p className="inv-sub">내가 발견한 것만 보입니다. 다시 여는 것은 조사 기회를 쓰지 않습니다.</p>
      <ul className="hs-list" aria-label="발견한 잠금 장치 목록">
        {puzzles.map((p) => (
          <li key={p.ref}>
            <Button block className="hs-item" onClick={() => onOpen(p.ref)}>
              <span className="pz-item">
                <span>{p.title}</span>
                <span className="pz-where">
                  {p.locationName} · {p.objectName}
                </span>
              </span>
              <LockBadge solved={p.solved} />
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  )
}
