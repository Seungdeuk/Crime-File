import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, REQUEST_TIMEOUT_MS, get, post } from './client.ts'

/** 응답이 오지 않는 서버: abort 신호가 오면 AbortError 로 끝난다. */
function hangingFetch() {
  return vi.fn((_url: string, init?: RequestInit) =>
    new Promise<Response>((_res, rej) => {
      init?.signal?.addEventListener('abort', () => rej(new DOMException('aborted', 'AbortError')))
    }),
  )
}

describe('api/client 타임아웃 (MED8)', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('GET 은 15초 안에 응답이 없으면 네트워크 오류(status 0)로 끝난다', async () => {
    const f = hangingFetch()
    vi.stubGlobal('fetch', f)
    const p = get('/x').catch((e: unknown) => e)
    await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS + 1)
    const e = await p
    expect(e).toBeInstanceOf(ApiError)
    expect((e as ApiError).status).toBe(0)
    expect((e as ApiError).code).toBe('network_error')
    expect((f.mock.calls[0][1] as RequestInit).signal).toBeInstanceOf(AbortSignal)
  })

  it('POST 는 타임아웃을 네트워크 오류처럼 같은 requestId 로 재전송한다', async () => {
    const bodies: string[] = []
    let n = 0
    vi.stubGlobal('fetch', vi.fn((_u: string, init?: RequestInit) => {
      bodies.push(String(init?.body))
      n += 1
      if (n === 1) return new Promise<Response>((_r, rej) => init?.signal?.addEventListener('abort', () => rej(new DOMException('a', 'AbortError'))))
      return Promise.resolve({ ok: true, status: 200, headers: new Headers(), json: async () => ({ ok: true }) } as Response)
    }))
    const p = post('/rooms/A/vote', { target: 'c1' }, 't')
    await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS + 600)
    await expect(p).resolves.toEqual({ ok: true })
    expect(bodies).toHaveLength(2)
    expect(JSON.parse(bodies[0]).requestId).toBe(JSON.parse(bodies[1]).requestId)
  })

  it('keepalive 옵션은 fetch 로 전달된다', async () => {
    const f = vi.fn().mockResolvedValue({ ok: true, status: 200, headers: new Headers(), json: async () => ({}) } as Response)
    vi.stubGlobal('fetch', f)
    await post('/x', {}, 't', { keepalive: true })
    expect((f.mock.calls[0][1] as RequestInit).keepalive).toBe(true)
  })
})
