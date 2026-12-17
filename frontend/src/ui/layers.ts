import { useCallback, useEffect, useRef } from 'react'

/**
 * 겹쳐 열리는 층(시트, 전체화면 이미지 뷰어 등)의 순서를 기억한다.
 * 모두 document 에 keydown 을 걸기 때문에, Esc·Tab 같은 키는 가장 위에 열린 층만 처리해야 한다.
 *
 * 뒤로 가기: 층 하나마다 같은 주소의 history 항목을 하나 쌓아, 뒤로 가기는 가장 위 층만 닫고 화면은 떠나지 않는다.
 * 버튼·Esc 로 닫으면 쌓은 항목을 되돌린다. 동기화는 한 박자 늦춰서 한다(StrictMode 의 해제→재등록은 변화 없음으로 합쳐진다).
 */
interface Layer {
  close: () => void
}
const stack: Layer[] = []

const DEPTH = 'cfDepth'
const depth = (): number => Number((window.history.state as Record<string, unknown> | null)?.[DEPTH]) || 0
let traveling = false // 우리가 부른 history.go 의 popstate 를 기다리는 중
let scheduled = false

function sync() {
  scheduled = false
  if (traveling) return
  const cur = depth()
  if (stack.length > cur) {
    for (let d = cur + 1; d <= stack.length; d++) window.history.pushState({ [DEPTH]: d }, '')
  } else if (stack.length < cur) {
    traveling = true
    window.history.go(stack.length - cur)
  }
}
function scheduleSync() {
  if (scheduled) return
  scheduled = true
  window.setTimeout(sync, 0)
}

if (typeof window !== 'undefined') {
  // 새로 고침으로 층 항목 위에서 시작한 경우: 열린 층이 없으므로 표시를 지운다.
  if (depth() > 0) window.history.replaceState(null, '')
  window.addEventListener('popstate', () => {
    if (traveling) {
      traveling = false
      scheduleSync()
      return
    }
    const extra = stack.length - depth()
    if (extra > 0) stack.slice(-extra).reverse().forEach((l) => l.close())
    scheduleSync()
  })
}

/** `active` 인 동안 이 컴포넌트를 층 스택에 올린다. 반환 함수는 "지금 내가 가장 위 층인가" 를 알려 준다. */
export function useLayer(active: boolean, onClose: () => void): () => boolean {
  const closeRef = useRef(onClose)
  useEffect(() => {
    closeRef.current = onClose
  }, [onClose])
  const me = useRef<Layer | null>(null)
  useEffect(() => {
    if (!active) return
    const layer: Layer = { close: () => closeRef.current() }
    me.current = layer
    stack.push(layer)
    scheduleSync()
    return () => {
      const i = stack.lastIndexOf(layer)
      if (i >= 0) stack.splice(i, 1)
      scheduleSync()
    }
  }, [active])
  return useCallback(() => me.current !== null && stack[stack.length - 1] === me.current, [])
}
