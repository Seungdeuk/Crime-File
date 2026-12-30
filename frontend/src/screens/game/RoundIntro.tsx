import { useEffect, useState } from 'react'
import type { StateDTO } from '../../api/types.ts'
import { phaseLabel, subjectParticle } from '../../game/names.ts'
import { Button } from '../../ui/index.tsx'

/** 안내가 저절로 사라지는 시간 (ms). */
export const ROUND_INTRO_MS = 1500

/**
 * 라운드가 바뀔 때 라운드 이름만 잠깐(1.5초) 보여 주는 전환 안내. 진행자 안내는 McCard 가 보여 주므로 여기서 반복하지 않는다. 탭하면 바로 닫힌다.
 * 처음 들어오면 첫 단계에서만 안내한다. 화면 읽기 프로그램용 live region 은 항상 존재하고,
 * 애니메이션 없이 나타났다 사라진다.
 */
export function RoundIntro({ state }: { state: StateDTO }) {
  const phase = state.phase
  const key = phase ? `${phase.roundId}:${phase.stage}` : ''
  const kind = phaseLabel(state) || '새 라운드'
  const [prevKey, setPrevKey] = useState(key)
  const [visible, setVisible] = useState(phase?.type === 'briefing' && phase.roundIndex === 0 && phase.endsAt == null)
  if (key !== prevKey) {
    setPrevKey(key)
    setVisible(key !== '')
  }
  useEffect(() => {
    if (!visible) return
    const id = window.setTimeout(() => setVisible(false), ROUND_INTRO_MS)
    return () => window.clearTimeout(id)
  }, [visible, key])

  return (
    <div role="status" aria-live="polite" className="gm-intro-live">
      {visible && phase && (
        <div className="gm-intro" onClick={() => setVisible(false)}>
          <div>
            <p className="gm-intro__kind">{kind}{subjectParticle(kind)} 시작되었습니다</p>
            <h3 className="gm-intro__title">{phase.title}</h3>
          </div>
          <Button small tone="ghost" onClick={(e) => { e.stopPropagation(); setVisible(false) }} aria-label="라운드 안내 닫기">
            닫기
          </Button>
        </div>
      )}
    </div>
  )
}
