import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EvidenceCardDTO, StateDTO } from './api/types.ts'
import EvidenceBoard from './components/EvidenceBoard.tsx'
import { EvidenceBody, EvidenceDetail } from './components/EvidenceDetail.tsx'
import { timedRows } from './components/evidenceUtils.ts'
import { InvestigationPanel } from './screens/game/InvestigationPanel.tsx'
import { Lobby } from './screens/Lobby.tsx'
import { Started } from './screens/Started.tsx'
import { makePhase, makeState } from './test/gameState.ts'

/** Phase 7 계약 §2 (안내·도움말, 단계 안내, 진행 버튼, 증거 표현, 증거별 메모). 모든 값은 합성이다. */

interface Call {
  url: string
  method: string
  body: Record<string, unknown> | null
}
let calls: Call[] = []
let board: Record<string, unknown> = {}
let memoStatus: { status: number; code: string } | null = null

beforeEach(() => {
  calls = []
  board = { note: '', noteRev: 0, suspectId: null, starred: [] }
  memoStatus = null
  localStorage.clear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: { method?: string; body?: string }) => {
      calls.push({ url, method: init?.method ?? 'GET', body: init?.body ? JSON.parse(init.body) : null })
      const ok = (body: unknown) => ({ ok: true, status: 200, headers: { get: (): string | null => null }, json: async () => body })
      if (url.endsWith('/me/evidence-memo') && memoStatus) {
        const { status, code } = memoStatus
        return { ok: false, status, headers: { get: (): string | null => null }, json: async () => ({ error: { code, message: '실패' } }) }
      }
      if (url.endsWith('/me/role')) return ok({
        character: { id: 'c1', name: '합성', age: 30, job: '교사', persona: '', publicBio: '' },
        relationToVictim: '', relations: [], whereabouts: '', knownFacts: [], secrets: [],
        goal: '', actingNotes: '', privateUpdates: [],
      })
      if (url.includes('/me/')) return ok(board)
      return ok({})
    }),
  )
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  localStorage.clear()
})

const posts = (suffix: string) => calls.filter((c) => c.method === 'POST' && c.url.endsWith(suffix))

function mount(state: StateDTO) {
  const props = { code: 'ABCD', token: 't', onState: vi.fn(), refresh: vi.fn(), clockOffset: 0 }
  const u = render(<Started {...props} state={state} />)
  return { ...u, props, again: (s: StateDTO) => u.rerender(<Started {...props} state={s} />) }
}

const card = (n: number, over: Partial<EvidenceCardDTO> = {}): EvidenceCardDTO => ({
  ref: `ref-${n}`,
  title: `증거 ${n}`,
  type: 'text',
  locationId: 'loc-a',
  locationName: '서재',
  acquiredRound: '현장 조사',
  content: { paragraphs: [`본문 ${n}`] },
  shared: false,
  ...over,
})

const ready = (over: Partial<NonNullable<StateDTO['roundReady']>> = {}) => ({ you: false, count: 1, total: 4, members: [], ...over })

const investigating = (chargesLeft: number, over: Partial<StateDTO> = {}): StateDTO =>
  makeState({
    phase: makePhase({ type: 'investigation', title: '현장 조사', advanceMode: 'all_ready', roundIndex: 3, roundId: 'r3', roundCount: 8 }),
    roundReady: ready(),
    investigation: { mode: 'location', chargesTotal: 2, chargesLeft, locations: [{ id: 'loc-a', name: '서재', description: '방', visited: true }] },
    ...over,
  })

describe('안내와 도움말', () => {
  const lobby = () =>
    makeState({ room: { code: 'ABCD', status: 'LOBBY', scenarioId: 's', scenarioTitle: '합성 사건', targetPlayers: 4 }, phase: null })
  const show = () => render(<Lobby code="ABCD" token="t" state={lobby()} onState={() => {}} onLeft={() => {}} />)

  it('처음 한 번 자동으로 열리고, 3장을 넘겨 닫으면 다시 열리지 않으며 "진행 방법"으로 다시 연다', () => {
    show()
    const dialog = screen.getByRole('dialog', { name: '진행 방법' })
    expect(dialog).toHaveTextContent('1 / 3')
    expect(dialog).toHaveTextContent('범인만 거짓말할 수 있습니다.')
    fireEvent.click(within(dialog).getByRole('button', { name: '다음' }))
    expect(dialog).toHaveTextContent('비밀을 먼저 말할 의무는 없습니다.')
    fireEvent.click(within(dialog).getByRole('button', { name: '이전' }))
    expect(dialog).toHaveTextContent('1 / 3')
    fireEvent.click(within(dialog).getByRole('button', { name: '다음' }))
    fireEvent.click(within(dialog).getByRole('button', { name: '다음' }))
    expect(dialog).toHaveTextContent('놓친 증거는 다음 라운드에도 조사할 수 있는 경우에만 얻을 수 있습니다.')
    expect(dialog).toHaveTextContent('투표')
    expect(dialog).toHaveTextContent('이 사건의 규칙을 따릅니다.')
    fireEvent.click(within(dialog).getByRole('button', { name: '알겠습니다' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    cleanup()
    show()
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '진행 방법' }))
    expect(screen.getByRole('dialog', { name: '진행 방법' })).toHaveTextContent('1 / 3')
  })

  it('건너뛸 수 있다', () => {
    show()
    fireEvent.click(screen.getByRole('button', { name: '건너뛰기' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('게임 중 헤더의 도움말: 안내 내용 + 사건 규칙·공통 규칙', () => {
    mount(investigating(0, { caseFile: { synopsis: '개요', rules: ['합성 사건 규칙'], records: [], rounds: [] } }))
    fireEvent.click(screen.getByRole('button', { name: '도움말 열기' }))
    const dialog = screen.getByRole('dialog', { name: '도움말' })
    for (const t of ['당신은 용의자입니다', '합성 사건 규칙', '이 사건의 규칙이 공통 규칙과 다르면 이 사건의 규칙을 따릅니다.', '모르는 사실은 지어내지 않습니다. 범인도 증거를 조작하거나 없는 증거와 목격담을 꾸며낼 수 없습니다.'])
      expect(dialog).toHaveTextContent(t)
  })
})

describe('단계 안내 카드', () => {
  const guide = () => screen.getByRole('region', { name: '지금 할 일' })

  it.each([
    ['role_read', '역할 확인 완료'],
    ['briefing', '브리핑 건너뛰기'],
    ['introduction', '자기소개 마침'],
    ['investigation', '조사 종료 동의'],
    ['discussion', '토론 마침 동의'],
  ])('%s: 단계 번호·할 일·넘어가는 방법과 단계에 맞는 버튼', async (type, label) => {
    mount(makeState({ phase: makePhase({ type, title: '합성 라운드', roundIndex: 2, roundCount: 8, advanceMode: 'all_ready' }), roundReady: ready() }))
    expect(within(guide()).getByRole('heading', { name: '3/8 단계 · 합성 라운드' })).toBeInTheDocument()
    const steps = guide().querySelectorAll('.gm-step__list li')
    expect(steps.length).toBeGreaterThanOrEqual(2)
    expect(steps.length).toBeLessThanOrEqual(4)
    if (type === 'investigation') {
      const dock = screen.getByRole('group', { name: '단계 진행' })
      expect(dock).toHaveTextContent('전원 동의 시 종료')
      expect(dock).toHaveTextContent('동의 1/4명')
      expect(screen.getAllByText(/동의 1\/4명/)).toHaveLength(1)
      expect(screen.queryByText(/참가자별 현황/)).toBeNull()
    } else {
      expect(guide()).toHaveTextContent(new RegExp(`전원이 '${label}'(을|를) 누르면 넘어갑니다`))
      expect(guide()).toHaveTextContent('현재 1/4')
    }
    if (type === 'role_read') {
      await screen.findByRole('button', { name: '역할 열기' })
      fireEvent.click(within(guide()).getByRole('button', { name: '역할 카드 보기' }))
      expect(screen.getByRole('tab', { name: '핵심' })).toBeInTheDocument()
      expect(posts('/round/ready')).toHaveLength(0)
    }
    expect(within(screen.getByRole('group', { name: '단계 진행' })).getByRole('button', { name: label })).toBeInTheDocument()
    // 안내 카드가 진행자 안내보다 먼저 보인다
    const mc = screen.getByRole('region', { name: '진행자 안내' })
    expect(guide().compareDocumentPosition(mc) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it.each([
    ['role_read', '역할 카드 보기'],
    ['investigation', '조사할 곳 보기'],
  ])('%s 동의 라운드: 본문으로 가는 버튼이 동의 버튼보다 위에 있다', (type, jump) => {
    mount(makeState({ phase: makePhase({ type, advanceMode: 'all_ready' }), roundReady: ready() }))
    const go = within(guide()).getByRole('button', { name: new RegExp(jump) })
    const consent = screen.getByRole('region', { name: '다음 단계로 진행' })
    expect(go.compareDocumentPosition(consent) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('단서 회의에서는 다음 조사 차수와 완료 버튼을 보여 주고, 안내를 펼쳐도 단계가 바뀌지 않는다', () => {
    const u = mount(makeState({
      phase: makePhase({ type: 'discussion', roundIndex: 5, nextType: 'investigation', investigationCount: 1, advanceMode: 'all_ready' }),
      roundReady: ready(),
    }))
    expect(guide()).toHaveTextContent('다음 · 2차 조사')
    expect(screen.getByRole('button', { name: '단서 회의 완료' })).toBeEnabled()
    fireEvent.click(screen.getByText('진행 방법'))
    expect(screen.queryByRole('button', { name: /진행 위치로/ })).toBeNull()
    expect(screen.getByRole('group', { name: '단계 진행' })).toHaveTextContent('동의 1/4명')
    expect(calls.some((c) => c.url.endsWith('/round/ready'))).toBe(false)
    u.again(makeState({
      phase: makePhase({ type: 'discussion', roundIndex: 7, nextType: 'vote', advanceMode: 'all_ready' }),
      roundReady: ready(),
    }))
    expect(guide()).toHaveTextContent('다음 · 투표')
    expect(screen.getByRole('button', { name: '최종 토론 완료' })).toBeEnabled()
    expect(screen.getByText('진행 방법').closest('details')).not.toHaveAttribute('open')
  })

  it('timer 라운드는 자동으로 넘어간다고 알리고 동의 버튼이 없다. roundCount 가 없어도 동작한다', () => {
    mount(makeState({ phase: makePhase({ type: 'discussion', title: '토론', roundIndex: 1 }) }))
    expect(guide()).toHaveTextContent('2단계 · 토론')
    expect(guide()).toHaveTextContent('시간이 끝나면 자동으로 넘어갑니다.')
    expect(guide()).not.toHaveTextContent('undefined')
    expect(screen.queryByRole('region', { name: '다음 단계로 진행' })).toBeNull()
    expect(within(guide()).getByRole('button', { name: '토론 자료 보기' })).toBeInTheDocument()
  })

  it('토론에는 접어 둔 "질문이 막힐 때" 5개가 있고 다른 단계에는 없다', () => {
    const u = mount(makeState({ phase: makePhase({ type: 'discussion' }) }))
    const more = screen.getByText('질문이 막힐 때').closest('details') as HTMLDetailsElement
    expect(more.open).toBe(false)
    expect(more.querySelectorAll('li')).toHaveLength(5)
    u.again(makeState({ phase: makePhase({ type: 'briefing' }) }))
    expect(screen.queryByText('질문이 막힐 때')).toBeNull()
  })

  it('투표·재투표 단계에도 있고, 결과 화면에는 없다', () => {
    const vote = { voteRound: 1 as const, candidates: ['c1'], youVoted: false, votedCount: 0, total: 4 }
    const u = mount(makeState({ phase: makePhase({ type: 'vote', title: '투표' }), vote }))
    expect(guide()).toHaveTextContent('모두 투표하거나 시간이 끝나면')
    u.again(makeState({ phase: makePhase({ type: 'vote', title: '투표', stage: 'revote' }), vote: { ...vote, voteRound: 2 } }))
    expect(guide()).toHaveTextContent('동률이 된 후보')
    u.again(makeState({ room: { code: 'ABCD', status: 'RESULT', scenarioId: 's', scenarioTitle: '합성', targetPlayers: 4 }, phase: null, result: { step: 0, final: false } }))
    expect(screen.queryByRole('region', { name: '지금 할 일' })).toBeNull()
  })

  it('안내 문구는 인물·장소·증거 이름을 담지 않는다', () => {
    mount(investigating(1, { evidence: { mine: [card(1)], shared: [], places: [] } }))
    const fixed = guide().querySelector('.gm-step__list')!.textContent + guide().querySelector('.gm-step__goal')!.textContent!
    expect(fixed).not.toMatch(/인물\d|참가자\d|서재|증거 1/)
  })
})

describe('조사 종료 동의 확인창', () => {
  it('조사 기회가 남아 있으면 확인창을 거쳐야 제출한다', async () => {
    mount(investigating(2))
    fireEvent.click(screen.getByRole('button', { name: '조사 종료 동의' }))
    expect(posts('/round/ready')).toHaveLength(0)
    const dialog = screen.getByRole('dialog', { name: '조사를 마칠까요?' })
    expect(dialog).toHaveTextContent('남은 조사 2회가 사라집니다')
    fireEvent.click(within(dialog).getByRole('button', { name: '계속 조사하기' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(posts('/round/ready')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: '조사 종료 동의' }))
    fireEvent.click(screen.getByRole('button', { name: '그래도 조사 종료 동의' }))
    await waitFor(() => expect(posts('/round/ready')).toHaveLength(1))
    expect(posts('/round/ready')[0].body).toMatchObject({ roundIndex: 3 })
  })

  it('마지막 동의는 조사 기회를 다 써도 즉시 종료 확인을 받는다', async () => {
    mount(investigating(0, { roundReady: ready({ count: 3 }) }))
    fireEvent.click(screen.getByRole('button', { name: '조사 종료 동의' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('마지막 동의')
    expect(posts('/round/ready')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: '동의하고 즉시 종료' }))
    await waitFor(() => expect(posts('/round/ready')).toHaveLength(1))
  })

  it('남은 기회가 없으면 바로 제출한다', async () => {
    mount(investigating(0))
    fireEvent.click(screen.getByRole('button', { name: '조사 종료 동의' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    await waitFor(() => expect(posts('/round/ready')).toHaveLength(1))
  })

  it('확인창이 열린 사이 라운드가 넘어가면 창이 닫히고 제출하지 않는다', () => {
    const u = mount(investigating(2))
    fireEvent.click(screen.getByRole('button', { name: '조사 종료 동의' }))
    u.again(investigating(2, { phase: makePhase({ type: 'investigation', advanceMode: 'all_ready', roundIndex: 5, roundId: 'r5' }) }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(posts('/round/ready')).toHaveLength(0)
  })
})

describe('조사 화면에서 바로 공개', () => {
  const panel = (state: StateDTO) =>
    render(<InvestigationPanel code="ABCD" token="t" state={state} onState={vi.fn()} refresh={vi.fn()} onOpenBoard={vi.fn()} />)
  const evidence = { mine: [card(1)], shared: [], places: [] }

  it('확인 후 기존 공개 API 를 부르고, 증거는 한 곳에만 있다', async () => {
    panel(investigating(0, { evidence }))
    expect(screen.getAllByText('증거 1')).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: /증거 1/ }))
    fireEvent.click(screen.getByRole('button', { name: /공용 증거함에 공개/ }))
    expect(posts('/evidence/share')).toHaveLength(0)
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '공개하기' }))
    await waitFor(() => expect(screen.getByText('공개됨')).toBeInTheDocument())
    expect(posts('/evidence/share')[0].body).toMatchObject({ evidenceRef: 'ref-1' })
    expect(screen.queryByRole('button', { name: /공용 증거함에 공개/ })).toBeNull()
  })

  it('일시정지 중에는 공개 버튼이 없다', () => {
    panel(investigating(0, { evidence, phase: makePhase({ type: 'investigation', paused: true }) }))
    fireEvent.click(screen.getByRole('button', { name: /증거 1/ }))
    expect(screen.queryByRole('button', { name: /공용 증거함에 공개/ })).toBeNull()
  })

  it('장소 목록에 없는 이번 라운드 증거는 위에 한 번만 모아 보여 준다', () => {
    panel(investigating(0, { phase: makePhase({ type: 'investigation', title: '현장 조사' }), evidence: { mine: [card(2, { locationId: 'elsewhere' })], shared: [], places: [] } }))
    expect(screen.getByRole('heading', { name: '이번 라운드에 새로 얻은 증거' })).toBeInTheDocument()
    expect(screen.getAllByText('증거 2')).toHaveLength(1)
  })
})

describe('증거 표현', () => {
  const body = (content: EvidenceCardDTO['content']) => render(<EvidenceBody card={{ title: '합성 물건', content, locationName: '창고' }} token="t" />)

  it.each(['document', 'receipt', 'photo', 'object', 'letter'] as const)('%s: 틀만 바꾸고 원문 글자는 그대로다', (presentation) => {
    const { container } = body({ presentation, heading: '머리글', paragraphs: ['  원문  그대로, 1,200원 '], lines: ['커피 | 4,500', '합계 | 4,500'] })
    expect(container.querySelector(`.eb-pres--${presentation}`)).not.toBeNull()
    expect(container.querySelector('p')!.textContent).toBe('  원문  그대로, 1,200원 ')
    expect([...container.querySelectorAll('.eb-record td')].map((c) => c.textContent)).toEqual(['커피', '4,500', '합계', '4,500'])
    expect(container.textContent).not.toMatch(/중요|핵심|결정적/)
  })

  it('서술 문서는 행별로 읽고 금액·시각·번호와 원문 순서를 보존한다', () => {
    const lines = ['가상 접수 번호 T-99', '18:00 출발, 3,500원', '다시 검토. 다음 날 확인.']
    const { container } = body({ presentation: 'document', lines })
    expect([...container.querySelectorAll('li')].map(li => li.textContent)).toEqual(lines)
  })

  it('표현 힌트가 없으면 지금 모양이다', () => {
    const { container } = body({ paragraphs: ['글'] })
    expect(container.querySelector('.eb-pres')).toBeNull()
  })

  it('object 는 발견 물품 표를 붙인다', () => {
    body({ presentation: 'object', paragraphs: ['설명'] })
    const table = screen.getByRole('table', { name: '발견 물품' })
    expect(table).toHaveTextContent('합성 물건')
    expect(table).toHaveTextContent('창고')
  })

  it('모든 줄이 시각으로 시작하는 기록은 시각/항목 표다', () => {
    body({ lines: ['21:05 문이 열림', '오후 9시 10분 불이 꺼짐'] })
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['시각', '항목'])
    expect(screen.getAllByRole('cell').map((c) => c.textContent)).toEqual(['21:05', '문이 열림', '오후 9시 10분', '불이 꺼짐'])
  })

  it('구간·일반 줄은 나누지 않는다', () => {
    expect(timedRows(['21:00 ~ 21:30 회의'])).toBeNull()
    expect(timedRows(['21:00 문', '메모'])).toBeNull()
    expect(timedRows(['21:00까지 대기'])).toBeNull()
  })

  it('"글 크게 보기"로 같은 원문을 크게 연다', () => {
    render(<EvidenceDetail card={card(1)} token="t" />)
    fireEvent.click(screen.getByRole('button', { name: '글 크게 보기' }))
    expect(within(screen.getByRole('dialog', { name: '증거 1' })).getByText('본문 1')).toBeInTheDocument()
  })
})

describe('증거함: 필터와 증거별 메모', () => {
  const state = () =>
    makeState({
      phase: makePhase({ type: 'discussion' }),
      evidence: { mine: [card(1), card(2, { locationName: '정원', acquiredRound: '2차 조사' })], shared: [], places: [] },
    })
  const flush = async (ms = 0) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
  }
  const show = async () => {
    vi.useFakeTimers()
    const u = render(<EvidenceBoard code="ABCD" token="t" state={state()} />)
    await flush()
    return u
  }
  const open = (n: number) => fireEvent.click(screen.getByRole('button', { name: new RegExp(`증거 ${n}\\s*발견`) }))
  const memo = (n: number) => screen.getByRole('textbox', { name: `증거 ${n} 내 메모` })

  it('장소별·라운드별로 거른다', async () => {
    await show()
    fireEvent.change(screen.getByRole('combobox', { name: '장소별 보기' }), { target: { value: '정원' } })
    expect(screen.queryByText('증거 1')).toBeNull()
    expect(screen.getByText('증거 2')).toBeInTheDocument()
    fireEvent.change(screen.getByRole('combobox', { name: '라운드별 보기' }), { target: { value: '현장 조사' } })
    expect(screen.queryByText('증거 2')).toBeNull()
    fireEvent.change(screen.getByRole('combobox', { name: '장소별 보기' }), { target: { value: '' } })
    expect(screen.getByText('증거 1')).toBeInTheDocument()
  })

  it('서버의 메모를 보여 주고, 입력을 멈추면 그 증거의 ref 로 저장한다', async () => {
    board = { ...board, memos: [{ ref: 'ref-2', text: '적어 둔 것' }] }
    await show()
    open(2)
    expect(memo(2)).toHaveValue('적어 둔 것')
    open(1)
    fireEvent.change(memo(1), { target: { value: '가' } })
    fireEvent.change(memo(1), { target: { value: '가나' } })
    expect(posts('/me/evidence-memo')).toHaveLength(0)
    await flush(900)
    expect(posts('/me/evidence-memo')).toHaveLength(1)
    expect(posts('/me/evidence-memo')[0].body).toMatchObject({ ref: 'ref-1', text: '가나' })
    expect(memo(1).closest('.eb-memo')).toHaveTextContent('저장됨')
    expect(memo(2)).toHaveValue('적어 둔 것')
    expect(memo(1)).toHaveAttribute('maxlength', '500')
  })

  it('비우면 빈 문자열을 보내 지운다', async () => {
    board = { ...board, memos: [{ ref: 'ref-1', text: '지울 것' }] }
    await show()
    open(1)
    fireEvent.change(memo(1), { target: { value: '' } })
    await flush(900)
    expect(posts('/me/evidence-memo')[0].body).toMatchObject({ ref: 'ref-1', text: '' })
  })

  it('보드를 닫으면 남은 입력을 바로 보낸다', async () => {
    const u = await show()
    open(1)
    fireEvent.change(memo(1), { target: { value: '마지막 입력' } })
    u.unmount()
    await flush()
    expect(posts('/me/evidence-memo')[0].body).toMatchObject({ ref: 'ref-1', text: '마지막 입력' })
  })

  it('종료 후 거절(409)은 이유를 알리고 반복해서 보내지 않는다', async () => {
    memoStatus = { status: 409, code: 'game_finished' }
    await show()
    open(1)
    fireEvent.change(memo(1), { target: { value: '늦은 메모' } })
    await flush(900)
    await flush(20_000)
    expect(posts('/me/evidence-memo')).toHaveLength(1)
    expect(memo(1).closest('.eb-memo')).toHaveTextContent('게임이 끝나 메모를 저장할 수 없습니다.')
    expect(memo(1)).toHaveValue('늦은 메모')
  })
})

describe('사건 현장 단계', () => {
  const scene = { url: '/api/rooms/ABCD/assets/round/r-scene', alt: '합성 현장' }
  const images = { rounds: [{ roundId: 'r-scene', image: scene }], scene }
  const caseFile = { synopsis: '합성 개요', rules: [], records: [], rounds: [] }
  const onScene = () =>
    makeState({
      phase: makePhase({ type: 'scene', title: '사건 현장', roundId: 'r-scene', roundIndex: 3, roundCount: 9, advanceMode: 'all_ready' }),
      roundReady: ready(),
      images,
      caseFile,
    })

  it('안내 문구, 현장 그림, "수사 시작" 버튼을 보여 주고 증거함은 아직 없다', () => {
    mount(onScene())
    const guide = screen.getByRole('region', { name: '지금 할 일' })
    const panel = screen.getByRole('region', { name: '사건 현장' })
    expect(panel).toHaveTextContent('당신은 현장에 도착했습니다. 먼저 사건 현장을 살펴보세요.')
    // 폰 첫 화면에 그림이 보이도록 안내 카드보다 위에 있다
    expect(panel.compareDocumentPosition(guide) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(screen.getByRole('group', { name: '단계 진행' })).getByRole('button', { name: '수사 시작' })).toBeInTheDocument()
    expect(screen.getAllByRole('region', { name: '사건 현장' })).toHaveLength(1)
    expect(screen.queryByRole('tab', { name: '증거함' })).toBeNull()
  })

  it('지난 뒤에는 인물 탭과 사건 기록에서 "사건 현장"으로 한 번씩 다시 본다', () => {
    mount(makeState({ phase: makePhase({ type: 'discussion', roundId: 'r5', roundIndex: 5 }), images, caseFile }))
    fireEvent.click(screen.getByRole('tab', { name: '인물' }))
    const gallery = screen.getByRole('region', { name: '사건 자료' })
    expect(gallery.querySelectorAll('figure')).toHaveLength(1)
    expect(gallery).toHaveTextContent('사건 현장')
    expect(gallery).not.toHaveTextContent('이번 라운드 자료')
    fireEvent.click(screen.getByRole('button', { name: '사건 기록 열기' }))
    expect(within(screen.getByRole('dialog')).getByRole('region', { name: '사건 현장' })).toBeInTheDocument()
  })

  it('도달 전에는 현장 항목이 없다', () => {
    mount(makeState({ phase: makePhase({ type: 'briefing' }), caseFile }))
    fireEvent.click(screen.getByRole('button', { name: '사건 기록 열기' }))
    expect(within(screen.getByRole('dialog')).queryByRole('region', { name: '사건 현장' })).toBeNull()
  })
})
