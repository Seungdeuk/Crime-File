import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './api/client.ts'
import type { EvidenceCardDTO, HotspotObjectDTO, PuzzleDTO, StateDTO, TruthDTO } from './api/types.ts'
import EvidenceBoard from './components/EvidenceBoard.tsx'
import { hotspotLeft } from './screens/game/hotspot.ts'
import { InvestigationPanel } from './screens/game/InvestigationPanel.tsx'
import { TruthPanel } from './screens/game/TruthPanel.tsx'
import { makePhase, makeState } from './test/gameState.ts'
import { mockImageFetch } from './test/imageMocks.ts'
import { ToastProvider } from './ui/index.tsx'

const post = vi.hoisted(() => vi.fn())
vi.mock('./api/client.ts', async (orig) => ({
  ...(await orig<typeof import('./api/client.ts')>()),
  post,
  get: vi.fn().mockResolvedValue({}),
}))

const REF = 'z0123456789abcdef'
const reward: EvidenceCardDTO = {
  ref: 'r-1',
  title: '합성 보상 쪽지',
  type: 'text',
  locationId: 'loc-a',
  locationName: '가 방',
  acquiredRound: '수사 1',
  content: { paragraphs: ['보상 본문'] },
  shared: false,
}

function puzzle(over: Partial<PuzzleDTO> = {}): PuzzleDTO {
  return {
    ref: REF,
    title: '합성 자물쇠',
    locationName: '가 방',
    objectName: '합성 금고',
    solved: false,
    canSolve: true,
    viewable: true,
    prompt: ['합성 문제 글'],
    input: { type: 'digits', length: 4 },
    hints: [],
    hintsLeft: 2,
    rewardRefs: [],
    ...over,
  }
}
const solved = () => puzzle({ solved: true, canSolve: false, rewardRefs: ['r-1'] })

const safe: HotspotObjectDTO = { ref: 'h1', label: '합성 금고', x: 0.1, y: 0.2, w: 0.3, h: 0.25, checked: false, checkedBefore: false }

interface Over {
  object?: Partial<HotspotObjectDTO>
  phase?: Parameters<typeof makePhase>[0]
  mine?: EvidenceCardDTO[]
  objectsLeft?: number
}

function hs(p: PuzzleDTO | null, over: Over = {}): StateDTO {
  return makeState({
    phase: makePhase({ type: 'investigation', title: '수사 1', roundIndex: 3, ...over.phase }),
    investigation: {
      mode: 'hotspot',
      chargesTotal: 2,
      chargesLeft: 1,
      locations: [
        {
          id: 'loc-a',
          name: '가 방',
          description: '첫 번째 방',
          visited: true,
          detail: {
            image: { url: '/api/img/a', alt: '가 방 상세' },
            objectsLeft: over.objectsLeft ?? 3,
            objects: [{ ...safe, ...(p ? { puzzleRef: p.ref } : {}), ...over.object }],
          },
        },
      ],
    },
    evidence: { mine: over.mine ?? [], shared: [], places: [] },
    ...(p ? { puzzles: [p] } : {}),
  })
}

const props = () => ({ code: 'ABCD', token: 't', onState: vi.fn(), refresh: vi.fn(), onOpenBoard: vi.fn(), onStale: vi.fn() })

function setup(state: StateDTO) {
  const p = props()
  const ui = (s: StateDTO) => (
    <ToastProvider>
      <InvestigationPanel {...p} state={s} />
    </ToastProvider>
  )
  const view = render(ui(state))
  return { p, update: (s: StateDTO) => view.rerender(ui(s)) }
}

const list = (name: string) => screen.getByRole('list', { name })
const enter = () => fireEvent.click(within(list('장소 목록')).getByRole('button', { name: /가 방/ }))
const pickSafe = () => fireEvent.click(within(list('오브젝트 목록')).getByRole('button', { name: /합성 금고/ }))
const openFromList = () => fireEvent.click(within(list('내 잠긴 것 목록')).getByRole('button', { name: /합성 자물쇠/ }))
const dialog = () => screen.getByRole('dialog', { name: /잠겨 있습니다|열렸습니다/ })
const input = () => within(dialog()).getByRole('textbox', { name: '정답' })
const submitBtn = () => within(dialog()).getByRole('button', { name: /정답 제출|확인하는 중/ })
const type = (v: string) => fireEvent.change(input(), { target: { value: v } })

beforeEach(() => {
  // 오브젝트 목록은 "글로 조사하기" 를 켠 화면이다 (Phase 11 계약 §6).
  localStorage.setItem('crimefile:text-investigate', '1')
  post.mockReset()
  post.mockResolvedValue({})
  mockImageFetch()
})
afterEach(() => {
  localStorage.clear()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('잠긴 오브젝트', () => {
  it('조사 결과에 puzzleRef 가 오면 결과 시트 대신 퍼즐 시트가 열린다', async () => {
    const { update } = setup(hs(null))
    enter()
    pickSafe()
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '조사 확정' }))
    await waitFor(() => expect(post).toHaveBeenCalledOnce())
    update(hs(puzzle(), { object: { checked: true, result: { evidenceRefs: [] } } }))
    await waitFor(() => expect(dialog()).toHaveTextContent('합성 문제 글'))
    expect(screen.getAllByRole('dialog')).toHaveLength(1)
    expect(screen.queryByText('특별한 단서를 찾지 못했습니다.')).toBeNull()
  })

  it('발견한 잠긴 것은 횟수가 없고 일시정지여도 확인창·요청 없이 열리고, 글자로 상태를 보인다', async () => {
    setup(hs(puzzle(), { objectsLeft: 0, phase: { paused: true } }))
    enter()
    const map = await screen.findByRole('group', { name: '가 방 그림' })
    // 그림 위의 영역에는 상태 표시가 없고, 눌러도 같은 퍼즐 시트가 열린다.
    await waitFor(() => expect(map.querySelector('[data-hit]')).not.toBeNull())
    const hit = map.querySelector('[data-hit]') as HTMLElement
    expect(hit.textContent).toBe('')
    fireEvent.click(hit)
    expect(dialog()).toHaveTextContent('가 방 · 합성 금고')
    fireEvent.click(within(dialog()).getByRole('button', { name: '닫기' }))
    expect(within(list('오브젝트 목록')).getByRole('button', { name: /합성 금고/ })).toHaveTextContent('잠김')
    pickSafe()
    expect(screen.queryByRole('button', { name: '조사 확정' })).toBeNull()
    expect(dialog()).toHaveTextContent('가 방 · 합성 금고')
    expect(dialog()).toHaveTextContent('게임이 일시정지 중입니다')
    expect(within(dialog()).queryByRole('textbox')).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('푼 것은 열림으로 표시하고, 남은 조사 계산에서 퍼즐 오브젝트를 뺀다', () => {
    setup(hs(solved(), { mine: [reward] }))
    enter()
    expect(within(list('오브젝트 목록')).getByRole('button', { name: /합성 금고/ })).toHaveTextContent('열림')
    expect(within(list('내 잠긴 것 목록')).getByRole('button')).toHaveTextContent('열림')
    expect(hotspotLeft(hs(solved()).investigation!).objects).toBe(0)
  })

  it('라운드가 바뀌면 퍼즐 시트가 닫힌다', () => {
    const { update } = setup(hs(puzzle()))
    openFromList()
    expect(dialog()).toBeInTheDocument()
    update(hs(puzzle(), { phase: { roundIndex: 5 } }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})

describe('퍼즐 시트', () => {
  it('숫자 자판·자리 수를 안내하고, 오답이면 글자로 알린다', async () => {
    post.mockResolvedValue({ correct: false })
    setup(hs(puzzle()))
    openFromList()
    expect(input()).toHaveAttribute('inputmode', 'numeric')
    expect(dialog()).toHaveTextContent('숫자 4자리')
    expect(submitBtn()).toBeDisabled()
    type('1111')
    fireEvent.click(submitBtn())
    await waitFor(() => expect(dialog()).toHaveTextContent('정답이 아닙니다'))
    expect(post).toHaveBeenCalledWith(`/rooms/ABCD/puzzles/${REF}/answer`, { roundIndex: 3, answer: '1111' }, 't')
    expect(dialog().querySelector('form')).toHaveClass('pz-shake-1')
    expect(input()).toHaveValue('1111')
    type('2222')
    expect(dialog()).not.toHaveTextContent('정답이 아닙니다')
  })

  it('응답 전에는 다시 보낼 수 없다', async () => {
    let resolve!: (v: unknown) => void
    post.mockReturnValue(new Promise((r) => (resolve = r)))
    setup(hs(puzzle()))
    openFromList()
    type('1234')
    const form = dialog().querySelector('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    expect(submitBtn()).toBeDisabled()
    expect(post).toHaveBeenCalledOnce()
    await act(async () => resolve({ correct: false }))
  })

  it('맞히면 토스트와 보상 증거를 보이고 그 자리에서 공개하거나 증거함을 연다', async () => {
    post.mockResolvedValue({ correct: true })
    const { p, update } = setup(hs(puzzle()))
    openFromList()
    expect(screen.queryByText('보상 본문')).toBeNull()
    type('1234')
    fireEvent.click(submitBtn())
    await screen.findByText('잠금을 해제했습니다.')
    update(hs(solved(), { mine: [reward] }))
    expect(dialog()).toHaveTextContent('보상 본문')
    expect(within(dialog()).queryByRole('textbox')).toBeNull()
    expect(dialog().querySelector('.pz-head--unlock')).not.toBeNull()
    fireEvent.click(within(dialog()).getByRole('button', { name: /공용 증거함에 공개/ }))
    fireEvent.click(screen.getByRole('button', { name: '공개하기' }))
    await waitFor(() => expect(post).toHaveBeenLastCalledWith('/rooms/ABCD/evidence/share', { evidenceRef: 'r-1' }, 't'))
    fireEvent.click(within(dialog()).getByRole('button', { name: /증거함에서 보기/ }))
    expect(p.onOpenBoard).toHaveBeenCalled()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('제출 제한은 남은 초를 알리고, 지나면 다시 낼 수 있다', async () => {
    vi.useFakeTimers()
    post.mockRejectedValue(new ApiError(429, 'rate_limited', 'x', 3))
    setup(hs(puzzle()))
    openFromList()
    type('1111')
    await act(async () => void fireEvent.click(submitBtn()))
    expect(dialog()).toHaveTextContent('3초 후 다시 시도해 주세요')
    expect(submitBtn()).toBeDisabled()
    act(() => void vi.advanceTimersByTime(1100))
    expect(dialog()).toHaveTextContent('2초 후')
    act(() => void vi.advanceTimersByTime(2100))
    expect(dialog()).not.toHaveTextContent('초 후')
    expect(submitBtn()).toBeEnabled()
  })

  it('상태의 retryAfterSec 도 제출을 막는다', () => {
    setup(hs(puzzle({ retryAfterSec: 20 })))
    openFromList()
    type('1111')
    expect(dialog()).toHaveTextContent('20초 후')
    expect(submitBtn()).toBeDisabled()
  })

  it('힌트는 확인한 뒤에 요청하고, 연 힌트와 남은 개수를 보인다', async () => {
    const { update } = setup(hs(puzzle()))
    openFromList()
    fireEvent.click(within(dialog()).getByRole('button', { name: '힌트 보기 (남은 2개)' }))
    expect(post).not.toHaveBeenCalled()
    fireEvent.click(within(dialog()).getByRole('button', { name: '힌트 열기' }))
    await waitFor(() => expect(post).toHaveBeenCalledWith(`/rooms/ABCD/puzzles/${REF}/hint`, { roundIndex: 3 }, 't'))
    update(hs(puzzle({ hints: ['합성 힌트 하나'], hintsLeft: 1 })))
    expect(within(dialog()).getByRole('list', { name: '연 힌트' })).toHaveTextContent('합성 힌트 하나')
    expect(within(dialog()).getByRole('button', { name: '힌트 보기 (남은 1개)' })).toBeInTheDocument()
    update(hs(puzzle({ hints: ['합성 힌트 하나', '합성 힌트 둘'], hintsLeft: 0 })))
    expect(within(dialog()).queryByRole('button', { name: /힌트 보기/ })).toBeNull()
    expect(dialog()).toHaveTextContent('남은 힌트가 없습니다')
  })

  it('지금 낼 수 없거나 볼 수 없으면 알리고 입력을 두지 않는다', () => {
    const { update } = setup(hs(puzzle({ canSolve: false })))
    openFromList()
    expect(dialog()).toHaveTextContent('지금은 정답을 낼 수 없습니다')
    expect(dialog()).toHaveTextContent('합성 문제 글')
    expect(within(dialog()).queryByRole('textbox')).toBeNull()
    expect(within(dialog()).queryByRole('button', { name: /힌트 보기/ })).toBeNull()
    update(hs(puzzle({ canSolve: false, viewable: false, prompt: undefined, input: undefined, hints: undefined })))
    expect(dialog()).toHaveTextContent('지금은 열 수 없습니다')
    expect(dialog()).not.toHaveTextContent('합성 문제 글')
  })

  it('stale_round 는 바깥 안내에 맡기고, puzzle_closed 는 이유를 보인다', async () => {
    post.mockRejectedValueOnce(new ApiError(409, 'stale_round', 'x')).mockRejectedValueOnce(new ApiError(409, 'puzzle_closed', 'x'))
    const { p } = setup(hs(puzzle()))
    openFromList()
    type('1111')
    fireEvent.click(submitBtn())
    await waitFor(() => expect(p.onStale).toHaveBeenLastCalledWith(true))
    expect(p.refresh).toHaveBeenCalled()
    await waitFor(() => expect(submitBtn()).toBeEnabled())
    fireEvent.click(submitBtn())
    await waitFor(() => expect(dialog()).toHaveTextContent('지금은 정답을 낼 수 없습니다.'))
  })

  it('입력하던 답은 닫으면 남지 않고, 문제 그림은 확대할 수 있다', async () => {
    setup(hs(puzzle({ image: { url: '/api/img/pz', alt: '합성 문제 그림' } })))
    openFromList()
    expect(await within(dialog()).findByRole('button', { name: '합성 문제 그림 크게 보기' })).toBeInTheDocument()
    type('99')
    fireEvent.click(within(dialog()).getByRole('button', { name: '닫기' }))
    openFromList()
    expect(input()).toHaveValue('')
  })
})

describe('증거함과 결과', () => {
  const talk = (p: PuzzleDTO, roundIndex = 4) =>
    makeState({ phase: makePhase({ type: 'discussion', title: '토론', roundIndex }), evidence: { mine: [], shared: [], places: [] }, puzzles: [p] })

  it('토론 라운드의 증거함에서 다시 열 수 있고, 라운드가 바뀌면 닫힌다', () => {
    const view = render(<EvidenceBoard code="ABCD" token="t" state={talk(puzzle({ canSolve: false }))} />)
    openFromList()
    expect(dialog()).toHaveTextContent('지금은 정답을 낼 수 없습니다')
    view.rerender(<EvidenceBoard code="ABCD" token="t" state={talk(puzzle({ canSolve: false }), 5)} />)
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('puzzles 가 없으면 퍼즐 화면이 없다', () => {
    setup(hs(null))
    enter()
    render(<EvidenceBoard code="ABCD" token="t" state={makeState({ phase: makePhase({ type: 'discussion' }) })} />)
    expect(screen.queryByText('내 잠긴 것')).toBeNull()
    expect(screen.queryByText('잠김')).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  const truth: TruthDTO = { motive: '동기', story: ['전말'], timeline: [], keyEvidence: [], endings: [] }
  const showAll = () => {
    const all = screen.queryByRole('button', { name: '한 번에 모두 보기' })
    if (all) fireEvent.click(all)
  }

  it('결과 화면에 퍼즐 기록을 보인다', () => {
    const base = { locationName: '가 방', objectName: '합성 금고', prompt: ['합성 문제 글'], answers: ['1234'], explanation: ['합성 풀이'], rewards: [{ ref: 'r-1', title: '합성 보상 쪽지' }] }
    render(
      <TruthPanel
        token="t"
        state={makeState()}
        truth={{
          ...truth,
          puzzles: [
            { ...base, title: '푼 자물쇠', discoveredBy: ['인물1 (참가자1)'], solvedBy: ['인물1 (참가자1)'] },
            { ...base, title: '못 푼 자물쇠', discoveredBy: [], solvedBy: [], rewards: [] },
          ],
        }}
      />,
    )
    showAll()
    const section = screen.getByRole('region', { name: '퍼즐 기록' })
    expect(section).toHaveTextContent('해결한 사람: 인물1 (참가자1)')
    expect(section).toHaveTextContent('아무도 발견하지 못함')
    expect(section).toHaveTextContent('아무도 풀지 못함')
    expect(section).toHaveTextContent('1234')
    expect(section).toHaveTextContent('합성 풀이')
    expect(section).toHaveTextContent('합성 보상 쪽지')
  })

  it('puzzles 가 없는 결과에는 퍼즐 기록이 없다', () => {
    render(<TruthPanel token="t" state={makeState()} truth={truth} />)
    showAll()
    expect(screen.queryByText('퍼즐 기록')).toBeNull()
  })
})
