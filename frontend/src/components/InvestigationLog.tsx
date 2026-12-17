import type { InvestigationLogRoundDTO } from '../api/types.ts'
import { Card } from '../ui/index.tsx'
import './board.css'

/** 끝난 수사 라운드에서 누가 어느 장소에 갔는지. 오브젝트·증거는 담지 않는다. 서버가 보낼 때만 보인다. */
export function InvestigationLog({ log }: { log?: InvestigationLogRoundDTO[] | null }) {
  if (!log || log.length === 0) return null
  return (
    <Card className="eb-zone" aria-label="조사 기록">
      <h3 className="eb-zone-title">조사 기록</h3>
      <p className="eb-note-hint">장소에 갔다고 모든 물건을 본 것은 아닙니다.</p>
      {log.map((r) => (
        <div key={r.roundIndex}>
          <h4>{r.roundTitle}</h4>
          <ul className="eb-log" aria-label={`${r.roundTitle} 조사 기록`}>
            {r.entries.map((e) => (
              <li key={e.playerId}>
                <strong>{e.name}</strong> — {e.locations.length > 0 ? e.locations.join(', ') : '다녀온 장소 없음'}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </Card>
  )
}
