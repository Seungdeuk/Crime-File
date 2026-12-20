import { useLayoutEffect, type RefObject } from 'react'

/** 하단 탭과 진행 영역의 실측 높이를 각각 내보낸다. 본문 여백·토스트·고정 버튼 줄이 이 값을 쓴다. */
export function useNavHeight(target: RefObject<HTMLElement | null> | HTMLElement | null, property: '--cf-tabs-h' | '--cf-action-h'): void {
  useLayoutEffect(() => {
    const root = document.documentElement
    const el = (target instanceof HTMLElement ? target : target?.current?.firstElementChild) as HTMLElement | null
    if (!el) return
    const set = () => {
      const fixed = window.getComputedStyle(el).position === 'fixed'
      if (fixed && el.offsetHeight > 0) root.style.setProperty(property, `${el.offsetHeight}px`)
      else root.style.removeProperty(property)
    }
    set()
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(set)
    ro?.observe(el, { box: 'border-box' })
    window.addEventListener('resize', set)
    return () => {
      ro?.disconnect()
      window.removeEventListener('resize', set)
      root.style.removeProperty(property)
    }
  }, [target, property])
}
