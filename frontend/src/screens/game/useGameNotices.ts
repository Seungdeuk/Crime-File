import { useEffect, useRef } from 'react'
import type { StateDTO } from '../../api/types.ts'
import type { ConnStatus } from '../../hooks/useRoomState.ts'
import { feedback } from '../../ui/haptics.ts'
import { useToast } from '../../ui/toast.ts'

/**
 * 내 화면의 상태가 바뀐 것만 알린다. 서버가 이 참가자에게 보낸 state 만 읽으므로 남의 비공개 정보는 알 수 없다.
 * 처음 받은 상태(접속·새로고침)는 기준일 뿐 알리지 않는다.
 */
export function useGameNotices(state: StateDTO, connStatus?: ConnStatus): void {
  const { show } = useToast()
  const prev = useRef<StateDTO | null>(null)
  const down = useRef(false)

  useEffect(() => {
    const before = prev.current
    prev.current = state
    if (!before) return
    const had = new Map((before.evidence?.mine ?? []).map((c) => [c.ref, c.shared]))
    const mine = state.evidence?.mine ?? []
    const found = mine.filter((c) => !had.has(c.ref)).length
    if (found > 0 && state.room.status === 'RUNNING') {
      show(`새 증거 ${found}건을 발견했습니다.`, 'ok', 3000)
      feedback('found')
    }
    if (mine.some((c) => c.shared && had.get(c.ref) === false)) {
      show('내 증거가 공용 증거함에 올라갔습니다.', 'ok', 3000)
      feedback('done')
    }
    const sameRound = before.phase?.roundId === state.phase?.roundId && before.phase?.stage === state.phase?.stage
    if (sameRound && before.roundReady?.you === false && state.roundReady?.you) {
      show('동의했습니다. 다른 참가자를 기다립니다.', 'ok', 3000)
      feedback('done')
    }
    if (before.vote?.youVoted === false && state.vote?.youVoted) {
      show('투표를 제출했습니다.', 'ok', 3000)
      feedback('done')
    }
    if (!sameRound && state.phase) feedback('round')
    if ((before.result?.step ?? 0) < 3 && (state.result?.step ?? 0) >= 3) feedback('reveal')
  }, [state, show])

  useEffect(() => {
    if (connStatus === 'reconnecting' && !down.current) {
      down.current = true
      show('연결이 끊겼습니다. 다시 연결하는 중입니다.', 'error', 4000)
      feedback('error')
    } else if (connStatus === 'connected' && down.current) {
      down.current = false
      show('다시 연결되었습니다.', 'ok', 3000)
    }
  }, [connStatus, show])
}
