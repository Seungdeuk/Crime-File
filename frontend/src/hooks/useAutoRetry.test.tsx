import { act, render, renderHook, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { EpisodeDetail } from '../screens/EpisodeDetail.tsx'
import { RoleCard } from '../screens/game/RoleCard.tsx'
import { Home } from '../screens/Home.tsx'
import { Join } from '../screens/Join.tsx'
import { makeState } from '../test/gameState.ts'
import { AUTO_RETRY_MS, useAutoRetry } from './useAutoRetry.ts'

const pass = async (ms: number) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms) }) }

describe('useAutoRetry', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('실패 하나당 한 번만 부르고, 다음 실패가 온 뒤에야 다시 예약한다', async () => {
    const retry = vi.fn()
    const { rerender } = renderHook(({ on, n }) => useAutoRetry(on, retry, n), { initialProps: { on: true, n: 1 } })
    await pass(AUTO_RETRY_MS * 4)
    act(() => { window.dispatchEvent(new Event('online')) })
    expect(retry).toHaveBeenCalledTimes(1)
    rerender({ on: true, n: 2 })
    act(() => { window.dispatchEvent(new Event('online')) })
    await pass(AUTO_RETRY_MS * 2)
    expect(retry).toHaveBeenCalledTimes(2)
    rerender({ on: false, n: 3 })
    await pass(AUTO_RETRY_MS * 2)
    expect(retry).toHaveBeenCalledTimes(2)
  })

  const SC = [{ id: 'syn', episode: 1, title: '합성 사건', publicSynopsis: '공개 시놉시스', genres: [], difficulty: 1, estimatedMinutes: 10, supportedPlayers: [4] }]
  const ROLE = { character: { id: 'c', name: '김', age: 1, job: 'j', persona: 'p' }, relationToVictim: '', relations: [], whereabouts: '', knownFacts: [], secrets: [], goal: '', privateUpdates: [] }
  const body = (url: string) =>
    url.endsWith('/config') ? { publicBaseUrl: 'http://x.test' }
      : url.endsWith('/preview') ? { status: 'LOBBY', scenarioTitle: '합성 사건', targetPlayers: 4, joined: 1 }
        : url.endsWith('/me/role') ? ROLE : SC

  /** 첫 요청은 502, 그 뒤 응답은 7초 걸려 성공: 진행 중인 요청을 버리지 않아야 화면이 돌아온다. */
  it.each([
    ['Home', () => <Home />, '합성 사건'],
    ['EpisodeDetail', () => <EpisodeDetail id="syn" />, '공개 시놉시스'],
    ['Join', () => <Join code="ABC123" onSession={() => {}} />, '합성 사건'],
    ['RoleCard', () => <RoleCard code="ABCD" token="t" state={makeState()} />, '역할 열기'],
  ])('%s: 7초 걸리는 복구 응답도 받아들인다', async (_n, el, text) => {
    const seen = new Map<string, number>()
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      const n = (seen.get(url) ?? 0) + 1
      seen.set(url, n)
      if (n === 1) return { ok: false, status: 502, headers: new Headers(), json: async () => ({}) } as Response
      await new Promise((r) => setTimeout(r, 7000))
      return { ok: true, status: 200, headers: new Headers(), json: async () => body(url) } as Response
    }))
    render(el())
    await pass(10)
    // act 안에서는 effect 가 끝에 반영되므로 재시도 시점과 응답 대기를 나눠 흘린다.
    await pass(AUTO_RETRY_MS + 10)
    await pass(7100)
    expect(screen.getAllByText(new RegExp(text)).length).toBeGreaterThan(0)
    expect(Math.max(...seen.values())).toBe(2)
  })
})
