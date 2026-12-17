import { describe, expect, it } from 'vitest'
import {
  IDENTITY,
  MAX_SCALE,
  clampPan,
  clampScale,
  distance,
  doubleTap,
  fitSize,
  keyPan,
  maxPan,
  midpoint,
  pinch,
  stepZoom,
  zoomAt,
} from './viewerMath.ts'

const stage = { w: 400, h: 800 }
const base = { w: 400, h: 300 } // 가로로 긴 그림이 스테이지 폭에 맞은 상태

describe('viewerMath', () => {
  it('clampScale limits to 1..MAX and survives NaN', () => {
    expect(clampScale(0.2)).toBe(1)
    expect(clampScale(99)).toBe(MAX_SCALE)
    expect(clampScale(Number.NaN)).toBe(1)
  })

  it('fitSize keeps aspect ratio and never upscales', () => {
    expect(fitSize({ w: 800, h: 400 }, { w: 400, h: 800 })).toEqual({ w: 400, h: 200 })
    expect(fitSize({ w: 100, h: 50 }, { w: 400, h: 800 })).toEqual({ w: 100, h: 50 })
    expect(fitSize({ w: 0, h: 0 }, stage)).toEqual({ w: 0, h: 0 })
  })

  it('maxPan is 0 on an axis where the picture still fits', () => {
    // 2배: 폭 800 > 400 이라 가로는 움직이지만 높이 600 < 800 이라 세로는 고정
    expect(maxPan(2, base, stage)).toEqual({ x: 200, y: 0 })
  })

  it('clampPan keeps the picture inside the allowed range', () => {
    const t = clampPan({ scale: 2, x: 999, y: 999 }, base, stage)
    expect(t).toEqual({ scale: 2, x: 200, y: 0 })
    expect(clampPan({ scale: 2, x: -999, y: 5 }, base, stage).x).toBe(-200)
  })

  it('zoomAt returns to the centre at scale 1', () => {
    expect(zoomAt({ scale: 2, x: 50, y: 0 }, 1, { x: 10, y: 10 }, base, stage)).toEqual(IDENTITY)
  })

  it('zoomAt keeps the point under the focal position fixed', () => {
    const focal = { x: 100, y: 0 }
    const t = zoomAt(IDENTITY, 2, focal, base, stage)
    expect(t.scale).toBe(2)
    // 초점 아래 그림 점: (focal - t.x) / scale  == 원래 focal
    expect((focal.x - t.x) / t.scale).toBeCloseTo(focal.x)
  })

  it('stepZoom zooms in/out about the centre and snaps back to 1', () => {
    const a = stepZoom(IDENTITY, 1, base, stage)
    expect(a.scale).toBeCloseTo(1.5)
    const b = stepZoom(a, -1, base, stage)
    expect(b).toEqual(IDENTITY)
    expect(stepZoom(IDENTITY, -1, base, stage)).toEqual(IDENTITY)
    let t = IDENTITY
    for (let i = 0; i < 20; i++) t = stepZoom(t, 1, base, stage)
    expect(t.scale).toBe(MAX_SCALE)
  })

  it('doubleTap toggles between zoomed and reset', () => {
    const z = doubleTap(IDENTITY, { x: 0, y: 0 }, base, stage)
    expect(z.scale).toBeGreaterThan(1)
    expect(doubleTap(z, { x: 0, y: 0 }, base, stage)).toEqual(IDENTITY)
  })

  it('pinch scales by the ratio of finger distances and clamps', () => {
    const a = { x: -50, y: 0 }
    const b = { x: 50, y: 0 }
    const d0 = distance(a, b)
    const t = pinch(IDENTITY, d0, midpoint(a, b), d0 * 2, midpoint(a, b), base, stage)
    expect(t.scale).toBeCloseTo(2)
    expect(pinch(IDENTITY, d0, midpoint(a, b), d0 * 100, midpoint(a, b), base, stage).scale).toBe(MAX_SCALE)
    expect(pinch(IDENTITY, d0, midpoint(a, b), d0 / 4, midpoint(a, b), base, stage)).toEqual(IDENTITY)
    expect(pinch(IDENTITY, 0, midpoint(a, b), 10, midpoint(a, b), base, stage)).toEqual(IDENTITY)
  })

  it('keyPan only moves while zoomed and stays clamped', () => {
    expect(keyPan(IDENTITY, 48, 0, base, stage)).toEqual(IDENTITY)
    const z = { scale: 2, x: 190, y: 0 }
    expect(keyPan(z, 48, 0, base, stage).x).toBe(200)
  })
})
