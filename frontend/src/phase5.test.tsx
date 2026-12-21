import { act, fireEvent, render, renderHook, screen } from '@testing-library/react'
import { StrictMode, useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.tsx'
import { clearSession, recentRoomCode, saveSession } from './api/session.ts'
import { FullScreenViewer } from './components/ImageViewer.tsx'
import { ImageWait } from './components/ImageWait.tsx'
import { useAuthImage } from './components/useAuthImage.ts'
import { subjectParticle } from './game/names.ts'
import { useHeaderTooTall } from './hooks/useLargeText.ts'
import { Discussion } from './screens/game/Discussion.tsx'
import { FoundEvidence } from './screens/game/FoundEvidence.tsx'
import { MiniTimer } from './screens/game/MiniTimer.tsx'
import { RoleCard } from './screens/game/RoleCard.tsx'
import { Join } from './screens/Join.tsx'
import { makePhase, makeState } from './test/gameState.ts'
import { Sheet } from './ui/index.tsx'

const pass = async (ms = 20) => { await act(async () => { await vi.advanceTimersByTimeAsync(ms) }) }
const res = (body: unknown, status = 200) => ({ ok: status < 400, status, headers: new Headers(), json: async () => body }) as Response

beforeEach(() => vi.useFakeTimers())
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  localStorage.clear()
  window.history.replaceState(null, '', '/')
})

describe('뒤로 가기', () => {
  function Layers() {
    const [sheet, setSheet] = useState(false)
    const [viewer, setViewer] = useState(false)
    return (
      <>
        <button onClick={() => setSheet(true)}>시트 열기</button>
        <Sheet open={sheet} onClose={() => setSheet(false)} title="시트">
          <button onClick={() => setViewer(true)}>뷰어 열기</button>
        </Sheet>
        {viewer && <FullScreenViewer image={{ url: '/api/x', alt: '그림' }} token="t" src="blob:x" onClose={() => setViewer(false)} />}
      </>
    )
  }
  const back = async () => {
    window.history.back()
    await pass(50)
  }

  it('StrictMode·중첩에서 위 층부터 하나씩 닫고, 버튼으로 닫으면 쌓은 항목을 되돌린다', async () => {
    window.history.replaceState(null, '', '/r/ABCDEF')
    render(<StrictMode><Layers /></StrictMode>)
    fireEvent.click(screen.getByText('시트 열기'))
    await pass()
    expect(window.history.state).toEqual({ cfDepth: 1 })
    fireEvent.click(screen.getByText('뷰어 열기'))
    await pass()
    expect(window.history.state).toEqual({ cfDepth: 2 })
    await back()
    expect(screen.queryByRole('dialog', { name: '그림 크게 보기' })).toBeNull()
    expect(screen.getByRole('dialog', { name: '시트' })).toBeInTheDocument()
    await back()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(window.history.state).toBeNull()
    expect(window.location.pathname).toBe('/r/ABCDEF')
    fireEvent.click(screen.getByText('시트 열기'))
    await pass()
    fireEvent.click(screen.getByRole('button', { name: '닫기' }))
    await pass(50)
    expect(window.history.state).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('가장 최근에 들어간 방을 골라 홈에 이어하기를 보여 준다', async () => {
    vi.setSystemTime(1000)
    saveSession('AAAAAA', { token: 't', playerId: 'p', seatNo: 1 })
    vi.setSystemTime(2000)
    saveSession('BBBBBB', { token: 't', playerId: 'p', seatNo: 2 })
    expect(recentRoomCode()).toBe('BBBBBB')
    clearSession('BBBBBB')
    expect(recentRoomCode()).toBe('AAAAAA')
    vi.stubGlobal('fetch', vi.fn(async () => res([])))
    vi.stubGlobal('WebSocket', class { constructor() { throw new Error('blocked') } })
    render(<App />)
    await pass()
    fireEvent.click(screen.getByRole('button', { name: '진행 중인 게임 이어하기 AAAAAA' }))
    expect(window.location.pathname).toBe('/r/AAAAAA')
  })
})

describe('이미지', () => {
  it('본문(blob) 수신 실패는 일시 장애로 보고 자동으로 다시 받는다', async () => {
    let n = 0
    vi.stubGlobal('fetch', vi.fn(async () => {
      n += 1
      return {
        ok: true, status: 200, headers: new Headers({ 'Content-Type': 'image/png' }),
        blob: async () => { if (n === 1) throw new TypeError('cut'); return new Blob(['x']) },
      } as unknown as Response
    }))
    URL.createObjectURL = vi.fn(() => 'blob:ok')
    URL.revokeObjectURL = vi.fn()
    const { result } = renderHook(() => useAuthImage('/api/img', 't'))
    await pass()
    expect(result.current.failed).toBe(true)
    await pass(5100)
    expect(result.current.objectUrl).toBe('blob:ok')
  })

  it('받는 동안 글자가 보이고 8초가 넘으면 안내를 덧붙인다', async () => {
    render(<ImageWait />)
    expect(screen.getByText(/이미지를 불러오는 중/)).toBeVisible()
    await pass(7000)
    expect(screen.queryByText(/오래 걸리고/)).toBeNull()
    await pass(1100)
    expect(screen.getByText(/오래 걸리고/)).toBeInTheDocument()
  })

  it('확대 한계에서 버튼이 비활성화돼도 포커스는 뷰어 안에 남는다', () => {
    render(<FullScreenViewer image={{ url: '/api/x', alt: '그림' }} token="t" src="blob:x" onClose={() => {}} />)
    const plus = screen.getByRole('button', { name: '확대' })
    plus.focus()
    for (let i = 0; i < 20 && !(plus as HTMLButtonElement).disabled; i++) fireEvent.click(plus)
    expect(plus).toBeDisabled()
    expect(screen.getByRole('dialog')).toContainElement(document.activeElement as HTMLElement)
    expect(document.activeElement).not.toBe(plus)
  })
})

describe('게임 화면', () => {
  it('작은 타이머는 끊기면 재연결 중을 함께 보여 준다', () => {
    const head = document.createElement('header')
    head.innerHTML = '<div class="gm-status__time"></div>'
    const { container } = render(<MiniTimer state={makeState({ phase: makePhase({ paused: true, pausedRemainingMs: 5000 }) })} clockOffset={0} head={head} reconnecting />)
    act(() => { window.dispatchEvent(new Event('scroll')) })
    expect(container.querySelector('.gm-mini')).toHaveTextContent('일시정지0:05재연결 중')
  })

  it('펼친 증거 아래의 접기로 닫으면 제목 버튼에 포커스가 돌아온다', () => {
    const card = { ref: 'a', title: '쪽지', locationName: '방', acquiredRound: '1', content: { paragraphs: ['긴 글'] } }
    render(<FoundEvidence cards={[card as never]} token="t" label="증거" />)
    const toggle = screen.getByRole('button', { name: /쪽지/ })
    fireEvent.click(toggle)
    fireEvent.click(screen.getByRole('button', { name: '쪽지 접기' }))
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(toggle).toHaveFocus()
  })

  it('역할을 연 동안에는 맨 위로·가리기가 있고 가리기는 역할을 숨긴다', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => res({ character: { id: 'c', name: '김', age: 1, job: 'j', persona: 'p' }, relationToVictim: '', relations: [], whereabouts: '', knownFacts: [], secrets: ['비밀문장'], goal: '', privateUpdates: [] })))
    render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    await pass()
    expect(screen.queryByRole('button', { name: '맨 위로' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '역할 열기' }))
    expect(screen.getByRole('button', { name: '맨 위로' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: '비밀' }))
    expect(screen.getByText('비밀문장')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '가리기' }))
    expect(screen.queryByText('비밀문장')).toBeNull()
  })

  it('회전(폭 변경)하면 헤더 고정 여부를 35% 기준으로 다시 판정한다', () => {
    const el = document.createElement('div')
    Object.defineProperty(el, 'offsetHeight', { get: () => 200 })
    const { innerWidth, innerHeight } = window
    const size = (w: number, h: number) => {
      Object.assign(window, { innerWidth: w, innerHeight: h })
      act(() => { window.dispatchEvent(new Event('resize')) })
    }
    Object.assign(window, { innerWidth: 360, innerHeight: 700 })
    const { result } = renderHook(() => useHeaderTooTall(el, false))
    expect(result.current).toBe(false)
    size(700, 360)
    expect(result.current).toBe(true)
    size(360, 700) // 200/700 = 29%: 이전 해제 기준(25%)으로는 풀리지 않았다
    expect(result.current).toBe(false)
    Object.assign(window, { innerWidth, innerHeight })
  })

  it('라운드 안내는 받침에 맞는 조사를 쓴다', () => {
    expect(['사건 브리핑', '조사', '토론', '투표', '재투표', '역할 확인'].map((w) => w + subjectParticle(w))).toEqual(['사건 브리핑이', '조사가', '토론이', '투표가', '재투표가', '역할 확인이'])
  })

  it('토론 카드 제목은 서버의 라운드 제목이다', () => {
    render(<Discussion state={makeState({ phase: makePhase({ type: 'discussion', title: '마지막 변론' }) })} token="t" onOpenBoard={() => {}} />)
    expect(screen.getByRole('heading', { name: '마지막 변론' })).toBeInTheDocument()
  })
})

describe('입장 화면 안내', () => {
  const show = async (status: string, props: { authLost?: boolean; lostSeat?: number } = {}) => {
    vi.stubGlobal('fetch', vi.fn(async () => res({ status, scenarioTitle: '합성', targetPlayers: 4, joined: 4 })))
    render(<Join code="ABC123" onSession={() => {}} {...props} />)
    await pass()
  }
  it('게임 중 토큰 무효: 새 코드 발급 위치와 좌석 안내, 다시 참가 문구 없음', async () => {
    await show('RUNNING', { authLost: true, lostSeat: 3 })
    expect(document.body.textContent).toContain("'내 역할' 탭에서 발급")
    expect(document.body.textContent).toContain('좌석 번호를 모르면')
    expect(document.body.textContent).not.toContain('다시 참가할 수도')
    expect(screen.getByLabelText('좌석 번호')).toHaveValue('3')
  })
  it('대기실이면 다시 참가할 수 있다고 알린다', async () => {
    await show('LOBBY', { authLost: true })
    expect(document.body.textContent).toContain('다시 참가할 수도')
  })
  it('중단된 방은 중단 화면이다', async () => {
    await show('ABORTED')
    expect(screen.getByText('게임이 중단되었습니다')).toBeInTheDocument()
    expect(screen.queryByText('접속 복구')).toBeNull()
  })
  it('끝난 방은 끝났다고 알리고 복구는 남긴다', async () => {
    await show('FINISHED')
    expect(screen.getByText(/게임이 끝난 방/)).toBeInTheDocument()
    expect(screen.queryByText(/이미 게임이 시작된/)).toBeNull()
    expect(screen.getByRole('button', { name: '복구하기' })).toBeInTheDocument()
  })
})
