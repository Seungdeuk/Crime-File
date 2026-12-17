import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { StateDTO } from '../../api/types.ts'
import { formatSeconds } from '../../hooks/useCountdown.ts'
import { useRoundClock } from '../../hooks/useRoundClock.ts'
import { Icon } from '../../ui/index.tsx'

/**
 * 큰 글자·낮은 화면에서 헤더 고정이 풀렸을 때, 상태 바의 타이머가 화면 위로 사라지면 나타나는 한 줄짜리 고정 타이머.
 * 상태 바 타이머의 시각적 사본이므로 화면 읽기에서는 숨긴다(aria-live 없음 → 매초 읽지 않는다).
 * 보이는 동안 높이를 `--cf-mini-h` 로 내보내, 포커스·스크롤 이동 대상과 바텀시트가 그 밑에 놓이게 한다.
 */
export function MiniTimer({
  state,
  clockOffset,
  head,
  reconnecting = false,
}: {
  state: StateDTO
  clockOffset: number
  head: HTMLElement | null
  /** 연결이 끊긴 상태. 큰 글자에서는 장애 배너가 스크롤과 함께 사라지므로 여기에도 보여 준다. */
  reconnecting?: boolean
}) {
  const { shown, paused, low, label } = useRoundClock(state, clockOffset)
  const [away, setAway] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  const check = useCallback(() => {
    const target = head?.querySelector('.gm-status__time')
    if (!target) {
      setAway(false)
      return
    }
    const top = parseFloat(document.documentElement.style.getPropertyValue('--cf-conn-h')) || 0
    setAway(target.getBoundingClientRect().bottom <= top)
  }, [head])

  // 라운드 안내·배너처럼 상태가 바뀌어 위치가 밀리는 경우까지 렌더마다 다시 확인한다(값이 같으면 다시 그리지 않음).
  useEffect(() => {
    const id = window.requestAnimationFrame(check)
    return () => window.cancelAnimationFrame(id)
  })
  useEffect(() => {
    window.addEventListener('scroll', check, { passive: true })
    window.addEventListener('resize', check)
    return () => {
      window.removeEventListener('scroll', check)
      window.removeEventListener('resize', check)
    }
  }, [check])

  const visible = away && shown != null
  useLayoutEffect(() => {
    const el = ref.current
    if (!visible || !el) return
    const root = document.documentElement
    root.style.setProperty('--cf-mini-h', `${el.offsetHeight}px`)
    return () => {
      root.style.removeProperty('--cf-mini-h')
    }
  })

  if (!visible) return null
  return (
    <div ref={ref} className={`gm-mini${paused ? ' gm-mini--paused' : ''}${low ? ' gm-mini--low' : ''}`} aria-hidden="true">
      {paused && <Icon name="pause" size={16} />}
      {(paused || !reconnecting) && <span className="gm-mini__label">{paused ? '일시정지' : label}</span>}
      <span className="gm-mini__time">{formatSeconds(shown)}</span>
      {reconnecting && <span className="gm-mini__conn">재연결 중</span>}
    </div>
  )
}
