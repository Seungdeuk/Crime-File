import type { StateDTO } from '../../api/types.ts'
import { nextStep, screenKind } from '../../game/names.ts'
import { jumpToStep } from './jumpToStep.ts'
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
  openUnreadRole,
}: {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  refresh: () => void
  openUnreadRole?: () => void
}) {
  const phase = state.phase
  if (!phase) return null
  const guide = stepGuide(state)
  const kind = screenKind(state)
  const consent = phase.advanceMode === 'all_ready' && phase.stage !== 'revote' && kind !== 'vote'
  const step = phase.roundCount ? `${phase.roundIndex + 1}/${phase.roundCount} 단계` : `${phase.roundIndex + 1}단계`
  const next = nextStep(state)
  const hotspot = kind === 'investigation' && state.investigation?.mode === 'hotspot'
  const jump = () => {
    if (kind === 'role_read' && openUnreadRole) return openUnreadRole()
    if (hotspot) return jumpToStep('.gm-panel:not([hidden]) .hs-panel')
    jumpToStep(kind === 'scene' ? '.gm-panel [aria-label="사건 현장"]' : kind === 'briefing' ? '.gm-mc' : '#' + STEP_BODY_ID)
  }
  return (
    <Card key={`${phase.roundIndex}:${phase.stage}`} className="gm-step" aria-label="지금 할 일">
      <div className="gm-step__heading">
        <h2>
          <span className="sr-only">{step} · {phase.title}</span>
          <strong aria-hidden="true">지금 할 일</strong>
        </h2>
        {next && <span>다음 · {next}</span>}
      </div>
      <p className="gm-step__goal">{guide.purpose}</p>
      <div className="gm-step__links">
        <details className="gm-more">
          <summary>진행 방법</summary>
          <ol className="gm-step__list">
            {guide.steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        </details>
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
        {/* 할 일이 아래 본문에 있는 단계에서는 동의 전에 본문으로 바로 갈 수 있다. */}
        {(!consent || kind === 'introduction' || kind === 'role_read' || kind === 'investigation') && (
          <Button small onClick={jump}>{guide.jump}</Button>
        )}
      </div>
      {consent ? (
        <ReadyPanel code={code} token={token} state={state} onState={onState} refresh={refresh} openUnreadRole={openUnreadRole} />
      ) : (
        <p className="gm-step__how">
          {kind === 'vote' ? '모두 투표하거나 시간이 끝나면 자동으로 넘어갑니다.' : '시간이 끝나면 자동으로 넘어갑니다.'}
        </p>
      )}
    </Card>
  )
}
