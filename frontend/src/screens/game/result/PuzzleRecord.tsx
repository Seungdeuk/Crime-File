import type { PuzzleRecordDTO } from '../../../api/types.ts'
import { GameImage } from '../../../components/GameImage.tsx'
import { Tm } from '../../../ui/TimeText.tsx'
import '../puzzle.css'

/** 종료 후 퍼즐 기록: 문제 · 발견/해결한 사람 · 정답 · 풀이 · 보상 증거. */
export function PuzzleRecord({ token, puzzles }: { token: string; puzzles: PuzzleRecordDTO[] }) {
  return (
    <ul className="pz-record" aria-label="퍼즐 목록">
      {puzzles.map((p, i) => (
        <li key={i}>
          <strong>{p.title}</strong>
          <p className="muted">
            장소: {p.locationName} · 오브젝트: {p.objectName}
          </p>
          {p.prompt.map((t, j) => (
            <p key={j}><Tm text={t} /></p>
          ))}
          {p.image && <GameImage image={p.image} token={token} fallbackAlt="문제 그림" />}
          <p className="muted">발견한 사람: {p.discoveredBy.length > 0 ? p.discoveredBy.join(', ') : '아무도 발견하지 못함'}</p>
          <p className="muted">해결한 사람: {p.solvedBy.length > 0 ? p.solvedBy.join(', ') : '아무도 풀지 못함'}</p>
          <h4>정답</h4>
          <p>{p.answers.join(', ')}</p>
          <h4>풀이</h4>
          {p.explanation.map((t, j) => (
            <p key={j}><Tm text={t} /></p>
          ))}
          {p.rewards.length > 0 && (
            <>
              <h4>얻을 수 있던 증거</h4>
              <ul>
                {p.rewards.map((r) => (
                  <li key={r.ref}>{r.title}</li>
                ))}
              </ul>
            </>
          )}
        </li>
      ))}
    </ul>
  )
}
