import { useEffect, useState } from 'react'

/** 서버 기준 남은 초. now 는 이 기기의 Date.now(), clockOffset 은 serverTime - Date.now() (상태 수신 시점). */
export function remainingSeconds(endsAt: number, now: number, clockOffset: number): number {
  return Math.max(0, Math.ceil((endsAt - (now + clockOffset)) / 1000))
}

/**
 * Seconds remaining until endsAt (server ms), using a server clock offset.
 * 탭이 백그라운드였다가 돌아오면 (타이머가 멈추거나 느려졌어도) visibilitychange/focus/pageshow 즉시 다시 계산한다.
 * 값은 매 틱마다 endsAt 과 서버 보정 시각으로 새로 계산하므로 누적 오차가 없다.
 */
export function useCountdown(endsAt: number | null | undefined, clockOffset: number): number | null {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (endsAt == null) return
    const tick = () => setNow(Date.now())
    tick()
    const id = window.setInterval(tick, 500)
    const onVisible = () => {
      if (document.visibilityState === 'visible') tick()
    }
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('focus', tick)
    window.addEventListener('pageshow', tick)
    return () => {
      window.clearInterval(id)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('focus', tick)
      window.removeEventListener('pageshow', tick)
    }
  }, [endsAt])
  if (endsAt == null) return null
  return remainingSeconds(endsAt, now, clockOffset)
}

export function formatSeconds(total: number): string {
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${m}:${String(s).padStart(2, '0')}`
}
