import { useCallback, useEffect, useRef, type RefObject } from 'react'

/** 모바일 키보드가 올라와도 입력창이 가려지지 않게 한다(포커스 중 visualViewport 크기 변화에 맞춰 스크롤). */
export function useKeepVisible(ref: RefObject<HTMLElement | null>) {
  const focused = useRef(false)
  const reveal = useCallback(() => {
    const el = ref.current
    if (el && focused.current && typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'center' })
  }, [ref])
  useEffect(() => {
    const vv = typeof window !== 'undefined' ? window.visualViewport : null
    vv?.addEventListener('resize', reveal)
    return () => vv?.removeEventListener('resize', reveal)
  }, [reveal])
  return {
    onFocus: () => {
      focused.current = true
      // 키보드가 올라오는 시간을 조금 기다렸다가 맞춘다.
      window.setTimeout(reveal, 300)
    },
    onBlur: () => {
      focused.current = false
    },
  }
}
