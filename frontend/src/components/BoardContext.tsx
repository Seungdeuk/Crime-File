import { RestorationProvider } from './RestorationProvider.tsx'
import { useCallback, useMemo, useState, type ReactNode } from 'react'
import type { StateDTO } from '../api/types.ts'
import { useBoard } from '../hooks/useBoard.ts'
import { VisibleCards } from './visibleCards.ts'
import { BoardCtx } from './boardCtx.ts'

/**
 * 게임 화면에서 개인 수사 기록(메모·별표)을 한 곳에서 관리한다. 증거함 탭과 조사 결과 시트가 같은 메모를 쓰므로
 * 서로 덮어쓰지 않는다. 누군가 처음 필요로 할 때(want) 불러온다.
 */
export function BoardProvider({ code, token, state, children }: { code: string; token: string; state: StateDTO; children: ReactNode }) {
  const status = state.room.status
  const active = status === 'RUNNING' || status === 'RESULT' || status === 'FINISHED'
  const writable = status === 'RUNNING' || status === 'RESULT'
  const [wanted, setWanted] = useState(false)
  const board = useBoard(code, token, active && wanted, writable)
  const want = useCallback(() => setWanted(true), [])
  const value = useMemo(() => ({ board, want, writable }), [board, want, writable])
  const cards = useMemo(() => [...(state.evidence?.mine ?? []), ...(state.evidence?.shared ?? [])], [state.evidence])
  return <BoardCtx.Provider value={value}><VisibleCards.Provider value={cards}><RestorationProvider key={token}>{children}</RestorationProvider></VisibleCards.Provider></BoardCtx.Provider>
}
