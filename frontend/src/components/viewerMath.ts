/** 이미지 뷰어의 순수 계산(좌표·스케일). DOM 에 의존하지 않아 단위 테스트가 쉽다. */

export interface Point {
  x: number
  y: number
}
export interface Size {
  w: number
  h: number
}
/** 변환 상태: 화면 중앙을 원점으로 translate(x, y) 한 뒤 scale 배. */
export interface Transform {
  scale: number
  x: number
  y: number
}

export const MIN_SCALE = 1
export const MAX_SCALE = 5
export const BUTTON_STEP = 1.5
export const DOUBLE_TAP_SCALE = 2.5
export const IDENTITY: Transform = { scale: 1, x: 0, y: 0 }

export function clampScale(s: number): number {
  if (!Number.isFinite(s)) return MIN_SCALE
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, s))
}

/** 확대된 그림이 스테이지를 벗어날 수 있는 최대 이동량(축별). 그림이 더 작으면 0. */
export function maxPan(scale: number, base: Size, stage: Size): Point {
  return {
    x: Math.max(0, (base.w * scale - stage.w) / 2),
    y: Math.max(0, (base.h * scale - stage.h) / 2),
  }
}

export function clampPan(t: Transform, base: Size, stage: Size): Transform {
  const m = maxPan(t.scale, base, stage)
  return {
    scale: t.scale,
    x: Math.min(m.x, Math.max(-m.x, t.x)) || 0,
    y: Math.min(m.y, Math.max(-m.y, t.y)) || 0,
  }
}

/** 원본 비율을 지킨 채 스테이지 안에 들어가는 크기(max-width/height 100% 와 같은 결과, 원본보다 키우지 않음). */
export function fitSize(natural: Size, stage: Size): Size {
  if (natural.w <= 0 || natural.h <= 0 || stage.w <= 0 || stage.h <= 0) return { w: 0, h: 0 }
  const r = Math.min(stage.w / natural.w, stage.h / natural.h, 1)
  return { w: natural.w * r, h: natural.h * r }
}

/**
 * `focal`(스테이지 중앙 기준 좌표) 아래의 그림 점이 그대로 그 자리에 있도록 새 배율로 바꾼다.
 * scale 이 1 이하로 돌아오면 가운데로 되돌린다.
 */
export function zoomAt(t: Transform, nextScale: number, focal: Point, base: Size, stage: Size): Transform {
  const scale = clampScale(nextScale)
  if (scale === MIN_SCALE) return { scale, x: 0, y: 0 }
  const k = scale / t.scale
  return clampPan({ scale, x: focal.x - (focal.x - t.x) * k, y: focal.y - (focal.y - t.y) * k }, base, stage)
}

/** 버튼·키보드 확대/축소: 화면 중앙 기준. dir > 0 확대, dir < 0 축소. */
export function stepZoom(t: Transform, dir: 1 | -1, base: Size, stage: Size): Transform {
  const next = dir > 0 ? t.scale * BUTTON_STEP : t.scale / BUTTON_STEP
  // 1 에 아주 가까우면 1 로 붙인다(미세한 잔여 확대 방지).
  const snapped = Math.abs(next - 1) < 0.05 ? 1 : next
  return zoomAt(t, snapped, { x: 0, y: 0 }, base, stage)
}

/** 더블탭: 확대 상태면 원래대로, 아니면 탭한 위치를 중심으로 확대. */
export function doubleTap(t: Transform, focal: Point, base: Size, stage: Size): Transform {
  return t.scale > 1.01 ? IDENTITY : zoomAt(t, DOUBLE_TAP_SCALE, focal, base, stage)
}

export function distance(a: Point, b: Point): number {
  return Math.hypot(a.x - b.x, a.y - b.y)
}
export function midpoint(a: Point, b: Point): Point {
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
}

/** 핀치: 시작 시점 변환(start)·손가락 간격에서 지금 간격/중점으로의 새 변환. */
export function pinch(start: Transform, startDist: number, startMid: Point, dist: number, mid: Point, base: Size, stage: Size): Transform {
  if (startDist <= 0) return start
  const scale = clampScale(start.scale * (dist / startDist))
  if (scale === MIN_SCALE) return IDENTITY
  const k = scale / start.scale
  // 시작 중점 아래 그림 점이 현재 중점 아래에 오도록 한다(확대 + 두 손가락 이동 동시 처리).
  return clampPan({ scale, x: mid.x - (startMid.x - start.x) * k, y: mid.y - (startMid.y - start.y) * k }, base, stage)
}

/** 방향키 이동량(px). 확대 상태에서만 의미가 있다. */
export function keyPan(t: Transform, dx: number, dy: number, base: Size, stage: Size): Transform {
  if (t.scale <= 1) return t
  return clampPan({ scale: t.scale, x: t.x + dx, y: t.y + dy }, base, stage)
}

export function transformCss(t: Transform): string {
  return `translate(${t.x}px, ${t.y}px) scale(${t.scale})`
}
