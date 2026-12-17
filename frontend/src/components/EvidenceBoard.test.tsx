import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EvidenceCardDTO, StateDTO } from '../api/types.ts'
import { ApiError } from '../api/client.ts'
import { makeState } from '../test/gameState.ts'
import { mockImageFetch } from '../test/imageMocks.ts'
import EvidenceBoard from './EvidenceBoard.tsx'

const api = vi.hoisted(() => ({
  getBoard: vi.fn(),
  saveNote: vi.fn(),
  setStar: vi.fn(),
  setSuspect: vi.fn(),
  shareEvidence: vi.fn(),
}))
vi.mock('../api/board.ts', () => api)

const board = (over: Record<string, unknown> = {}) => ({ note: '', noteRev: 0, suspectId: null, starred: [], ...over })

function card(n: number, over: Partial<EvidenceCardDTO> = {}): EvidenceCardDTO {
  return {
    ref: `secret-ref-${n}`,
    title: `증거 ${n}`,
    type: 'text',
    locationId: `secret-loc-${n}`,
    locationName: `장소 ${n}`,
    acquiredRound: `라운드 ${n}`,
    content: { paragraphs: [`본문 ${n}`] },
    shared: false,
    ...over,
  }
}

function stateWith(mine: EvidenceCardDTO[], shared: EvidenceCardDTO[] = [], over: Partial<StateDTO> = {}): StateDTO {
  return makeState({ evidence: { mine, shared, places: [] }, ...over })
}

async function flush() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0)
  })
}

async function setup(state: StateDTO) {
  const utils = render(<EvidenceBoard code="ABCD" token="t" state={state} />)
  await flush()
  return utils
}

describe('EvidenceBoard', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    Object.values(api).forEach((f) => f.mockReset())
    api.getBoard.mockResolvedValue(board())
    api.saveNote.mockImplementation(async (_c: string, _t: string, text: string, rev: number) => board({ note: text, noteRev: rev + 1 }))
    api.setStar.mockImplementation(async (_c: string, _t: string, ref: string, on: boolean) => board({ starred: on ? [ref] : [] }))
    api.setSuspect.mockImplementation(async (_c: string, _t: string, id: string | null) => board({ suspectId: id }))
    api.shareEvidence.mockResolvedValue({})
    mockImageFetch()
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('keeps the server order and gives every card the same shape (numbered marker only)', async () => {
    await setup(stateWith([card(3), card(1), card(2)]))
    const zone = screen.getByRole('heading', { name: /내 증거함/ }).closest('section') as HTMLElement
    const titles = within(zone).getAllByText(/^증거 \d$/).map((e) => e.textContent)
    expect(titles).toEqual(['증거 3', '증거 1', '증거 2'])
    const items = within(zone).getAllByRole('listitem')
    expect(items.map((li) => li.className)).toEqual(['eb-item', 'eb-item', 'eb-item'])
    expect(within(zone).getAllByRole('button', { name: /별표/ })).toHaveLength(3)
  })

  it('does not expose internal ids, refs or content kinds in the DOM', async () => {
    const { container } = await setup(
      stateWith([card(1), card(2, { type: 'chat', content: { participants: ['가', '나'], messages: [{ sender: '가', text: '안녕' }] } })]),
    )
    fireEvent.click(screen.getByRole('button', { expanded: false, name: /증거 2/ }))
    const html = container.innerHTML
    expect(html).not.toMatch(/secret-ref|secret-loc/)
    expect(container.textContent).not.toMatch(/(^|\s)(text|image|chat|record)(\s|$)/)
    expect(html).not.toMatch(/data-(ref|id|type|kind)/)
  })

  it('filters by star and by shared, and searches title/content', async () => {
    api.getBoard.mockResolvedValue(board({ starred: ['secret-ref-2'] }))
    await setup(stateWith([card(1), card(2), card(3)], [card(9, { title: '공용 증거 9', shared: true })]))
    fireEvent.click(screen.getByRole('tab', { name: '중요(별표)' }))
    const mineZone = screen.getByRole('heading', { name: /내 증거함/ }).closest('section') as HTMLElement
    expect(within(mineZone).getAllByRole('listitem')).toHaveLength(1)
    expect(within(mineZone).getByText('증거 2')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: '공개' }))
    expect(screen.queryByRole('heading', { name: /내 증거함/ })).toBeNull()
    expect(screen.getByText('공용 증거 9')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: '전체' }))
    fireEvent.change(screen.getByRole('searchbox', { name: '증거 제목 검색' }), { target: { value: '증거 3' } })
    expect(screen.queryByText('증거 1')).toBeNull()
    expect(screen.getByText('증거 3')).toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: '없는검색어' } })
    expect(screen.getAllByText('조건에 맞는 증거가 없습니다.').length).toBeGreaterThan(0)
  })

  it('toggles my star ("내 표시") through the API and says it is private', async () => {
    await setup(stateWith([card(1)]))
    expect(screen.getByText(/나만 보는 내 표시입니다/)).toBeInTheDocument()
    const star = screen.getByRole('button', { name: '증거 1 내 별표 표시' })
    expect(star).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(star)
    await flush()
    expect(api.setStar).toHaveBeenCalledWith('ABCD', 't', 'secret-ref-1', true)
    expect(screen.getByRole('button', { name: '증거 1 내 별표 해제' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('renders chat as bubbles, records as a table and image evidence with its transcript', async () => {
    await setup(
      stateWith([
        card(1, { type: 'chat', content: { participants: ['가영', '나리'], messages: [{ sender: '가영', text: '어디야?', time: '18:42' }, { sender: '나리', text: '집이야' }] } }),
        card(2, { type: 'record', content: { heading: '통화 기록', lines: ['18:10 | 발신', '18:30 | 수신'] } }),
        card(3, { type: 'image', content: { image: { url: '/api/img/x', alt: '현장 사진' }, caption: '현장', transcript: '벽에 적힌 숫자 417' } }),
      ]),
    )
    fireEvent.click(screen.getByRole('button', { expanded: false, name: /증거 1/ }))
    expect(screen.getByRole('list', { name: '대화 내용' })).toHaveTextContent('어디야?')
    fireEvent.click(screen.getByRole('button', { expanded: false, name: /증거 2/ }))
    expect(screen.getByRole('table')).toHaveTextContent('18:30')
    expect(screen.getAllByRole('cell')).toHaveLength(4)
    fireEvent.click(screen.getByRole('button', { expanded: false, name: /증거 3/ }))
    expect(screen.getByText('벽에 적힌 숫자 417')).toBeInTheDocument()
    expect(screen.getByText('판독 텍스트')).toBeInTheDocument()
  })

  it('sharing needs a confirmation sheet that warns it cannot be taken back', async () => {
    await setup(stateWith([card(1)]))
    fireEvent.click(screen.getByRole('button', { expanded: false, name: /증거 1/ }))
    fireEvent.click(screen.getByRole('button', { name: /공용 증거함에 공개/ }))
    expect(api.shareEvidence).not.toHaveBeenCalled()
    const sheet = screen.getByRole('dialog')
    expect(sheet).toHaveTextContent('회수할 수 없고')
    fireEvent.click(within(sheet).getByRole('button', { name: '취소' }))
    expect(api.shareEvidence).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: /공용 증거함에 공개/ }))
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '공개하기' }))
    await flush()
    expect(api.shareEvidence).toHaveBeenCalledWith('ABCD', 't', { evidenceRef: 'secret-ref-1' })
    expect(screen.getAllByText('공개됨').length).toBeGreaterThan(0)
  })

  it('autosaves the memo with a debounce (one save for several keystrokes) and shows the status', async () => {
    await setup(stateWith([]))
    const memo = screen.getByRole('textbox', { name: '개인 메모' })
    fireEvent.change(memo, { target: { value: '가' } })
    fireEvent.change(memo, { target: { value: '가나' } })
    fireEvent.change(memo, { target: { value: '가나다' } })
    expect(screen.getByText(/입력 중/)).toBeInTheDocument()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500)
    })
    expect(api.saveNote).not.toHaveBeenCalled()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })
    expect(api.saveNote).toHaveBeenCalledTimes(1)
    expect(api.saveNote).toHaveBeenCalledWith('ABCD', 't', '가나다', 0, false)
    expect(screen.getByText(/저장됨/)).toBeInTheDocument()
  })

  it('keeps the draft and retries later when saving fails (offline)', async () => {
    api.saveNote.mockRejectedValueOnce(new ApiError(0, 'network_error', '서버에 연결할 수 없습니다.'))
    await setup(stateWith([]))
    fireEvent.change(screen.getByRole('textbox', { name: '개인 메모' }), { target: { value: '메모' } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(900)
    })
    expect(screen.getByText(/저장하지 못했습니다/)).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: '개인 메모' })).toHaveValue('메모')
    expect(api.saveNote).toHaveBeenCalledTimes(1)
    // 곧바로 재시도 폭주가 없어야 한다
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000)
    })
    expect(api.saveNote).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: '지금 다시 저장' }))
    await flush()
    expect(api.saveNote).toHaveBeenCalledTimes(2)
    expect(screen.getByText(/저장됨/)).toBeInTheDocument()
  })

  it('explains a 409 note conflict and lets the user choose', async () => {
    api.saveNote.mockRejectedValueOnce(new ApiError(409, 'note_conflict', '다른 기기에서 메모가 바뀌었습니다.'))
    api.getBoard.mockResolvedValueOnce(board()).mockResolvedValue(board({ note: '다른 기기 메모', noteRev: 5 }))
    await setup(stateWith([]))
    fireEvent.change(screen.getByRole('textbox', { name: '개인 메모' }), { target: { value: '내 메모' } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(900)
    })
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('다른 기기에서 이 메모를 먼저 바꿨습니다')
    fireEvent.click(within(alert).getByRole('button', { name: '지금 쓴 내용으로 덮어쓰기' }))
    await flush()
    expect(api.saveNote).toHaveBeenLastCalledWith('ABCD', 't', '내 메모', 5, false)
  })

  it('scrolls the memo into view when focused (mobile keyboard)', async () => {
    const spy = vi.fn()
    Element.prototype.scrollIntoView = spy
    await setup(stateWith([]))
    fireEvent.focus(screen.getByRole('textbox', { name: '개인 메모' }))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400)
    })
    expect(spy).toHaveBeenCalled()
  })

  it('temporary suspect is private, not a vote, and saved through the API', async () => {
    await setup(stateWith([]))
    expect(screen.getByText(/투표가 아니며/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: /인물1/ }))
    await flush()
    expect(api.setSuspect).toHaveBeenCalledWith('ABCD', 't', 'c1')
    expect(screen.getByRole('radio', { name: /인물1/ })).toHaveAttribute('aria-checked', 'true')
  })
})

describe('EvidenceBoard: 검색 입력 (D-3)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    Object.values(api).forEach((f) => f.mockReset())
    api.getBoard.mockResolvedValue(board())
    mockImageFetch()
  })
  afterEach(() => vi.useRealTimers())
  it('공통 Input 스타일(cf-input: 16px 이상·48px 이상)을 쓴다', async () => {
    await setup(stateWith([card(1)]))
    expect(screen.getByRole('searchbox', { name: '증거 제목 검색' })).toHaveClass('cf-input')
  })
})
