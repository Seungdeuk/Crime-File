import type { StateDTO } from '../../api/types.ts'
import { screenKind } from '../../game/names.ts'
import { Button, Card } from '../../ui/index.tsx'
import { ReadyPanel } from './ReadyPanel.tsx'
import { STUCK_QUESTIONS, stepGuide } from './stepGuides.ts'

/** timer 라운드의 주 버튼이 이동할 본문 앵커. */
export const STEP_BODY_ID = 'step-body'

/** "지금 할 일": 몇 번째 단계인지, 목적, 할 일, 넘어가는 방법, 주 버튼. 모든 라운드의 본문 맨 위. */
export function StepGuide({
  code,
  token,
  state,
  onState,
  refresh,
}: {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  refresh: () => void
}) {
  const phase = state.phase
  if (!phase) return null
  const guide = stepGuide(state)
  const kind = screenKind(state)
  const consent = phase.advanceMode === 'all_ready' && phase.stage === 'main' && kind !== 'vote'
  const step = phase.roundCount ? `${phase.roundIndex + 1}/${phase.roundCount} 단계` : `${phase.roundIndex + 1}단계`
  const jump = () => document.getElementById(STEP_BODY_ID)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  return (
    <Card className="gm-step" aria-label="지금 할 일">
      <h2 className="gm-step__no">
        {step} · {phase.title}
      </h2>
      <p className="gm-step__goal">{guide.purpose}</p>
      <ol className="gm-step__list">
        {guide.steps.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ol>
      {kind === 'discussion' && (
        <details className="gm-more">
          <summary>질문이 막힐 때</summary>
          <ul>
            {STUCK_QUESTIONS.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </details>
      )}
      {/* 할 일이 아래 본문에 있는 단계: 동의 버튼보다 먼저 본문으로 가는 길을 보여 준다. */}
      {consent && (kind === 'role_read' || kind === 'investigation') && (
        <Button block onClick={jump}>
          {guide.jump} ↓
        </Button>
      )}
      {consent ? (
        <ReadyPanel code={code} token={token} state={state} onState={onState} refresh={refresh} />
      ) : (
        <>
          <p className="gm-step__how">
            {kind === 'vote' ? '모두 투표하거나 시간이 끝나면 자동으로 넘어갑니다.' : '시간이 끝나면 자동으로 넘어갑니다.'}
          </p>
          <Button tone="primary" block onClick={jump}>
            {guide.jump}
          </Button>
        </>
      )}
    </Card>
  )
}
