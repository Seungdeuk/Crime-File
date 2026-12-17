import { useEffect, useState } from 'react'

/** 글자 배율이 이 값(기본 16px 대비) 이상이면 '큰 글자' 로 본다. */
export const LARGE_TEXT_RATIO = 1.25

function rootRatio(): number {
  if (typeof window === 'undefined') return 1
  const px = parseFloat(window.getComputedStyle(document.documentElement).fontSize)
  return Number.isFinite(px) && px > 0 ? px / 16 : 1
}

/**
 * 사용자가 글자를 크게 키웠는지(루트 글자 크기 기준). 큰 글자에서는 고정 헤더·배너가 화면을 덮으므로
 * 호출한 쪽에서 고정(sticky)을 풀거나 줄 바꿈형으로 바꾼다. 루트 style 변경·창 크기 변경에 반응한다.
 */
export function useLargeText(): boolean {
  const [large, setLarge] = useState(() => rootRatio() >= LARGE_TEXT_RATIO)
  useEffect(() => {
    const check = () => setLarge(rootRatio() >= LARGE_TEXT_RATIO)
    check()
    window.addEventListener('resize', check)
    const mo = typeof MutationObserver === 'undefined' ? null : new MutationObserver(check)
    mo?.observe(document.documentElement, { attributes: true, attributeFilter: ['style', 'class'] })
    return () => {
      window.removeEventListener('resize', check)
      mo?.disconnect()
    }
  }, [])
  return large
}

/**
 * 고정 헤더(폰에서는 하단 탭 포함)가 화면 높이의 35% 를 넘으면 true(25% 밑으로 내려가야 다시 false: 줄 바꿈으로 높이가 바뀌어도 깜빡이지 않게).
 * 화면 폭이 바뀌면(회전) 이전 판정을 버리고 35% 기준으로 새로 본다. 고정을 푼 배치가 고정 배치보다 낮지 않아 오가며 깜빡이지 않는다.
 * 큰 글자(useLargeText)면 항상 true.
 */
export function useHeaderTooTall(el: HTMLElement | null, large: boolean): boolean {
  const [tall, setTall] = useState(false)
  useEffect(() => {
    if (!el) return
    let width = window.innerWidth
    const check = () => {
      // 폰에서는 하단 탭도 화면을 차지하므로 함께 센다.
      const nav = parseFloat(document.documentElement.style.getPropertyValue('--cf-nav-h')) || 0
      const h = el.offsetHeight + nav
      const vh = window.innerHeight
      if (!vh) return
      const rotated = window.innerWidth !== width
      width = window.innerWidth
      setTall((prev) => (prev && !rotated ? h > vh * 0.25 : h > vh * 0.35))
    }
    check()
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(check)
    ro?.observe(el)
    window.addEventListener('resize', check)
    return () => {
      ro?.disconnect()
      window.removeEventListener('resize', check)
    }
  }, [el])
  return large || tall
}
