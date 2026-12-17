import { useState } from 'react'
import type { StateDTO } from '../../api/types.ts'
import { phaseLabel } from '../../game/names.ts'

/**
 * 게임 전체에서 지금이 몇 번째 단계인지. 서버의 roundIndex/roundCount 만 읽으므로 새로고침 뒤에도 같다.
 * 지난 단계 이름은 사건 기록에서 가져오고, 아직 오지 않은 단계의 이름은 서버가 보내지 않는다.
 * 재투표·재토론은 투표 단계 안의 추가 절차로 표시한다.
 */
export function StepProgress({ state }: { state: StateDTO }) {
  const [open, setOpen] = useState(false)
  const phase = state.phase
  const total = phase?.roundCount ?? 0
  if (!phase || total <= 0) return null
  const ended = state.room.status === 'RESULT' || state.room.status === 'FINISHED'
  const now = ended ? total : Math.min(phase.roundIndex, total - 1)
  const extra = !ended && phase.stage !== 'main' ? phaseLabel(state) : ''
  const text = ended ? '모든 단계 완료' : `${now + 1}/${total} 단계${extra ? ` · ${extra}` : ''}`
  const titles = new Map((state.caseFile?.rounds ?? []).map((r) => [r.roundIndex, r.title]))
  const steps = Array.from({ length: total }, (_, i) => i)
  return (
    <div className="gm-steps">
      <button type="button" className="gm-steps__bar" aria-expanded={open} aria-label={`전체 진행: ${text}`} onClick={() => setOpen((o) => !o)}>
        <span className="gm-steps__track" aria-hidden="true">
          {steps.map((i) => (
            <span key={i} className={`gm-steps__seg${i < now ? ' gm-steps__seg--done' : i === now ? ' gm-steps__seg--now' : ''}`} />
          ))}
        </span>
        <span className="gm-steps__text">{text}</span>
      </button>
      {open && (
        <ol className="gm-steps__list" aria-label="전체 진행 단계">
          {steps.map((i) => (
            <li key={i} aria-current={i === now ? 'step' : undefined}>
              {i < now ? `${titles.get(i) ?? '지난 단계'} — 완료` : i === now ? `${phase.title} — 지금${extra ? ` (추가 절차: ${extra})` : ''}` : '남은 단계'}
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
