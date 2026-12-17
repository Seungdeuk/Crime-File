import { useLayoutEffect, useRef } from 'react'
import type { ConnStatus } from '../hooks/useRoomState.ts'
import { useLargeText } from '../hooks/useLargeText.ts'
import { ConnectionPill } from '../ui/index.tsx'
import './components.css'

const DETAIL: Record<ConnStatus, string | null> = {
  connecting: null,
  connected: null,
  reconnecting: '연결이 끊겨 다시 연결하는 중입니다. 잠시만 기다려 주세요. 이 화면을 새로 고치거나 닫지 않으면 입력한 내용은 남아 있습니다.',
  polling: '실시간 연결이 불안정해 몇 초마다 화면을 갱신하고 있습니다. 게임은 그대로 진행할 수 있습니다.',
}

/**
 * 접속 중일 때는 작은 알약만, 문제가 있을 때는 이유와 안내 문구를 함께 보여 준다.
 * `hideWhenConnected` 이면 정상 연결에서는 아무것도 그리지 않는다(게임 화면: 상태 바의 칩 하나만 보인다).
 * 배너가 떠 있는 동안 실제 높이를 `--cf-conn-h` 로 내보내 고정 헤더가 배너 밑에서 시작하게 한다.
 */
export function ConnBanner({ status, hideWhenConnected = false }: { status: ConnStatus; hideWhenConnected?: boolean }) {
  const detail = DETAIL[status]
  const hidden = hideWhenConnected && status === 'connected'
  const large = useLargeText()
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const root = document.documentElement
    const el = ref.current
    // 큰 글자에서는 배너가 고정이 아니므로(스크롤하면 사라짐) 아래 고정 요소를 밀 필요가 없다.
    if (hidden || large || !el) {
      root.style.removeProperty('--cf-conn-h')
      return
    }
    const set = () => root.style.setProperty('--cf-conn-h', `${el.offsetHeight}px`)
    set()
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(set)
    ro?.observe(el)
    window.addEventListener('resize', set)
    return () => {
      ro?.disconnect()
      window.removeEventListener('resize', set)
      root.style.removeProperty('--cf-conn-h')
    }
  }, [hidden, status, large])
  if (hidden) return null
  return (
    <div ref={ref} className={`cf-conn cf-conn--${status}${large ? ' cf-conn--static' : ''}`} role="status">
      <ConnectionPill status={status} live={false} />
      {detail && <span className="cf-conn__text">{detail}</span>}
    </div>
  )
}
