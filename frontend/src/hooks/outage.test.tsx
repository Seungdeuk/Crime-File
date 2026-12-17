import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, errorMessage, post, postPlain } from '../api/client.ts'
import { makeState } from '../test/gameState.ts'
import { RETRY_MS, useBoard } from './useBoard.ts'
import { useRoomState } from './useRoomState.ts'

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  ({ ok: status < 400, status, headers: new Headers(headers), json: async () => body }) as Response
const proxyDown = (status: number) => ({ ok: false, status, headers: new Headers(), json: async () => { throw new Error('html') } }) as unknown as Response

async function pass(ms = 0) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms) })
}

describe('일시 장애', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it.each([500, 502, 503, 504])('POST 는 %i 를 같은 requestId 로 재전송한다', async (status) => {
    const bodies: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (_u: string, init: RequestInit) => {
      bodies.push(String(init.body))
      return bodies.length < 3 ? proxyDown(status) : json(200, { ok: 1 })
    }))
    const p = post('/rooms/A/vote', { target: 'c' }, 't')
    await pass(2500)
    await expect(p).resolves.toEqual({ ok: 1 })
    expect(new Set(bodies.map((b) => JSON.parse(b).requestId)).size).toBe(1)
    expect(bodies).toHaveLength(3)
  })

  it('DB 잠금(503 server_busy, Retry-After 1)은 같은 requestId 로 다시 보낸다', async () => {
    const bodies: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (_u: string, init: RequestInit) => {
      bodies.push(String(init.body))
      return bodies.length < 2 ? json(503, { error: { code: 'server_busy', message: '바쁨' } }, { 'Retry-After': '1' }) : json(200, { ok: 1 })
    }))
    const p = post('/rooms/A/join', { nickname: 'n' })
    await pass(1100)
    await expect(p).resolves.toEqual({ ok: 1 })
    expect(bodies).toHaveLength(2)
    expect(bodies[0]).toBe(bodies[1])
  })

  it('/recover 는 503 이면 같은 코드로 다시 보내고, 네트워크 오류에는 다시 보내지 않는다', async () => {
    const bodies: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (_u: string, init: RequestInit) => {
      bodies.push(String(init.body))
      return bodies.length < 2 ? proxyDown(503) : json(200, { ok: 1 })
    }))
    const p = postPlain('/rooms/A/recover', { seatNo: 1, recoveryCode: 'AAAA-BBBB' })
    await pass(600)
    await expect(p).resolves.toEqual({ ok: 1 })
    expect(bodies[0]).toBe(bodies[1])
    const f = vi.fn(async () => { throw new TypeError('offline') })
    vi.stubGlobal('fetch', f)
    const q = postPlain('/rooms/A/recover', { seatNo: 1, recoveryCode: 'AAAA-BBBB' }).catch((e: unknown) => e)
    await pass(10_000)
    expect(await q).toBeInstanceOf(ApiError)
    expect(f).toHaveBeenCalledTimes(1)
  })

  it('server_busy(긴 Retry-After)와 4xx 는 재전송하지 않는다', async () => {
    for (const res of [json(503, { error: { code: 'server_busy', message: '바쁨' } }, { 'Retry-After': '60' }), json(409, { error: { code: 'paused', message: 'x' } })]) {
      const f = vi.fn(async () => res)
      vi.stubGlobal('fetch', f)
      const p = post('/rooms', {}).catch((e: unknown) => e)
      await pass(10_000)
      expect(await p).toBeInstanceOf(ApiError)
      expect(f).toHaveBeenCalledTimes(1)
    }
  })

  it('5xx 오류 문구에는 상태 코드 대신 안내를 쓴다', () => {
    expect(errorMessage(new ApiError(502, 'http_error', '요청에 실패했습니다 (502).'))).toContain('잠시 연결할 수 없습니다')
  })

  it('웹소켓 없이 폴링하던 중 장애가 나면 reconnecting, 복구되면 polling 으로 돌아온다', async () => {
    let down = false
    vi.stubGlobal('WebSocket', class { constructor() { throw new Error('blocked') } })
    vi.stubGlobal('fetch', vi.fn(async () => (down ? proxyDown(503) : json(200, makeState()))))
    const { result } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
    await pass(10)
    expect(result.current.status).toBe('polling')
    down = true
    await pass(3100)
    expect(result.current.status).toBe('reconnecting')
    down = false
    await pass(3100)
    expect(result.current.status).toBe('polling')
    expect(result.current.loadError).toBeNull()
  })

  it('online 이 오면 열려 있던 소켓을 믿지 않고 새로 연결한다', async () => {
    const socks: { onmessage?: (e: unknown) => void; close: () => void; readyState: number }[] = []
    vi.stubGlobal('WebSocket', class { static OPEN = 1; static CONNECTING = 0; readyState = 1; close = vi.fn(); send() {} constructor() { socks.push(this) } })
    vi.stubGlobal('fetch', vi.fn(async () => json(200, makeState())))
    const { result } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
    act(() => socks[0].onmessage?.({ data: JSON.stringify({ type: 'state', payload: makeState() }) }))
    act(() => { window.dispatchEvent(new Event('offline')) })
    expect(result.current.status).toBe('reconnecting')
    await act(async () => { window.dispatchEvent(new Event('online')) })
    expect(socks[0].close).toHaveBeenCalled()
    expect(socks).toHaveLength(2)
  })

  it('장애 중 보드 불러오기에 실패하면 자동으로 다시 불러오고, 저장 실패한 메모는 남아 복구 후 저장된다', async () => {
    let down = true
    let note = ''
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
      if (down) return proxyDown(502)
      if (url.endsWith('/notes')) note = JSON.parse(String(init.body)).text
      return json(200, { note, noteRev: 1, starred: [] })
    }))
    const { result } = renderHook(() => useBoard('ABCD', 't', true, true))
    await pass(10)
    expect(result.current.loadError).not.toBeNull()
    down = false
    await pass(5100)
    expect(result.current.loaded).toBe(true)
    down = true
    act(() => result.current.setNote('범인은 아직 모름'))
    await pass(6000)
    expect(result.current.saveStatus).toBe('error')
    expect(result.current.note).toBe('범인은 아직 모름')
    const ev = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(ev)
    expect(ev.defaultPrevented).toBe(true)
    down = false
    await pass(RETRY_MS + 6000)
    expect(result.current.saveStatus).toBe('saved')
    expect(note).toBe('범인은 아직 모름')
  })

  it('저장 중(재시도 중)에도 미저장 입력이 있으면 새로 고침을 확인하고, 저장되면 묻지 않는다', async () => {
    let release: (() => void) | undefined
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url.endsWith('/notes')) await new Promise<void>((r) => { release = r })
      return json(200, { note: url.endsWith('/notes') ? '새 메모' : '', noteRev: 1, starred: [] })
    }))
    const { result } = renderHook(() => useBoard('ABCD', 't', true, true))
    await pass(10)
    const blocked = () => { const ev = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(ev); return ev.defaultPrevented }
    expect(blocked()).toBe(false)
    act(() => result.current.setNote('새 메모'))
    await pass(900)
    expect(result.current.saveStatus).toBe('saving')
    expect(blocked()).toBe(true)
    await act(async () => { release?.() })
    await pass(10)
    expect(blocked()).toBe(false)
  })

  it('저장이 서버에 반영됐는데 응답만 잃어 note_conflict 가 와도, 내용이 같으면 충돌로 묻지 않는다', async () => {
    let server = ''
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith('/notes')) {
        server = JSON.parse(String(init.body)).text
        return json(409, { error: { code: 'note_conflict', message: 'x' } })
      }
      return json(200, { note: server, noteRev: 2, starred: [] })
    }))
    const { result } = renderHook(() => useBoard('ABCD', 't', true, true))
    await pass(10)
    act(() => result.current.setNote('같은 내용'))
    await pass(2000)
    expect(result.current.saveStatus).toBe('saved')
  })
})
