import { useCallback, useEffect, useRef, useState, type CSSProperties, type FocusEvent, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import type { ImageDTO } from '../api/types.ts'
import { Button, Icon, Skeleton } from '../ui/index.tsx'
import { FullScreenViewer } from './ImageViewer.tsx'
import { ImageWait } from './ImageWait.tsx'
import { IMAGE_FAIL_TEXT, useAuthImage, useInView } from './useAuthImage.ts'
import { IDENTITY, clampPan, distance, doubleTap, midpoint, pinch, stepZoom, transformCss, zoomAt, type Point, type Size, type Transform } from './viewerMath.ts'
import { Tm } from '../ui/TimeText.tsx'
import './board.css'

/**
 * 방 이미지(Bearer 필요). 화면에 보일 때만 요청하고(IntersectionObserver), 원본 비율을 지키며(잘림 없음),
 * 로딩 중에는 스켈레톤, 실패하면 이유를 드러내지 않는 일반 문구와 "다시 시도"를 보여 준다.
 * 탭하면 전체화면 뷰어가 열린다. 경로·ID·파일명은 문구와 alt 에 쓰지 않는다.
 *
 * 기존 props(image, token, fallbackAlt, className)는 그대로이고 나머지는 선택 사항이다.
 */
export function GameImage({
  image,
  token,
  fallbackAlt = '이미지',
  className,
  transcript,
  zoomable = true,
  eager = false,
}: {
  image: ImageDTO
  token: string
  fallbackAlt?: string
  className?: string
  /** 그림 속 글자 등을 글로 옮긴 판독 텍스트. 뷰어와 실패 화면에 함께 보인다. */
  transcript?: string | null
  /** false 면 전체화면 뷰어 없이 그림만 보여 준다. */
  zoomable?: boolean
  /** true 면 화면에 보이기 전에도 요청한다(첫 화면의 큰 이미지 등). 기본은 지연 로딩. */
  eager?: boolean
}) {
  const [ref, seen] = useInView<HTMLDivElement>(eager)
  const { objectUrl, failed, retry } = useAuthImage(image.url, token, seen)
  const [open, setOpen] = useState(false)
  const alt = image.alt?.trim() || fallbackAlt
  const cls = `gi ${className ?? ''}`.trim()

  return (
    <div ref={ref} className={cls}>
      {failed ? (
        <div className="gi-fail" role="status">
          <p>{IMAGE_FAIL_TEXT}</p>
          <Button small onClick={retry}>다시 시도</Button>
          {transcript && <p className="gi-transcript"><Tm text={transcript} /></p>}
        </div>
      ) : !objectUrl ? (
        <>
          <div className="gi-ph" aria-busy="true" role="img" aria-label={`${alt} 불러오는 중`}>
            <Skeleton height="100%" />
          </div>
          <ImageWait />
        </>
      ) : zoomable ? (
        <>
          <button type="button" className="gi-btn" onClick={() => setOpen(true)} aria-label={`${alt} 크게 보기`}>
            <img className="gi-img" src={objectUrl} alt={alt} />
            <span className="gi-hint" aria-hidden="true">
              <Icon name="fullscreen" size={16} /> 크게 보기
            </span>
          </button>
          {open && <FullScreenViewer image={{ url: image.url, alt, transcript }} token={token} src={objectUrl} onClose={() => setOpen(false)} />}
        </>
      ) : (
        <img className="gi-img" src={objectUrl} alt={alt} />
      )}
    </div>
  )
}

const MAP_MAX_SCALE = 4
/** 그림 위의 누를 수 있는 것: 평면도의 방 버튼과 장소 그림의 투명 영역. */
const TARGETS = 'button, [data-hit]'
/** 이보다 많이 움직인 손가락·마우스는 누른 것이 아니라 옮긴 것이다. */
const TAP_SLOP = 8
const DOUBLE_MS = 350
const DOUBLE_DIST = 40
/** 끌고 난 뒤 이 시간 안에 오는 click 은 버린다. */
const CLICK_GUARD_MS = 400

const cap = (t: Transform, base: Size, stage: Size): Transform => (t.scale <= MAP_MAX_SCALE ? t : zoomAt(t, MAP_MAX_SCALE, { x: 0, y: 0 }, base, stage))

/**
 * 누를 수 있는 영역이 있는 그림(평면도·장소). 그림과 `children`(비율 좌표 버튼)을 한 상자에 넣고 함께 변형하므로
 * 확대해도 좌표가 어긋나지 않는다. 두 손가락 확대·끌어 옮기기·두 번 탭·Ctrl+휠·버튼.
 * 확대하거나 옮긴 손짓은 버튼을 누른 것으로 치지 않는다. 확대하지 않은 상태의 한 손가락은 페이지를 그대로 스크롤한다.
 */
export function ZoomMap({ image, token, name, children, onFail }: { image: ImageDTO; token: string; name: string; children: ReactNode; onFail?: (failed: boolean) => void }) {
  const { objectUrl, failed, retry } = useAuthImage(image.url, token)
  // 다시 받는 동안에는 알리지 않는다. 그림이 실제로 보일 때만 실패를 거둔다.
  useEffect(() => {
    if (failed) onFail?.(true)
    else if (objectUrl) onFail?.(false)
  }, [failed, objectUrl, onFail])
  const [t, setT] = useState<Transform>(IDENTITY)
  const [ratio, setRatio] = useState<number | null>(null)
  const tRef = useRef<Transform>(IDENTITY)
  const view = useRef<HTMLDivElement | null>(null)
  const canvas = useRef<HTMLDivElement>(null)
  const alt = image.alt?.trim() || name

  const apply = useCallback((next: Transform) => {
    tRef.current = next
    setT(next)
  }, [])
  const metrics = useCallback(() => {
    const r = view.current?.getBoundingClientRect()
    return {
      base: { w: canvas.current?.offsetWidth ?? 0, h: canvas.current?.offsetHeight ?? 0 },
      stage: { w: view.current?.clientWidth ?? 0, h: view.current?.clientHeight ?? 0 },
      center: { x: (r?.left ?? 0) + (r?.width ?? 0) / 2, y: (r?.top ?? 0) + (r?.height ?? 0) / 2 },
    }
  }, [])
  const rel = (e: { clientX: number; clientY: number }, c: Point): Point => ({ x: e.clientX - c.x, y: e.clientY - c.y })

  const step = (dir: 1 | -1) => {
    const { base, stage } = metrics()
    apply(cap(stepZoom(tRef.current, dir, base, stage), base, stage))
  }

  // 화면을 돌리거나 폭이 바뀌면 이동량을 다시 맞춘다.
  useEffect(() => {
    const fit = () => {
      const { base, stage } = metrics()
      apply(clampPan(tRef.current, base, stage))
    }
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [metrics, apply])

  // Ctrl(⌘)+휠과 트랙패드 오므리기만 확대한다. 그냥 휠은 페이지 스크롤이다.
  const wheelOff = useRef<(() => void) | null>(null)
  const setView = useCallback(
    (el: HTMLDivElement | null) => {
      view.current = el
      wheelOff.current?.()
      wheelOff.current = null
      if (!el) return
      const onWheel = (e: WheelEvent) => {
        if (!e.ctrlKey && !e.metaKey) return
        e.preventDefault()
        const { base, stage, center } = metrics()
        const cur = tRef.current
        const next = Math.min(MAP_MAX_SCALE, cur.scale * Math.exp(-e.deltaY * 0.004))
        apply(zoomAt(cur, next, rel(e, center), base, stage))
      }
      el.addEventListener('wheel', onWheel, { passive: false })
      wheelOff.current = () => el.removeEventListener('wheel', onWheel)
    },
    [metrics, apply],
  )

  const pointers = useRef(new Map<number, Point>())
  const g = useRef({ start: IDENTITY as Transform, dist: 0, mid: { x: 0, y: 0 }, from: { x: 0, y: 0 }, moved: false, onButton: false })
  const blockUntil = useRef(0)
  const lastTap = useRef<{ at: number; p: Point } | null>(null)
  const touchedAt = useRef(0)

  const capture = (el: Element, id: number) => {
    try {
      el.setPointerCapture?.(id)
    } catch {
      /* 합성 이벤트 */
    }
  }
  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button > 0) return
    const { center } = metrics()
    pointers.current.set(e.pointerId, rel(e, center))
    const s = g.current
    if (e.pointerType === 'touch') touchedAt.current = Date.now()
    if (pointers.current.size === 1) {
      s.moved = false
      s.onButton = !!(e.target as Element).closest?.(TARGETS)
      s.start = tRef.current
      s.from = rel(e, center)
    } else {
      const [a, b] = Array.from(pointers.current.values())
      s.start = tRef.current
      s.dist = distance(a, b)
      s.mid = midpoint(a, b)
      s.moved = true // 두 손가락은 누름이 아니다
      for (const id of pointers.current.keys()) capture(e.currentTarget, id)
    }
  }
  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!pointers.current.has(e.pointerId)) return
    const { base, stage, center } = metrics()
    const p = rel(e, center)
    pointers.current.set(e.pointerId, p)
    const s = g.current
    if (pointers.current.size >= 2) {
      const [a, b] = Array.from(pointers.current.values())
      apply(cap(pinch(s.start, s.dist, s.mid, distance(a, b), midpoint(a, b), base, stage), base, stage))
      return
    }
    const dx = p.x - s.from.x
    const dy = p.y - s.from.y
    if (!s.moved && Math.hypot(dx, dy) > TAP_SLOP) {
      s.moved = true
      // 누르는 순간에 잡으면 버튼의 click 이 사라지므로, 움직인 뒤에 잡는다.
      capture(e.currentTarget, e.pointerId)
    }
    if (s.moved && s.start.scale > 1) apply(clampPan({ scale: s.start.scale, x: s.start.x + dx, y: s.start.y + dy }, base, stage))
  }
  const end = (e: ReactPointerEvent<HTMLDivElement>, cancelled: boolean) => {
    if (!pointers.current.has(e.pointerId)) return
    const { base, stage, center } = metrics()
    const p = rel(e, center)
    pointers.current.delete(e.pointerId)
    const s = g.current
    if (pointers.current.size > 0) {
      const [rest] = Array.from(pointers.current.values())
      s.start = tRef.current
      s.from = rest
      return
    }
    if (s.moved || cancelled) {
      blockUntil.current = Date.now() + CLICK_GUARD_MS
      lastTap.current = null
      return
    }
    if (e.pointerType !== 'touch' || s.onButton) return
    const now = Date.now()
    const prev = lastTap.current
    if (prev && now - prev.at <= DOUBLE_MS && distance(prev.p, p) <= DOUBLE_DIST) {
      lastTap.current = null
      apply(cap(doubleTap(tRef.current, p, base, stage), base, stage))
    } else lastTap.current = { at: now, p }
  }
  const onClickCapture = (e: ReactMouseEvent) => {
    // 키보드로 누른 click(detail 0)은 손짓과 무관하다.
    if (e.detail !== 0 && Date.now() < blockUntil.current) {
      e.preventDefault()
      e.stopPropagation()
    }
  }
  const onDoubleClick = (e: ReactMouseEvent<HTMLDivElement>) => {
    if (Date.now() - touchedAt.current < 800 || (e.target as Element).closest?.(TARGETS)) return
    const { base, stage, center } = metrics()
    apply(cap(doubleTap(tRef.current, rel(e, center), base, stage), base, stage))
  }
  // 키보드로 옮겨 간 버튼이 확대한 화면 밖에 있으면 가운데로 데려온다.
  const onFocus = (e: FocusEvent<HTMLDivElement>) => {
    const el = e.target as HTMLElement
    const cur = tRef.current
    if (cur.scale <= 1 || !el.matches?.(':focus-visible')) return
    const { base, stage } = metrics()
    const x = -(el.offsetLeft + el.offsetWidth / 2 - base.w / 2) * cur.scale
    const y = -(el.offsetTop + el.offsetHeight / 2 - base.h / 2) * cur.scale
    apply(clampPan({ scale: cur.scale, x, y }, base, stage))
  }

  if (failed) {
    return (
      <div className="gi-fail" role="status">
        <p>{IMAGE_FAIL_TEXT} 아래 목록에서도 고를 수 있습니다.</p>
        <Button small onClick={retry}>다시 시도</Button>
      </div>
    )
  }
  if (!objectUrl) {
    return (
      <>
        <div className="gi-ph" aria-busy="true" role="img" aria-label={`${alt} 불러오는 중`}>
          <Skeleton height="100%" />
        </div>
        <ImageWait />
      </>
    )
  }
  const zoomed = t.scale > 1.01
  return (
    <div className="hs-zoom">
      <div className="hs-tools">
        <Button small disabled={t.scale >= MAP_MAX_SCALE - 0.01} onClick={() => step(1)} aria-label={`${name} 확대`}>
          <Icon name="zoomin" size={18} /> 확대
        </Button>
        <Button small disabled={!zoomed} onClick={() => step(-1)} aria-label={`${name} 축소`}>
          <Icon name="zoomout" size={18} /> 축소
        </Button>
        <Button small disabled={!zoomed} onClick={() => apply(IDENTITY)} aria-label={`${name} 원래 크기`}>
          원래대로
        </Button>
        <span className="hs-scale" aria-live="polite">{Math.round(t.scale * 100)}%</span>
      </div>
      <div
        ref={setView}
        className={`hs-viewport${zoomed ? ' hs-viewport--zoomed' : ''}`}
        tabIndex={0}
        role="group"
        aria-label={name}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={(e) => end(e, false)}
        onPointerCancel={(e) => end(e, true)}
        onClickCapture={onClickCapture}
        onDoubleClick={onDoubleClick}
        onFocus={onFocus}
      >
        <div
          ref={canvas}
          className="hs-canvas"
          style={{ transform: transformCss(t), '--hs-inv': 1 / t.scale, ...(ratio ? { width: `min(100%, calc(70dvh * ${ratio}))` } : {}) } as CSSProperties}
        >
          <img className="hs-img" src={objectUrl} alt={alt} draggable={false} onLoad={(e) => setRatio(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight || null)} />
          {children}
        </div>
      </div>
    </div>
  )
}

/** 관계도의 작은 얼굴. 장식이라 확대·재시도가 없고, 그림이 없거나 못 받으면 이름 첫 글자를 그린다. */
export function Avatar({ image, token, name }: { image?: ImageDTO | null; token: string; name: string }) {
  const loaded = useAuthImage(image?.url ?? '', token, !!image)
  const src = image ? loaded.objectUrl : null
  return (
    <span className="rm-avatar" aria-hidden="true">
      {src ? <img className="rm-avatar__img" src={src} alt="" draggable={false} /> : [...name][0]}
    </span>
  )
}
