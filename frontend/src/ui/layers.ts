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
const depth = (history: History): number => Number((history.state as Record<string, unknown> | null)?.[DEPTH]) || 0
let traveling = false // 우리가 부른 history.go 의 popstate 를 기다리는 중
let scheduled = false

function sync(owner: Window) {
  scheduled = false
  // 창이 닫히거나 교체된 뒤에는 이전 층의 작업을 새 방문 기록에 적용하지 않는다.
  if (typeof window === 'undefined' || window !== owner || traveling) return
  const { history } = owner
  const cur = depth(history)
  if (stack.length > cur) {
    for (let d = cur + 1; d <= stack.length; d++) history.pushState({ [DEPTH]: d }, '')
  } else if (stack.length < cur) {
    traveling = true
    history.go(stack.length - cur)
  }
}
function scheduleSync() {
  if (scheduled || typeof window === 'undefined') return
  scheduled = true
  const owner = window
  // 같은 렌더의 해제와 재등록을 모으되 다음 이벤트 루프까지 타이머를 남기지 않는다.
  queueMicrotask(() => sync(owner))
}

if (typeof window !== 'undefined') {
  // 새로 고침으로 층 항목 위에서 시작한 경우: 열린 층이 없으므로 표시를 지운다.
  const owner = window
  if (depth(owner.history) > 0) owner.history.replaceState(null, '')
  owner.addEventListener('popstate', () => {
    if (typeof window === 'undefined' || window !== owner) return
    if (traveling) {
      traveling = false
      scheduleSync()
      return
    }
    const extra = stack.length - depth(owner.history)
    if (extra > 0) {
      // 닫기 요청 직후에는 React가 아직 층을 제거하지 않았을 수 있다.
      // 해제 효과가 동기화할 때까지 기다려 방금 빠진 항목을 다시 쌓지 않는다.
      stack.slice(-extra).reverse().forEach((l) => l.close())
      return
    }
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
      me.current = null
      scheduleSync()
    }
  }, [active])
  return useCallback(() => me.current !== null && stack[stack.length - 1] === me.current, [])
}
