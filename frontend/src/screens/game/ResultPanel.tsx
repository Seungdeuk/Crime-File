import { useState } from 'react'
import type { ResultDTO, StateDTO } from '../../api/types.ts'
import { characterLabel } from '../../game/names.ts'
import { Badge, Banner, Button, Doc, ProgressBar } from '../../ui/index.tsx'
import { jumpToStep } from './jumpToStep.ts'
import { RevealSection } from './result/Section.tsx'

const WINNER_TEXT: Record<'suspects' | 'culprit', string> = {
  suspects: '검거 성공 — 용의자들이 범인을 찾아냈습니다.',
  culprit: '검거 실패 — 진범이 빠져나갔습니다.',
}

/**
 * 서버가 준 result.step 까지만 렌더링한다. 아직 받지 못한 단계(범인·승패 등)는 DOM 에 두지 않는다.
 * 새로 열리는 단계만 페이드로 나타나며(reduced-motion 이면 즉시), 처음 마운트(새로고침·재접속)에서는 모두 즉시 복원된다.
 */
export function ResultPanel({ state, result }: { state: StateDTO; result: ResultDTO }) {
  const step = result.step
  const [initial] = useState(step) // 마운트 시점 단계: 이 이하는 애니메이션 없이 복원
  const anim = (n: number) => n > initial
  const counts = [...(result.counts ?? [])].sort((a, b) => b.count - a.count)
  const max = counts.reduce((m, c) => Math.max(m, c.count), 1)
  return (
    <Doc stamp={result.final ? '사건 종결' : undefined} aria-live="polite" aria-label="투표 결과">
      <h2>투표 결과</h2>
      {result.final && result.truth && (
        <Button block onClick={() => jumpToStep('.rs-truth')}>사건 해설 바로가기</Button>
      )}
      {step < 1 && <p>개표를 시작합니다...</p>}

      {step >= 1 && result.counts && (
        <RevealSection title="최다 득표" animate={anim(1)}>
          {counts.length === 0 && <p className="muted">유효한 득표가 없습니다.</p>}
          <ul className="rs-bars">
            {counts.map((c) => (
              <li key={c.characterId}>
                <span>{characterLabel(state, c.characterId)}</span>
                <span className="rs-num">{c.count}표</span>
                <ProgressBar value={c.count / max} label={`${characterLabel(state, c.characterId)} 득표`} />
              </li>
            ))}
          </ul>
          {result.ballots && (
            <>
              <h4>누가 누구에게</h4>
              <ul className="rs-ballots">
                {result.ballots.map((b) => (
                  <li key={b.voterId}>
                    {characterLabel(state, b.voterId)} → {b.targetId ? characterLabel(state, b.targetId) : '기권 또는 미제출'}
                  </li>
                ))}
              </ul>
            </>
          )}
        </RevealSection>
      )}

      {step >= 2 && (
        <RevealSection title="지목된 인물" animate={anim(2)}>
          {result.accusedId ? (
            <p className="rs-big">{characterLabel(state, result.accusedId)}</p>
          ) : (
            <p className="rs-big">지목된 사람이 없습니다 (재투표에서도 동률)</p>
          )}
        </RevealSection>
      )}

      {step >= 3 && result.culpritId && (
        <RevealSection title="실제 범인" animate={anim(3)}>
          <p className="rs-big rs-culprit">{characterLabel(state, result.culpritId)}</p>
        </RevealSection>
      )}

      {step >= 4 && result.winner && (
        <RevealSection title="검거 결과" animate={anim(4)}>
          <p className="rs-big">
            <Badge tone={result.winner === 'suspects' ? 'ok' : 'case'}>{result.winner === 'suspects' ? '성공' : '실패'}</Badge> {WINNER_TEXT[result.winner]}
          </p>
        </RevealSection>
      )}
      {!result.final && <Banner>다음 공개를 기다리는 중...</Banner>}
    </Doc>
  )
}
