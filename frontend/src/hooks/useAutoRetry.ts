import { useEffect, useRef } from 'react'

export const AUTO_RETRY_MS = 5000

/**
 * `active`(일시 장애로 불러오기에 실패한 상태)이면 실패 하나당 한 번만 `retry` 를 부른다: `ms` 뒤, 또는 네트워크·화면 복귀 때 바로.
 * 다음 시도는 그 요청이 **끝나서 다시 실패한 뒤**(`failure` 값이 바뀐 뒤)에만 예약하므로, 응답이 늦어도 진행 중인 요청을 버리지 않는다.
 * 숨은 탭에서는 기다린다. 404·401·429 처럼 다시 해도 소용없는 실패에는 쓰지 않는다.
 */
export function useAutoRetry(active: boolean, retry: () => void, failure: number, ms = AUTO_RETRY_MS): void {
  const ref = useRef(retry)
  useEffect(() => {
    ref.current = retry
  }, [retry])
  useEffect(() => {
    if (!active) return
    let done = false
    const run = () => {
      if (done || document.visibilityState === 'hidden') return
      done = true
      ref.current()
    }
    // 타이머가 지날 때 숨은 탭이었으면 화면 복귀 때 실행된다.
    const id = window.setTimeout(run, ms)
    window.addEventListener('online', run)
    document.addEventListener('visibilitychange', run)
    return () => {
      window.clearTimeout(id)
      window.removeEventListener('online', run)
      document.removeEventListener('visibilitychange', run)
    }
  }, [active, failure, ms])
}
