import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App.tsx'
import { AUTO_RETRY_MS } from '../hooks/useAutoRetry.ts'
import { loadSession, saveSession } from '../api/session.ts'

/** 401 구분: 저장된 토큰이 거절되면 preview 한 번으로 '방 삭제' 와 '토큰 무효' 를 나눈다. */
const json = (status: number, body: unknown) =>
  ({ ok: status < 400, status, headers: new Headers(), json: async () => body }) as Response
const err = (status: number, code: string) => json(status, { error: { code, message: '실패' } })
const PREVIEW = { status: 'RUNNING', scenarioTitle: '합성 사건', targetPlayers: 4, joined: 4 }

let preview: () => Response
let calls: string[]

async function pass(ms = 0) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms) })
}

describe('401 뒤 안내', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    calls = []
    window.history.replaceState(null, '', '/r/ABCDEF')
    saveSession('ABCDEF', { token: 't', playerId: 'p', seatNo: 2 })
    vi.stubGlobal('WebSocket', class { constructor() { throw new Error('blocked') } })
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      calls.push(url)
      return url.endsWith('/state') ? err(401, 'unauthorized') : preview()
    }))
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    localStorage.clear()
  })
  const previews = () => calls.filter((u) => u.endsWith('/preview')).length

  it('preview 가 404 면 방 만료·삭제 안내이고 더 부르지 않는다', async () => {
    preview = () => err(404, 'room_not_found')
    render(<App />)
    await pass(10)
    expect(screen.getByText('방이 만료되었거나 삭제되었습니다')).toBeInTheDocument()
    expect(loadSession('ABCDEF')).toBeNull()
    await pass(60_000)
    expect(previews()).toBe(1)
  })

  it('preview 가 200 이면 토큰만 무효: 복구 코드 입력 안내', async () => {
    preview = () => json(200, PREVIEW)
    render(<App />)
    await pass(10)
    expect(screen.getByText(/이 기기의 입장 정보가 더 이상 유효하지 않습니다/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '복구하기' })).toBeInTheDocument()
    await pass(60_000)
    expect(previews()).toBe(1)
  })

  it('preview 가 502 면 오류 화면에서 자동 재시도해 돌아온다', async () => {
    preview = () => err(502, 'http_error')
    render(<App />)
    await pass(10)
    expect(screen.getByText('서버에 연결할 수 없습니다')).toBeInTheDocument()
    preview = () => json(200, PREVIEW)
    await pass(AUTO_RETRY_MS + 10)
    expect(screen.getByText('합성 사건')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('좌석 번호'), { target: { value: '2' } })
  })
})
