/** 고정된 연결 경고와 상단 바 바로 밑에 목적지를 둔다. */
export function jumpToStep(selector: string) {
  const target = document.querySelector<HTMLElement>(selector)
  if (!target) return
  const bar = document.querySelector('.gm-head:not(.gm-head--static)') ?? document.querySelector('.gm-mini')
  const inset = bar ? (parseFloat(getComputedStyle(bar).top) || 0) + bar.getBoundingClientRect().height : 0
  // 긴 헤더가 화면 밖으로 나간 뒤에 생성되는 미니 타이머도 고려한다.
  const minimum = document.querySelector('.gm-head--static') ? 48 : 0
  const y = window.scrollY + target.getBoundingClientRect().top - Math.max(inset, minimum) - 8
  const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  window.scrollTo({ top: Math.max(0, y), behavior: reduceMotion ? 'instant' : 'smooth' })
}
