import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { REQUEST_TIMEOUT_MS } from '../api/client.ts'
import { useGameAction } from './useGameAction.ts'

describe('useGameAction: 타임아웃 뒤에도 busy 가 풀린다 (MED8)', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('응답이 없으면 15초 × 재시도 뒤 실패로 끝나고 busy=false, 오류 문구가 보인다', async () => {
    vi.stubGlobal('fetch', vi.fn((_u: string, init?: RequestInit) =>
      new Promise<Response>((_r, rej) => init?.signal?.addEventListener('abort', () => rej(new DOMException('a', 'AbortError')))),
    ))
    const { result } = renderHook(() => useGameAction('ABCD', 't', vi.fn(), vi.fn()))
    let ok: boolean | undefined
    let p: Promise<boolean> | undefined
    act(() => { p = result.current.run('/vote', { target: 'c1' }) })
    expect(result.current.busy).toBe(true)
    await act(async () => {
      await vi.advanceTimersByTimeAsync((REQUEST_TIMEOUT_MS + 3000) * 4 + 5000)
      ok = await p
    })
    expect(ok).toBe(false)
    expect(result.current.busy).toBe(false)
    expect(result.current.error).toContain('연결')
  })
})
