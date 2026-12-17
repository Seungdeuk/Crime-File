import { useCallback, useEffect, useState } from 'react'
import { clearSession, loadSession, touchSession } from './api/session.ts'
import type { StoredSession } from './api/session.ts'
import { currentPath, parseRoute } from './nav.ts'
import { ToastProvider } from './ui/index.tsx'
import { EpisodeDetail } from './screens/EpisodeDetail.tsx'
import { Home } from './screens/Home.tsx'
import { Join } from './screens/Join.tsx'
import { Room } from './screens/Room.tsx'

function RoomRoute({ code }: { code: string }) {
  const [session, setSession] = useState<StoredSession | null>(() => loadSession(code))
  // 토큰이 거절돼 입장 화면으로 온 경우의 이전 좌석 번호 (null 이면 해당 없음).
  const [lostSeat, setLostSeat] = useState<number | null>(null)

  useEffect(() => touchSession(code), [code])

  const authLost = useCallback(() => {
    setLostSeat(loadSession(code)?.seatNo ?? 0)
    clearSession(code)
    setSession(null)
  }, [code])

  if (session) return <Room code={code} session={session} onAuthLost={authLost} />
  return (
    <Join
      code={code}
      authLost={lostSeat !== null}
      lostSeat={lostSeat}
      onSession={(s) => {
        setLostSeat(null)
        setSession(s)
      }}
    />
  )
}

export default function App() {
  const [path, setPath] = useState(currentPath)
  useEffect(() => {
    const on = () => setPath(currentPath())
    window.addEventListener('popstate', on)
    return () => window.removeEventListener('popstate', on)
  }, [])
  const route = parseRoute(path)
  let screen
  if (route.name === 'room') screen = <RoomRoute key={route.code} code={route.code} />
  else if (route.name === 'episode') screen = <EpisodeDetail key={route.id} id={route.id} />
  else screen = <Home />
  return <ToastProvider>{screen}</ToastProvider>
}
