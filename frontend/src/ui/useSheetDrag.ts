import { useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'

/** 아래로 이만큼 끌면 닫고(전체 높이였으면 줄이고), 위로 이만큼 끌면 전체 높이로 편다. */
const CLOSE_PX = 90
const EXPAND_PX = 40

/**
 * 바텀 시트의 손잡이·제목 줄 드래그. 본문은 건드리지 않으므로 긴 글은 안에서 그대로 스크롤된다.
 * 두 단계 높이: 반(기본)과 전체.
 */
export function useSheetDrag(onClose: () => void) {
  const [full, setFull] = useState(false)
  const drag = useRef<{ id: number; y: number; dy: number } | null>(null)

  const move = (handle: Element, dy: number) => {
    const el = handle.closest<HTMLElement>('.cf-sheet')
    if (!el) return
    el.style.transform = dy > 0 ? `translateY(${dy}px)` : ''
    el.style.transition = dy === 0 ? '' : 'none'
  }

  const onPointerDown = (e: ReactPointerEvent<HTMLElement>) => {
    if ((e.target as Element).closest?.('button') || drag.current) return
    drag.current = { id: e.pointerId, y: e.clientY, dy: 0 }
    try {
      e.currentTarget.setPointerCapture?.(e.pointerId)
    } catch {
      /* 합성 이벤트 */
    }
  }
  const onPointerMove = (e: ReactPointerEvent<HTMLElement>) => {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    d.dy = e.clientY - d.y
    move(e.currentTarget, d.dy)
  }
  const end = (e: ReactPointerEvent<HTMLElement>, cancelled: boolean) => {
    const d = drag.current
    if (!d || d.id !== e.pointerId) return
    drag.current = null
    move(e.currentTarget, 0)
    if (cancelled) return
    if (d.dy > CLOSE_PX) {
      if (full) setFull(false)
      else onClose()
    } else if (d.dy < -EXPAND_PX) setFull(true)
  }

  return {
    full,
    reset: () => setFull(false),
    handlers: {
      onPointerDown,
      onPointerMove,
      onPointerUp: (e: ReactPointerEvent<HTMLElement>) => end(e, false),
      onPointerCancel: (e: ReactPointerEvent<HTMLElement>) => end(e, true),
    },
  }
}
