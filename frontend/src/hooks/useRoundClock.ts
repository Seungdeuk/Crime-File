import type { StateDTO } from '../api/types.ts'
import { useCountdown } from './useCountdown.ts'

/** 남은 시간이 이 값(초) 이하이면 색과 문구로 만료 임박을 알린다. */
export const LOW_TIME_SEC = 30

/** 상태 바와 작은 고정 타이머가 함께 쓰는 라운드 시계. `shown` 이 null 이면 보여 줄 타이머가 없다. */
export function useRoundClock(state: StateDTO, clockOffset: number) {
  const phase = state.phase ?? null
  const status = state.room.status
  const ended = status === 'RESULT' || status === 'FINISHED'
  const paused = phase?.paused ?? false
  // 일시정지 중에는 서버가 시계를 멈추고 pausedRemainingMs 를 보낸다.
  const left = useCountdown(paused ? null : phase?.endsAt, clockOffset)
  const pausedSec = paused && phase?.pausedRemainingMs != null ? Math.ceil(phase.pausedRemainingMs / 1000) : null
  const shown = ended ? null : paused ? pausedSec : left
  const low = !paused && left !== null && left > 0 && left <= LOW_TIME_SEC
  const label = paused ? '정지됨' : low ? '곧 끝나요' : left === 0 ? '종료 중' : '남음'
  return { ended, paused, left, shown, low, label }
}
