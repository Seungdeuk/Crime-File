import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { remainingSeconds, useCountdown } from './useCountdown.ts'

describe('remainingSeconds', () => {
  it('uses the server clock offset, not the local clock alone', () => {
    // 기기 시계가 서버보다 10초 빠르다 (offset = -10000)
    expect(remainingSeconds(100_000, 90_000 + 10_000, -10_000)).toBe(10)
    expect(remainingSeconds(100_000, 200_000, 0)).toBe(0)
  })
})

describe('useCountdown', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('returns null without endsAt', () => {
    const { result } = renderHook(() => useCountdown(null, 0))
    expect(result.current).toBeNull()
  })

  it('counts down and applies the offset', () => {
    vi.setSystemTime(1_000_000)
    // 서버 시각은 로컬보다 5초 앞 -> 남은 시간은 5초 짧다
    const { result } = renderHook(() => useCountdown(1_030_000, 5000))
    expect(result.current).toBe(25)
    act(() => {
      vi.advanceTimersByTime(3000)
    })
    expect(result.current).toBe(22)
  })

  it('re-syncs immediately when a background tab becomes visible again', () => {
    vi.setSystemTime(1_000_000)
    const { result } = renderHook(() => useCountdown(1_060_000, 0))
    expect(result.current).toBe(60)
    // 백그라운드: 타이머는 멈추고 시각만 40초 흘렀다
    act(() => {
      vi.setSystemTime(1_040_000)
      document.dispatchEvent(new Event('visibilitychange'))
    })
    expect(result.current).toBe(20)
  })

  it('never goes below zero', () => {
    vi.setSystemTime(2_000_000)
    const { result } = renderHook(() => useCountdown(1_000_000, 0))
    expect(result.current).toBe(0)
  })
})
