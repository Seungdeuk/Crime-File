import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent } from 'react'
import { createPortal } from 'react-dom'
import { Button, Icon, Skeleton } from '../ui/index.tsx'
import { useLayer } from '../ui/layers.ts'
import { ImageWait } from './ImageWait.tsx'
import { IMAGE_FAIL_TEXT, useAuthImage, useInView } from './useAuthImage.ts'
import {
  IDENTITY,
  clampPan,
  distance,
  doubleTap,
  keyPan,
  midpoint,
  pinch,
  stepZoom,
  transformCss,
  zoomAt,
  type Point,
  type Size,
  type Transform,
} from './viewerMath.ts'
import { Tm } from '../ui/TimeText.tsx'
import './board.css'

export interface ViewerImage {
  url: string
  alt?: string | null
  /** 그림 속 글자나 내용을 글로 옮긴 판독 텍스트. 그림이 안 보이거나 실패해도 읽을 수 있다. */
  transcript?: string | null
}

const PAN_STEP = 48
const TAP_MOVE = 10
const TAP_MS = 300
const DOUBLE_TAP_MS = 350
const DOUBLE_TAP_DIST = 40

function altOf(image: ViewerImage): string {
  return image.alt?.trim() || '증거 이미지'
}

/** 전체화면 뷰어. `src` 가 있으면(이미 받은 object URL) 다시 요청하지 않는다. */
export function FullScreenViewer({
  image,
  token,
  src,
  onClose,
}: {
  image: ViewerImage
  token: string
  src?: string | null
  onClose: () => void
}) {
  const own = useAuthImage(image.url, token, !src)
  const objectUrl = src ?? own.objectUrl
  const failed = !src && own.failed
  const alt = altOf(image)

  const isTop = useLayer(true, onClose)
  const rootRef = useRef<HTMLDivElement>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const imgRef = useRef<HTMLImageElement>(null)
  const tRef = useRef<Transform>(IDENTITY)
  const [t, setT] = useState<Transform>(IDENTITY)
  // 더블탭·더블클릭이 끝나기 전에 첫 탭으로 뷰어가 닫히지 않도록 한다.
  const pendingClose = useRef<number | null>(null)
  const suppressClick = useRef(false)
  const cancelClose = useCallback(() => {
    if (pendingClose.current !== null) window.clearTimeout(pendingClose.current)
    pendingClose.current = null
  }, [])
  useEffect(() => cancelClose, [cancelClose])
  const tapToClose = (e: ReactMouseEvent<HTMLDivElement>) => {
    const target = e.target as Element
    if (target.closest('button') || suppressClick.current || !isTop()) return
    if (!stageRef.current?.contains(target)) {
      onClose()
      return
    }
    cancelClose()
    pendingClose.current = window.setTimeout(() => {
      pendingClose.current = null
      if (isTop()) onClose()
    }, DOUBLE_TAP_MS)
  }
  const apply = useCallback((next: Transform) => {
    cancelClose()
    tRef.current = next
    setT(next)
  }, [cancelClose])

  const metrics = useCallback((): { base: Size; stage: Size; center: Point } => {
    const r = stageRef.current?.getBoundingClientRect()
    const img = imgRef.current
    return {
      base: { w: img?.offsetWidth ?? 0, h: img?.offsetHeight ?? 0 },
      stage: { w: r?.width ?? 0, h: r?.height ?? 0 },
      center: { x: (r?.left ?? 0) + (r?.width ?? 0) / 2, y: (r?.top ?? 0) + (r?.height ?? 0) / 2 },
    }
  }, [])

  // 열릴 때 포커스를 대화상자로 옮기고, 닫히면 원래 요소로 되돌린다. body 스크롤 잠금.
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    rootRef.current?.focus()
    return () => {
      document.body.style.overflow = prevOverflow
      prev?.focus?.()
    }
  }, [])

  const zoomBy = useCallback(
    (dir: 1 | -1) => {
      const { base, stage } = metrics()
      apply(stepZoom(tRef.current, dir, base, stage))
    },
    [metrics, apply],
  )

  // 확대·축소 한계에서 포커스를 가진 버튼이 비활성화되면 포커스가 body 로 빠진다: 대화상자 안의 쓸 수 있는 버튼으로 옮긴다.
  useLayoutEffect(() => {
    const root = rootRef.current
    if (!root || !isTop()) return
    const cur = document.activeElement
    if (cur === document.body || (cur instanceof HTMLButtonElement && cur.disabled && root.contains(cur))) {
      const next = root.querySelector<HTMLElement>('.iv-bar button:not(:disabled)')
      if (next) next.focus()
      else root.focus()
    }
  }, [t, isTop])

  // 키보드: + - 0 방향키 Esc, Tab 은 대화상자 안에서만 순환.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!isTop()) return
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      } else if (e.key === '+' || e.key === '=') {
        e.preventDefault()
        zoomBy(1)
      } else if (e.key === '-' || e.key === '_') {
        e.preventDefault()
        zoomBy(-1)
      } else if (e.key === '0') {
        e.preventDefault()
        apply(IDENTITY)
      } else if (e.key.startsWith('Arrow')) {
        if (tRef.current.scale <= 1) return
        e.preventDefault()
        const { base, stage } = metrics()
        const dx = e.key === 'ArrowLeft' ? PAN_STEP : e.key === 'ArrowRight' ? -PAN_STEP : 0
        const dy = e.key === 'ArrowUp' ? PAN_STEP : e.key === 'ArrowDown' ? -PAN_STEP : 0
        apply(keyPan(tRef.current, dx, dy, base, stage))
      } else if (e.key === 'Tab') {
        const root = rootRef.current
        if (!root) return
        const items = Array.from(root.querySelectorAll<HTMLElement>('button:not(:disabled)'))
        if (items.length === 0) {
          e.preventDefault()
          return
        }
        const first = items[0]
        const last = items[items.length - 1]
        const cur = document.activeElement
        if (e.shiftKey && (cur === first || cur === root)) {
          e.preventDefault()
          last.focus()
        } else if (!e.shiftKey && cur === last) {
          e.preventDefault()
          first.focus()
        } else if (!root.contains(cur)) {
          e.preventDefault()
          first.focus()
        }
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose, zoomBy, apply, metrics, isTop])

  // 휠 확대(페이지가 같이 스크롤되지 않도록 passive: false).
  useEffect(() => {
    const el = stageRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const { base, stage, center } = metrics()
      const factor = Math.exp(-e.deltaY * 0.002)
      const cur = tRef.current
      apply(zoomAt(cur, cur.scale * factor, { x: e.clientX - center.x, y: e.clientY - center.y }, base, stage))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [metrics, apply, objectUrl])

  // 포인터: 1개 = 드래그 이동(확대 시), 2개 = 핀치, 빠른 두 번 탭 = 더블탭.
  const pointers = useRef(new Map<number, Point>())
  const gesture = useRef<{
    startT: Transform
    startDist: number
    startMid: Point
    dragFrom: Point | null
    moved: number
    downAt: number
    touch: boolean
  }>({ startT: IDENTITY, startDist: 0, startMid: { x: 0, y: 0 }, dragFrom: null, moved: 0, downAt: 0, touch: false })
  const touchDoubleAt = useRef(0)
  const lastTap = useRef<{ at: number; p: Point } | null>(null)

  const rel = (e: { clientX: number; clientY: number }, center: Point): Point => ({ x: e.clientX - center.x, y: e.clientY - center.y })

  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if ((e.target as Element).closest('button')) return
    const { center } = metrics()
    const p = rel(e, center)
    try {
      e.currentTarget.setPointerCapture?.(e.pointerId)
    } catch {
      /* 합성 이벤트 등에서는 무시 */
    }
    pointers.current.set(e.pointerId, p)
    const g = gesture.current
    if (pointers.current.size === 1) {
      g.moved = 0
      g.downAt = Date.now()
      g.touch = e.pointerType === 'touch' || e.pointerType === 'pen'
      g.startT = tRef.current
      g.dragFrom = p
    } else if (pointers.current.size === 2) {
      const [a, b] = Array.from(pointers.current.values())
      g.startT = tRef.current
      g.startDist = distance(a, b)
      g.startMid = midpoint(a, b)
      g.dragFrom = null
      g.moved = TAP_MOVE + 1 // 두 손가락 동작은 탭이 아니다
    }
  }

  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!pointers.current.has(e.pointerId)) return
    const { base, stage, center } = metrics()
    const p = rel(e, center)
    pointers.current.set(e.pointerId, p)
    const g = gesture.current
    if (pointers.current.size >= 2) {
      const [a, b] = Array.from(pointers.current.values())
      apply(pinch(g.startT, g.startDist, g.startMid, distance(a, b), midpoint(a, b), base, stage))
    } else if (g.dragFrom) {
      const dx = p.x - g.dragFrom.x
      const dy = p.y - g.dragFrom.y
      g.moved = Math.max(g.moved, Math.hypot(dx, dy))
      if (g.startT.scale > 1) apply(clampPan({ scale: g.startT.scale, x: g.startT.x + dx, y: g.startT.y + dy }, base, stage))
    }
  }

  const endPointer = (e: ReactPointerEvent<HTMLDivElement>, cancelled: boolean) => {
    if (!pointers.current.has(e.pointerId)) return
    const { base, stage, center } = metrics()
    const p = rel(e, center)
    pointers.current.delete(e.pointerId)
    const g = gesture.current
    if (pointers.current.size === 1) {
      // 핀치가 끝나고 한 손가락이 남으면 그 자리에서 드래그를 이어 간다.
      const [rest] = Array.from(pointers.current.values())
      g.startT = tRef.current
      g.dragFrom = rest
    } else if (pointers.current.size === 0) {
      suppressClick.current = cancelled || !g.dragFrom || g.moved > TAP_MOVE || distance(g.dragFrom, p) > TAP_MOVE || Date.now() - g.downAt > TAP_MS
      const isTap = !suppressClick.current && g.touch
      g.dragFrom = null
      if (isTap) {
        const now = Date.now()
        const prev = lastTap.current
        if (prev && now - prev.at <= DOUBLE_TAP_MS && distance(prev.p, p) <= DOUBLE_TAP_DIST) {
          suppressClick.current = true
          lastTap.current = null
          touchDoubleAt.current = now
          apply(doubleTap(tRef.current, p, base, stage))
        } else {
          lastTap.current = { at: now, p }
        }
      }
    }
  }

  const onDoubleClick = (e: ReactMouseEvent<HTMLDivElement>) => {
    // 마우스 더블클릭. 터치 더블탭은 포인터 이벤트로 이미 처리했으므로 중복 처리하지 않는다.
    if (Date.now() - touchDoubleAt.current < 600) return
    const { base, stage, center } = metrics()
    apply(doubleTap(tRef.current, rel(e, center), base, stage))
  }

  const onImgLoad = () => {
    const { base, stage } = metrics()
    apply(clampPan(tRef.current, base, stage))
  }

  const zoomed = t.scale > 1.01
  // 시트 같은 다른 대화상자 안에서 열려도 body 로 꺼내 그려, 바깥 층의 포커스 순환·스크롤·닫기와 섞이지 않게 한다.
  return createPortal(
    <div
      ref={rootRef}
      className="iv-overlay"
      role="dialog"
      aria-modal="true"
      aria-label={`${alt} 크게 보기`}
      tabIndex={-1}
      onPointerDownCapture={() => { cancelClose(); suppressClick.current = false }}
      onClick={tapToClose}
    >
      <div className="iv-bar">
        <Button small aria-label="축소" onClick={() => zoomBy(-1)} disabled={!zoomed}>
          <Icon name="zoomout" />
        </Button>
        <Button small aria-label="확대" onClick={() => zoomBy(1)} disabled={t.scale >= 5}>
          <Icon name="zoomin" />
        </Button>
        <Button small tone="ghost" aria-label="원래 크기로" onClick={() => apply(IDENTITY)} disabled={!zoomed && t.x === 0 && t.y === 0}>
          원래대로
        </Button>
        <span className="iv-spacer" />
        <span className="iv-zoom-text" aria-live="polite">{Math.round(t.scale * 100)}%</span>
        <Button small aria-label="닫기" onClick={onClose}>
          <Icon name="close" /> 닫기
        </Button>
      </div>
      <div
        ref={stageRef}
        className={`iv-stage${zoomed ? ' iv-stage--zoomed' : ''}`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={(e) => endPointer(e, false)}
        onPointerCancel={(e) => endPointer(e, true)}
        onDoubleClick={onDoubleClick}
      >
        {objectUrl ? (
          <img
            ref={imgRef}
            className="iv-full"
            src={objectUrl}
            alt={alt}
            draggable={false}
            onLoad={onImgLoad}
            style={{ transform: transformCss(t) }}
          />
        ) : failed ? (
          <div className="iv-msg" role="status">
            <p>{IMAGE_FAIL_TEXT}</p>
            <Button small onClick={own.retry}>다시 시도</Button>
          </div>
        ) : (
          <div className="iv-msg" aria-busy="true" role="status">
            <Skeleton height="40vh" width="min(80vw, 30rem)" />
            <ImageWait />
          </div>
        )}
      </div>
      <div className="iv-caption">
        <p className="iv-alt-text">{alt}</p>
        {image.transcript && (
          <p className={failed ? 'iv-transcript' : 'sr-only'}>
            <strong>판독 텍스트</strong>
            <br />
            <Tm text={image.transcript} />
          </p>
        )}
        <p className="iv-help">한 번 탭하면 닫힙니다. 두 번 탭하거나 두 손가락을 벌려 확대하고 끌어서 이동하세요.</p>
      </div>
    </div>,
    document.body,
  )
}

function Thumb({ image, token, onOpen, large }: { image: ViewerImage; token: string; onOpen: () => void; large: boolean }) {
  const [ref, seen] = useInView<HTMLDivElement>()
  const { objectUrl, failed, retry } = useAuthImage(image.url, token, seen)
  const alt = altOf(image)
  return (
    <div ref={ref} className={`iv-thumb${large ? ' iv-thumb--large' : ''}`}>
      {failed ? (
        <div className="iv-thumb-fail" role="status">
          <p>{IMAGE_FAIL_TEXT}</p>
          <Button small onClick={retry}>다시 시도</Button>
          {image.transcript && <p className="iv-alt"><Tm text={image.transcript} /></p>}
        </div>
      ) : objectUrl ? (
        <button type="button" className="iv-thumb-btn" onClick={onOpen} aria-label={`${alt} 크게 보기`}>
          <img src={objectUrl} alt={alt} draggable={false} />
          <span className="iv-thumb-hint" aria-hidden="true"><Icon name="fullscreen" size={16} /> 크게 보기</span>
        </button>
      ) : (
        <>
          <div className="iv-ph" aria-busy="true" aria-label={`${alt} 불러오는 중`} role="img">
            <Skeleton height="100%" />
          </div>
          <ImageWait />
        </>
      )}
    </div>
  )
}

/**
 * 이미지 목록. 하나를 탭하면 전체화면 뷰어(확대·축소·핀치·더블탭·드래그·키보드·판독 텍스트)가 열린다.
 * `variant="large"` 는 증거 사진처럼 한 장을 크게 보여 줄 때. 보이기 전에는 이미지를 요청하지 않는다.
 */
export default function ImageViewer({
  images,
  token,
  variant = 'grid',
}: {
  images: ViewerImage[]
  token: string
  variant?: 'grid' | 'large'
}) {
  const [open, setOpen] = useState<number | null>(null)
  const close = useCallback(() => setOpen(null), [])
  if (images.length === 0) return null
  return (
    <>
      <div className={variant === 'large' ? 'iv-grid iv-grid--large' : 'iv-grid'}>
        {images.map((im, i) => (
          <Thumb key={`${im.url}-${i}`} image={im} token={token} large={variant === 'large'} onOpen={() => setOpen(i)} />
        ))}
      </div>
      {open !== null && images[open] && <FullScreenViewer image={images[open]} token={token} onClose={close} />}
    </>
  )
}
