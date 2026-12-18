// 로컬 합성 게임 전용. 본문, 방 코드, 사용자 입력은 수집하거나 출력하지 않는다.
import assert from 'node:assert/strict'

export async function measure(tab, screen) {
  // 등장·누름 효과의 일시적인 scale 변환이 끝난 후 실제 터치 영역을 잰다.
  await tab.fn(async () => {
    await Promise.allSettled(document.getAnimations().filter(a =>
      a.playState === 'running' && a.effect.getComputedTiming().endTime < 1500 &&
      a.effect.getKeyframes().some(k => k.transform)).map(a => a.finished))
  })
  const m = await tab.fn(() => {
    const issues = []
    const visible = el => el.getClientRects().length && getComputedStyle(el).visibility === 'visible'
    const id = el => el.tagName + '.' + el.classList[0]
    const layout = document.documentElement
    const controls = [...document.querySelectorAll('button, a[href], textarea, input:not([type=radio],[type=checkbox]), label:has(input[type=radio]), [role=button], summary')].filter(visible)
    for (const el of controls) {
      const { width, height } = el.getBoundingClientRect()
      if (width < 48 || height < 48) issues.push('터치 ' + id(el) + ' ' + width + '×' + height)
      if (el.matches('input, textarea') && parseFloat(getComputedStyle(el).fontSize) < 16) issues.push('입력 ' + id(el))
    }
    for (const el of document.querySelectorAll('button, p, h1, h2, h3, h4, .gm-status__time, .gm-mini__time, .cf-doc, .cf-tabs, .eb-item-title, .vp-name')) {
      if (!visible(el) || !el.clientWidth) continue
      const style = getComputedStyle(el)
      if (el.scrollWidth > el.clientWidth + 1 && ['hidden','clip'].includes(style.overflowX) ||
          el.scrollHeight > el.clientHeight + 1 && ['hidden','clip'].includes(style.overflowY)) issues.push('잘림 ' + id(el))
    }
    return { width: innerWidth, overflow: layout.scrollWidth - innerWidth, controls: controls.length, issues: [...new Set(issues)] }
  })
  if (m.issues.length || m.overflow > 1) console.error('화면 점검', screen, m)
  assert(m.overflow <= 1 && m.issues.length === 0, '화면 측정 실패')
  tab.touchCount = (tab.touchCount || 0) + m.controls
  tab.measures = (tab.measures || 0) + 1
}
