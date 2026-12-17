import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client.ts'
import { makeState } from '../test/gameState.ts'
import { CONNECT_GRACE_MS, OFFLINE_AFTER, useRoomState } from './useRoomState.ts'

const get = vi.hoisted(() => vi.fn())
vi.mock('../api/client.ts', async (orig) => ({ ...(await orig<typeof import('../api/client.ts')>()), get }))

class FakeSocket {
  static instances: FakeSocket[] = []
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  readyState = 0
  onopen: (() => void) | null = null
  onmessage: ((e: MessageEvent) => void) | null = null
  onclose: ((e: CloseEvent) => void) | null = null
  onerror: (() => void) | null = null
  sent: string[] = []
  url: string
  constructor(url: string) {
    this.url = url
    FakeSocket.instances.push(this)
  }
  send(t: string) { this.sent.push(t) }
  close() { this.readyState = 3 }
}

async function flush() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0)
  })
}

describe('useRoomState (연결·오류 상태)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    FakeSocket.instances = []
    get.mockReset()
    vi.stubGlobal('WebSocket', FakeSocket)
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('처음에는 끊김이 아니라 "connecting"(연결 확인 중)이다', () => {
    get.mockReturnValue(new Promise(() => {}))
    const { result } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
    expect(result.current.status).toBe('connecting')
    expect(result.current.loadError).toBeNull()
  })

  it('웹소켓이 열리지 않아도 유예 시간 뒤 폴링으로 화면을 채운다', async () => {
    get.mockResolvedValue(makeState())
    const { result } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
    expect(get).not.toHaveBeenCalled()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(CONNECT_GRACE_MS + 10)
    })
    expect(get).toHaveBeenCalled()
    expect(result.current.state).not.toBeNull()
    expect(result.current.status).toBe('polling')
  })

  it('new WebSocket 이 예외를 던져도 화면이 비지 않고 폴링으로 전환한다', async () => {
    vi.stubGlobal('WebSocket', class { constructor() { throw new Error('blocked') } })
    get.mockResolvedValue(makeState())
    const { result } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
    await flush()
    expect(result.current.state).not.toBeNull()
    expect(result.current.status).toBe('polling')
    expect(result.current.loadError).toBeNull()
  })

  it('404 는 room_not_found, 410 은 room_expired 로 올리고 폴링을 멈춘다', async () => {
    for (const [status, kind] of [[404, 'room_not_found'], [410, 'room_expired']] as const) {
      get.mockReset()
      get.mockRejectedValue(new ApiError(status, 'x', '없음'))
      vi.stubGlobal('WebSocket', class { constructor() { throw new Error('blocked') } })
      const { result, unmount } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
      await flush()
      expect(result.current.loadError).toBe(kind)
      const n = get.mock.calls.length
      await act(async () => {
        await vi.advanceTimersByTimeAsync(20000)
      })
      expect(get.mock.calls.length).toBe(n) // 더 이상 묻지 않는다
      unmount()
    }
  })

  it('네트워크 실패가 반복되면 reconnecting → offline, 성공하면 지워지고 retry 로 다시 시작한다', async () => {
    vi.stubGlobal('WebSocket', class { constructor() { throw new Error('blocked') } })
    get.mockRejectedValue(new ApiError(0, 'network_error', '끊김'))
    const { result } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
    await flush()
    expect(result.current.loadError).toBe('reconnecting')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000 * OFFLINE_AFTER)
    })
    expect(result.current.loadError).toBe('offline')
    get.mockResolvedValue(makeState())
    act(() => result.current.retry())
    await flush()
    expect(result.current.loadError).toBeNull()
    expect(result.current.state).not.toBeNull()
  })

  it('연결되면 connected, 이후 소켓이 끊기면 reconnecting', async () => {
    get.mockResolvedValue(makeState())
    const { result } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
    const sock = FakeSocket.instances[0]
    act(() => {
      sock.readyState = 1
      sock.onmessage?.({ data: JSON.stringify({ type: 'state', payload: makeState() }) } as MessageEvent)
    })
    expect(result.current.status).toBe('connected')
    act(() => sock.onclose?.({ code: 1006 } as CloseEvent))
    expect(result.current.status).toBe('reconnecting')
  })

  it('502/503/504 같은 5xx 연속 실패도 연결 불가(offline)로 안내한다', async () => {
    for (const status of [502, 503, 504]) {
      vi.stubGlobal('WebSocket', class { constructor() { throw new Error('blocked') } })
      get.mockReset()
      get.mockRejectedValue(new ApiError(status, 'http_error', `요청에 실패했습니다 (${status}).`))
      const { result, unmount } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
      await flush()
      expect(result.current.loadError).toBe('reconnecting')
      await act(async () => {
        await vi.advanceTimersByTimeAsync(3000 * OFFLINE_AFTER)
      })
      expect(result.current.loadError).toBe('offline')
      unmount()
    }
  })

  it('WS 가 열리지 못하고 바로 실패해도 폴링 모드의 문구는 polling 으로 고정된다(깜빡임 없음)', async () => {
    get.mockResolvedValue(makeState())
    const { result } = renderHook(() => useRoomState('ABCD', 't', vi.fn()))
    await flush()
    const seen: string[] = []
    for (let i = 0; i < 5; i++) {
      const sock = FakeSocket.instances[FakeSocket.instances.length - 1]
      act(() => sock.onclose?.({ code: 1006 } as CloseEvent))
      await flush()
      seen.push(result.current.status)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10000)
      })
      seen.push(result.current.status)
    }
    expect(FakeSocket.instances.length).toBeGreaterThan(2)
    expect(new Set(seen)).toEqual(new Set(['polling']))
  })
})
