import { useCallback, useEffect, useRef, useState } from 'react'
import { clearSession } from '../api/session.ts'
import type { StoredSession } from '../api/session.ts'
import { ConnBanner } from '../components/ConnBanner.tsx'
import { clearImageCache } from '../components/imageCache.ts'
import { useRoomState } from '../hooks/useRoomState.ts'
import { isLobbyStatus, navigate } from '../nav.ts'
import { Skeleton, Spinner } from '../ui/index.tsx'
import { ErrorScreen } from './ErrorScreen.tsx'
import { Lobby } from './Lobby.tsx'
import { Started } from './Started.tsx'

export function Room({
  code,
  session,
  onAuthLost,
}: {
  code: string
  session: StoredSession
  onAuthLost: () => void
}) {
  const { state, status, clockOffset, applyState, refresh, loadError, retry } = useRoomState(code, session.token, onAuthLost)
  const [left, setLeft] = useState(false)

  const onLeft = useCallback(() => {
    clearSession(code)
    setLeft(true)
    navigate('/')
  }, [code])

  // 다른 방으로 가거나, 이 방을 나가거나, 토큰이 바뀌면 받아 둔 이미지를 버린다.
  useEffect(() => () => clearImageCache(), [code, session.token])
  // 게임이 끝나거나 중단되는 순간에도 버린다 (끝난 뒤에는 다시 받으면 된다).
  const gameStatus = state?.room.status.toUpperCase()
  const prevStatus = useRef(gameStatus)
  useEffect(() => {
    const prev = prevStatus.current
    prevStatus.current = gameStatus
    if (prev && prev !== gameStatus && (gameStatus === 'FINISHED' || gameStatus === 'ABORTED')) clearImageCache()
  }, [gameStatus])

  if (left) return null

  const roomStatus = state?.room.status.toLowerCase()
  const closed = roomStatus === 'aborted' || roomStatus === 'closed'

  // 방이 없거나 만료됐으면(치명적) 열려 있던 화면 대신, 아직 상태를 못 받았으면 스켈레톤 대신 안내 화면을 보여 준다.
  const fatal = loadError === 'room_not_found' || loadError === 'room_expired'
  if (loadError && (fatal || !state)) {
    // 없는 방·만료된 방은 저장된 세션도 정리한다. 일시적 네트워크 문제에서는 세션을 지우지 않고 홈으로만 이동한다.
    return <ErrorScreen kind={loadError} onRetry={retry} onHome={fatal ? onLeft : () => navigate('/')} />
  }

  const started = !!state && !isLobbyStatus(state.room.status)
  return (
    <>
      <ConnBanner status={status} hideWhenConnected={started} />
      {!state && (
        <div className="page" aria-busy="true">
          <Spinner label="방 정보를 불러오는 중" />
          <Skeleton height="6rem" />
          <Skeleton height="10rem" />
        </div>
      )}
      {state && closed && <ErrorScreen kind={roomStatus === 'aborted' ? 'aborted' : 'closed'} onHome={onLeft} />}
      {state && !closed && isLobbyStatus(state.room.status) && (
        <Lobby code={code} token={session.token} state={state} onState={applyState} onLeft={onLeft} />
      )}
      {state && !closed && !isLobbyStatus(state.room.status) && (
        <Started
          code={code}
          token={session.token}
          state={state}
          clockOffset={clockOffset}
          connStatus={status}
          onState={applyState}
          refresh={refresh}
        />
      )}
    </>
  )
}
