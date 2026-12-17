import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { loadPrefs, savePrefs } from './api/session.ts'
import type { EvidenceCardDTO, StateDTO } from './api/types.ts'
import EvidenceBoard from './components/EvidenceBoard.tsx'
import { ZoomMap } from './components/GameImage.tsx'
import { StepProgress } from './screens/game/StepProgress.tsx'
import { useGameNotices } from './screens/game/useGameNotices.ts'
import { Started } from './screens/Started.tsx'
import { makePhase, makeState } from './test/gameState.ts'
import { mockImageFetch } from './test/imageMocks.ts'
import { Sheet, ToastProvider } from './ui/index.tsx'

vi.mock('./api/client.ts', async (orig) => ({
  ...(await orig<typeof import('./api/client.ts')>()),
  get: vi.fn().mockResolvedValue({ note: '', noteRev: 0, starred: [], suspectId: null, memos: [] }),
  post: vi.fn().mockResolvedValue({}),
}))

const card = (ref: string, over: Partial<EvidenceCardDTO> = {}): EvidenceCardDTO => ({
  ref,
  title: `합성 증거 ${ref}`,
  type: 'text',
  locationId: 'loc-a',
  locationName: '가 방',
  acquiredRound: '수사 1',
  content: { paragraphs: ['합성 본문'] },
  shared: false,
  ...over,
})
const boxes = (mine: EvidenceCardDTO[] = [], shared: EvidenceCardDTO[] = []) => ({ mine, shared, places: [] })
const discussion = (over: Partial<StateDTO> = {}) => makeState({ phase: makePhase({ type: 'discussion', title: '합성 토론' }), evidence: boxes(), ...over })

beforeEach(() => {
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
  mockImageFetch()
})
afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('평면도 확대·이동은 조사 요청이 되지 않는다', () => {
  async function setup() {
    const onClick = vi.fn()
    render(
      <ZoomMap image={{ url: '/api/img/map', alt: '합성 평면도' }} token="t" name="평면도">
        <button type="button" onClick={onClick}>
          합성 방
        </button>
      </ZoomMap>,
    )
    const view = await screen.findByRole('group', { name: '평면도' })
    return { onClick, view, spot: screen.getByRole('button', { name: '합성 방' }) }
  }
  const at = (id: number, x: number, y = 0) => ({ pointerId: id, pointerType: 'touch', clientX: x, clientY: y, button: 0 })

  it('제자리에서 누르면 눌린다', async () => {
    const { onClick, spot } = await setup()
    fireEvent.pointerDown(spot, at(1, 10))
    fireEvent.pointerUp(spot, at(1, 12))
    fireEvent.click(spot, { detail: 1 })
    expect(onClick).toHaveBeenCalledTimes(1)
  })

  it('끌고 난 직후의 click 은 버린다', async () => {
    const { onClick, spot } = await setup()
    fireEvent.pointerDown(spot, at(1, 10))
    fireEvent.pointerMove(spot, at(1, 60))
    fireEvent.pointerUp(spot, at(1, 60))
    fireEvent.click(spot, { detail: 1 })
    expect(onClick).not.toHaveBeenCalled()
  })

  it('두 손가락 벌리기는 확대하고, 뒤따르는 click 은 버린다', async () => {
    const { onClick, view, spot } = await setup()
    fireEvent.pointerDown(spot, at(1, -20))
    fireEvent.pointerDown(view, at(2, 20))
    fireEvent.pointerMove(view, at(2, 60))
    fireEvent.pointerUp(view, at(2, 60))
    fireEvent.pointerUp(spot, at(1, -20))
    fireEvent.click(spot, { detail: 1 })
    expect(onClick).not.toHaveBeenCalled()
    expect(screen.getByText('200%')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '평면도 원래 크기' }))
    expect(screen.getByText('100%')).toBeInTheDocument()
  })

  it('키보드로 누른 것은 손짓 직후에도 눌린다', async () => {
    const { onClick, spot } = await setup()
    fireEvent.pointerDown(spot, at(1, 0))
    fireEvent.pointerMove(spot, at(1, 50))
    fireEvent.pointerUp(spot, at(1, 50))
    fireEvent.click(spot, { detail: 0 })
    expect(onClick).toHaveBeenCalledTimes(1)
  })
})

describe('바텀 시트 드래그', () => {
  function Host({ onClose }: { onClose: () => void }) {
    const [open, setOpen] = useState(true)
    return (
      <Sheet open={open} onClose={() => { onClose(); setOpen(false) }} title="합성 시트">
        <p>긴 본문</p>
      </Sheet>
    )
  }
  const head = () => screen.getByRole('heading', { name: '합성 시트' })
  const drag = (el: Element, from: number, to: number) => {
    fireEvent.pointerDown(el, { pointerId: 1, clientY: from })
    fireEvent.pointerMove(el, { pointerId: 1, clientY: to })
    fireEvent.pointerUp(el, { pointerId: 1, clientY: to })
  }

  it('위로 끌면 전체 높이, 아래로 끌면 반 높이, 더 끌면 닫힌다', () => {
    const onClose = vi.fn()
    render(<Host onClose={onClose} />)
    drag(head(), 300, 200)
    expect(screen.getByRole('dialog')).toHaveClass('cf-sheet--full')
    drag(head(), 100, 250)
    expect(screen.getByRole('dialog')).not.toHaveClass('cf-sheet--full')
    expect(onClose).not.toHaveBeenCalled()
    drag(head(), 100, 130)
    expect(onClose).not.toHaveBeenCalled()
    drag(head(), 100, 250)
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('본문을 끌어서는 닫히지 않는다', () => {
    const onClose = vi.fn()
    render(<Host onClose={onClose} />)
    drag(screen.getByText('긴 본문'), 100, 400)
    expect(onClose).not.toHaveBeenCalled()
  })
})

describe('단계 진행 막대', () => {
  const state = (over: Parameters<typeof makePhase>[0]) =>
    makeState({ phase: makePhase(over), caseFile: { synopsis: '', rules: [], records: [], rounds: [{ roundIndex: 0, title: '합성 시작', mcText: '' }] } })

  it('서버의 라운드 번호로 완료·현재·남음을 나누고, 펼치면 남은 단계 이름은 알려 주지 않는다', () => {
    render(<StepProgress state={state({ roundIndex: 2, roundCount: 5, title: '합성 조사' })} />)
    const bar = screen.getByRole('button', { name: '전체 진행: 3/5 단계' })
    fireEvent.click(bar)
    const items = within(screen.getByRole('list', { name: '전체 진행 단계' })).getAllByRole('listitem')
    expect(items.map((li) => li.textContent)).toEqual(['합성 시작 — 완료', '지난 단계 — 완료', '합성 조사 — 지금', '남은 단계', '남은 단계'])
  })

  it('재투표는 투표 단계 안의 추가 절차로 보인다', () => {
    render(<StepProgress state={state({ type: 'vote', stage: 'revote', roundIndex: 4, roundCount: 5 })} />)
    expect(screen.getByRole('button', { name: '전체 진행: 5/5 단계 · 재투표' })).toBeInTheDocument()
  })
})

describe('알림', () => {
  function Probe({ state, conn }: { state: StateDTO; conn?: 'connected' | 'reconnecting' }) {
    useGameNotices(state, conn)
    return null
  }
  const wrap = (state: StateDTO, conn: 'connected' | 'reconnecting' = 'connected') => (
    <ToastProvider>
      <Probe state={state} conn={conn} />
    </ToastProvider>
  )

  it('접속할 때 이미 있던 증거는 알리지 않고, 새로 받은 것과 공개 완료만 알린다', () => {
    const view = render(wrap(discussion({ evidence: boxes([card('a')]) })))
    expect(screen.queryByText(/발견했습니다/)).toBeNull()
    view.rerender(wrap(discussion({ evidence: boxes([card('a'), card('b')]) })))
    expect(screen.getByText('새 증거 1건을 발견했습니다.')).toBeInTheDocument()
    view.rerender(wrap(discussion({ evidence: boxes([card('a', { shared: true }), card('b')]) })))
    expect(screen.getByText('내 증거가 공용 증거함에 올라갔습니다.')).toBeInTheDocument()
  })

  it('남이 공개한 증거는 알림 문구에 쓰지 않는다', () => {
    const view = render(wrap(discussion()))
    view.rerender(wrap(discussion({ evidence: boxes([], [card('z')]) })))
    expect(screen.queryByText(/합성 증거/)).toBeNull()
    expect(screen.queryByText(/발견했습니다/)).toBeNull()
  })

  it('연결 끊김과 재연결을 한 번씩 알린다', () => {
    const state = discussion()
    const view = render(wrap(state))
    view.rerender(wrap(state, 'reconnecting'))
    expect(screen.getByText(/연결이 끊겼습니다/)).toBeInTheDocument()
    view.rerender(wrap(state))
    expect(screen.getByText('다시 연결되었습니다.')).toBeInTheDocument()
  })
})

describe('게임 화면 탭', () => {
  const view = (state: StateDTO) => <Started code="ABCD" token="t" state={state} onState={vi.fn()} refresh={vi.fn()} clockOffset={0} />
  const tabs = () => screen.getByRole('tablist', { name: '게임 화면 전환' })

  it('선택 표시 막대의 칸이 따라 옮겨 간다', () => {
    render(view(discussion()))
    expect(tabs().style.getPropertyValue('--cf-tab-i')).toBe('0')
    fireEvent.click(within(tabs()).getByRole('tab', { name: '인물' }))
    expect(tabs().style.getPropertyValue('--cf-tab-i')).toBe('3')
  })

  it('새로 공개된 증거는 증거함 탭에 표시하고, 열면 사라진다', async () => {
    const r = render(view(discussion({ evidence: boxes([], [card('old')]) })))
    expect(within(tabs()).queryByText(/새로 공개된 증거/)).toBeNull()
    r.rerender(view(discussion({ evidence: boxes([], [card('old'), card('new')]) })))
    expect(within(tabs()).getByText(', 새로 공개된 증거 1건')).toBeInTheDocument()
    await act(async () => {
      fireEvent.click(within(tabs()).getByRole('tab', { name: /증거함/ }))
    })
    expect(within(tabs()).queryByText(/새로 공개된 증거/)).toBeNull()
  })

  it('탭을 오가도 쓰던 메모가 남는다', async () => {
    render(view(discussion({ evidence: boxes() })))
    await act(async () => {
      fireEvent.click(within(tabs()).getByRole('tab', { name: '증거함' }))
    })
    const note = screen.getByRole('textbox', { name: '개인 메모' })
    await waitFor(() => expect(note).toBeEnabled())
    fireEvent.change(note, { target: { value: '합성 메모' } })
    fireEvent.click(within(tabs()).getByRole('tab', { name: '진행' }))
    fireEvent.click(within(tabs()).getByRole('tab', { name: '증거함' }))
    expect(screen.getByRole('textbox', { name: '개인 메모' })).toHaveValue('합성 메모')
  })
})

describe('폰 증거 상세', () => {
  it('목록을 펼치지 않고 바텀 시트에서 본문과 메모를 연다', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    render(<EvidenceBoard code="ABCD" token="t" state={discussion({ evidence: boxes([card('a')]) })} />)
    fireEvent.click(screen.getByRole('button', { name: /^합성 증거 a\s*발견 장소/ }))
    const sheet = await screen.findByRole('dialog', { name: '합성 증거 a' })
    expect(within(sheet).getByText('합성 본문')).toBeInTheDocument()
    expect(within(sheet).getByRole('textbox', { name: '합성 증거 a 내 메모' })).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: /공용 증거함에 공개/ })).toBeInTheDocument()
  })
})

describe('소리·진동 설정', () => {
  it('효과음은 기본 꺼짐이고 저장된다', () => {
    expect(loadPrefs()).toEqual({ sound: false, vibrate: true })
    savePrefs({ sound: true, vibrate: false })
    expect(loadPrefs()).toEqual({ sound: true, vibrate: false })
  })
})
