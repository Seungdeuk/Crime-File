import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DEBOUNCE_MS, useBoard } from './useBoard.ts'

const api = vi.hoisted(() => ({ getBoard: vi.fn(), saveNote: vi.fn(), setStar: vi.fn(), setSuspect: vi.fn() }))
vi.mock('../api/board.ts', () => api)

const board = (over: Record<string, unknown> = {}) => ({ note: '', noteRev: 0, suspectId: null, starred: [], ...over })
const flush = () => act(async () => { await vi.advanceTimersByTimeAsync(0) })

function deferred<T>() {
  let resolve!: (v: T) => void
  const promise = new Promise<T>((r) => { resolve = r })
  return { promise, resolve }
}

describe('useBoard: 저장 유실 방지·지목 순서 (LOW)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    Object.values(api).forEach((f) => f.mockReset())
    api.getBoard.mockResolvedValue(board())
    api.saveNote.mockImplementation(async (_c: string, _t: string, text: string, rev: number) => board({ note: text, noteRev: rev + 1 }))
    api.setSuspect.mockImplementation(async (_c: string, _t: string, id: string | null) => board({ suspectId: id }))
  })
  afterEach(() => vi.useRealTimers())

  async function setup() {
    const h = renderHook(() => useBoard('ABCD', 't', true, true))
    await flush()
    await flush()
    return h
  }

  it('pagehide 저장은 keepalive 로 보낸다', async () => {
    const { result } = await setup()
    act(() => result.current.setNote('안녕'))
    act(() => { window.dispatchEvent(new Event('pagehide')) })
    await flush()
    expect(api.saveNote).toHaveBeenCalledWith('ABCD', 't', '안녕', 0, true)
  })

  it('일반 자동 저장은 keepalive 없이 보낸다', async () => {
    const { result } = await setup()
    act(() => result.current.setNote('가'))
    await act(async () => { await vi.advanceTimersByTimeAsync(DEBOUNCE_MS + 10) })
    expect(api.saveNote).toHaveBeenCalledWith('ABCD', 't', '가', 0, false)
  })

  it('저장 중 화면을 떠나면, 저장이 끝난 뒤 그 사이 쓴 마지막 입력을 새 버전으로 한 번 더 저장한다', async () => {
    const first = deferred<ReturnType<typeof board>>()
    api.saveNote.mockImplementationOnce(() => first.promise)
    const { result, unmount } = await setup()
    act(() => result.current.setNote('첫'))
    await act(async () => { await vi.advanceTimersByTimeAsync(DEBOUNCE_MS + 10) }) // 저장 시작(진행 중)
    act(() => result.current.setNote('첫 번째 마지막'))
    unmount() // 진행 중이라 즉시 저장하지 않는다
    expect(api.saveNote).toHaveBeenCalledTimes(1)
    await act(async () => { first.resolve(board({ note: '첫', noteRev: 1 })); await vi.advanceTimersByTimeAsync(0) })
    expect(api.saveNote).toHaveBeenCalledTimes(2)
    expect(api.saveNote).toHaveBeenLastCalledWith('ABCD', 't', '첫 번째 마지막', 1, true)
  })

  it('저장 중이 아니면 화면을 떠날 때 바로 저장한다', async () => {
    const { result, unmount } = await setup()
    act(() => result.current.setNote('남은 입력'))
    unmount()
    expect(api.saveNote).toHaveBeenCalledWith('ABCD', 't', '남은 입력', 0, true)
  })

  it('pickSuspect 를 연달아 눌러도 누른 순서대로 보내고 마지막 선택만 화면에 남긴다', async () => {
    const a = deferred<ReturnType<typeof board>>()
    api.setSuspect.mockImplementationOnce(() => a.promise)
    const { result } = await setup()
    act(() => { result.current.pickSuspect('c1'); result.current.pickSuspect('c2') })
    expect(result.current.suspectId).toBe('c2')
    await flush()
    expect(api.setSuspect).toHaveBeenCalledTimes(1) // 첫 요청이 끝나기 전에는 두 번째를 보내지 않는다
    await act(async () => { a.resolve(board({ suspectId: 'c1' })); await vi.advanceTimersByTimeAsync(0) })
    expect(api.setSuspect.mock.calls.map((c) => c[2])).toEqual(['c1', 'c2'])
    expect(result.current.suspectId).toBe('c2') // 늦게 온 c1 응답이 c2 선택을 덮지 않는다
  })

  it('마지막 선택이 실패하면 서버가 확인한 값으로 되돌린다', async () => {
    const { result } = await setup()
    act(() => result.current.pickSuspect('c1'))
    await flush()
    api.setSuspect.mockRejectedValueOnce(new Error('x'))
    act(() => result.current.pickSuspect('c3'))
    await flush()
    expect(result.current.suspectId).toBe('c1')
    expect(result.current.suspectError).not.toBeNull()
  })
})
