import { useEffect, type RefObject } from 'react'

/** 탭이 화면 아래에 고정돼 있으면(폰) 그 높이를 `--cf-nav-h` 로 내보낸다. 본문 여백·토스트·고정 버튼 줄이 이 값을 쓴다. */
export function useNavHeight(wrap: RefObject<HTMLElement | null>, deps: unknown): void {
  useEffect(() => {
    const root = document.documentElement
    const el = wrap.current?.firstElementChild as HTMLElement | null | undefined
    if (!el) return
    const set = () => {
      const fixed = window.getComputedStyle(el).position === 'fixed'
      if (fixed && el.offsetHeight > 0) root.style.setProperty('--cf-nav-h', `${el.offsetHeight}px`)
      else root.style.removeProperty('--cf-nav-h')
    }
    set()
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(set)
    ro?.observe(el, { box: 'border-box' })
    window.addEventListener('resize', set)
    return () => {
      ro?.disconnect()
      window.removeEventListener('resize', set)
      root.style.removeProperty('--cf-nav-h')
    }
  }, [wrap, deps])
}
