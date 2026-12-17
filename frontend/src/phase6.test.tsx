import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { CaseFileDTO, EvidenceRecordItemDTO, StateDTO, TruthDTO } from './api/types.ts'
import { Started } from './screens/Started.tsx'
import { TruthPanel } from './screens/game/TruthPanel.tsx'
import { makePhase, makeState } from './test/gameState.ts'

/** Phase 6 계약 (조사 roundIndex·stale_round, 사건 기록, 종료 후 공개). 모든 값은 합성이다. */

interface Call {
  url: string
  body: Record<string, unknown> | null
}
let calls: Call[] = []
type Reply = { status: number; body: unknown } | 'network'
let investigateReplies: Reply[] = []

beforeEach(() => {
  calls = []
  investigateReplies = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: { body?: string }) => {
      calls.push({ url, body: init?.body ? JSON.parse(init.body) : null })
      if (url.includes('/assets/')) {
        return { ok: true, status: 200, headers: { get: (): string | null => 'image/png' }, blob: async () => new Blob(['x'], { type: 'image/png' }) }
      }
      const reply: Reply = url.endsWith('/investigate') ? (investigateReplies.shift() ?? { status: 200, body: {} }) : { status: 200, body: {} }
      if (reply === 'network') throw new TypeError('network')
      return { ok: reply.status < 400, status: reply.status, headers: { get: (): string | null => null }, json: async () => reply.body }
    }),
  )
  URL.createObjectURL = vi.fn(() => 'blob:mock')
  URL.revokeObjectURL = vi.fn()
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
})
afterEach(() => vi.unstubAllGlobals())

const posts = () => calls.filter((c) => c.url.endsWith('/investigate'))
const assets = () => calls.filter((c) => c.url.includes('/assets/'))

function mount(state: StateDTO) {
  const props = { code: 'ABCD', token: 't', onState: vi.fn(), refresh: vi.fn(), clockOffset: 0 }
  const u = render(<Started {...props} state={state} />)
  return { ...u, props, again: (s: StateDTO) => u.rerender(<Started {...props} state={s} />) }
}

const investigating = (roundIndex: number, over: Partial<StateDTO> = {}): StateDTO =>
  makeState({
    phase: makePhase({ type: 'investigation', roundId: `r${roundIndex}`, roundIndex, title: '현장 조사' }),
    investigation: {
      mode: 'location',
      chargesTotal: 2,
      chargesLeft: 2,
      locations: [{ id: 'loc-a', name: '서재', description: '방', visited: false }],
    },
    ...over,
  })

function confirmInvestigate() {
  fireEvent.click(screen.getByRole('button', { name: '이 장소 조사하기' }))
  fireEvent.click(screen.getByRole('button', { name: '조사 확정' }))
}

describe('조사 요청의 roundIndex', () => {
  it('누른 시점의 라운드를 보낸다 (확인 창이 열린 사이 라운드가 바뀌어도)', async () => {
    const u = mount(investigating(2))
    fireEvent.click(screen.getByRole('button', { name: '이 장소 조사하기' }))
    u.again(investigating(4))
    fireEvent.click(screen.getByRole('button', { name: '조사 확정' }))
    await waitFor(() => expect(posts()).toHaveLength(1))
    expect(posts()[0].body).toMatchObject({ roundIndex: 2, locationId: 'loc-a' })
  })

  it('네트워크 재시도는 같은 requestId·본문을 다시 보낸다', async () => {
    investigateReplies = ['network', { status: 200, body: { duplicate: true } }]
    mount(investigating(3))
    confirmInvestigate()
    await waitFor(() => expect(posts()).toHaveLength(2), { timeout: 3000 })
    expect(posts()[1].body).toEqual(posts()[0].body)
    expect(posts()[0].body).toHaveProperty('requestId')
    expect(await screen.findByText(/조사 결과가 내 증거함에 반영/)).toBeInTheDocument()
  })

  it('stale_round: 상태를 새로 받고, 다음 단계 화면으로 바뀐 뒤에도 안내가 남는다', async () => {
    investigateReplies = [{ status: 409, body: { error: { code: 'stale_round', message: '이미 다음 단계로 넘어갔습니다.' } } }]
    const u = mount(investigating(1))
    confirmInvestigate()
    await waitFor(() => expect(screen.getByText(/이미 다음 단계로 넘어갔습니다/)).toBeInTheDocument())
    expect(u.props.refresh).toHaveBeenCalled()
    expect(screen.queryByText(/조사 결과가 내 증거함에 반영/)).toBeNull()
    expect(screen.getAllByText(/이미 다음 단계로 넘어갔습니다/)).toHaveLength(1) // 패널 안에 중복 표시하지 않는다
    u.again(makeState({ phase: makePhase({ type: 'discussion', roundId: 'r2', roundIndex: 2 }) }))
    expect(screen.getByText(/이미 다음 단계로 넘어갔습니다/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '확인' }))
    expect(screen.queryByText(/이미 다음 단계로 넘어갔습니다/)).toBeNull()
    expect(posts()).toHaveLength(1) // 409 는 다시 보내지 않는다
  })
})

const caseFile = (over: Partial<CaseFileDTO> = {}): CaseFileDTO => ({
  synopsis: '합성 개요',
  rules: ['합성 사건 규칙'],
  records: [{ title: '감식 제목', paragraphs: ['감식 문단'] }],
  rounds: [{ roundIndex: 0, title: '첫 라운드', mcText: '첫 멘트' }],
  ...over,
})
const openCase = () => fireEvent.click(screen.getByRole('button', { name: '사건 기록 열기' }))

describe('사건 기록', () => {
  it('caseFile 이 없으면 버튼도 시트도 없다', () => {
    mount(investigating(0))
    expect(screen.queryByRole('button', { name: /사건 기록/ })).toBeNull()
    expect(document.body.textContent).not.toContain('공통 규칙')
  })

  it('브리핑·감식·멘트·규칙을 보여 주고, 라운드가 바뀌어도 열린 채 갱신된다', () => {
    const u = mount(investigating(0, { caseFile: caseFile() }))
    openCase()
    const dialog = screen.getByRole('dialog', { name: '사건 기록' })
    for (const t of ['합성 개요', '감식 문단', '첫 멘트', '합성 사건 규칙', '범인은 한 명입니다.', '얻은 증거는 이후 라운드에도 볼 수 있습니다.'])
      expect(within(dialog).getByText(t)).toBeInTheDocument()
    expect(dialog).toHaveTextContent('이 사건의 규칙이 공통 규칙과 다르면 이 사건의 규칙을 따릅니다.')
    u.again(
      makeState({
        phase: makePhase({ type: 'discussion', roundId: 'r1', roundIndex: 1 }),
        caseFile: caseFile({ rounds: [...caseFile().rounds, { roundIndex: 1, title: '둘째 라운드', mcText: '둘째 멘트' }] }),
      }),
    )
    expect(within(screen.getByRole('dialog', { name: '사건 기록' })).getByText('둘째 멘트')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '사건 기록 닫기' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('시나리오 규칙이 없으면 공통 규칙만 보여 준다', () => {
    mount(investigating(0, { caseFile: caseFile({ rules: [], records: [] }) }))
    openCase()
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('공통 규칙')
    expect(dialog).not.toHaveTextContent('이 사건의 규칙')
    expect(dialog).toHaveTextContent('지금까지 공개된 감식·공통 정보가 없습니다.')
  })

  it('투표·일시정지·결과 화면에서도 열 수 있고 뒤로 가기로 닫힌다', async () => {
    const states: StateDTO[] = [
      makeState({ phase: makePhase({ type: 'vote' }), vote: { voteRound: 1, candidates: ['c1'], youVoted: false, votedCount: 0, total: 4 } }),
      makeState({ phase: makePhase({ type: 'discussion', paused: true }) }),
      makeState({ room: { code: 'ABCD', status: 'FINISHED', scenarioId: 's', scenarioTitle: '합성 사건', targetPlayers: 4 }, phase: null, result: { step: 5, final: true } }),
    ]
    for (const s of states) {
      const u = mount({ ...s, caseFile: caseFile() })
      openCase()
      expect(screen.getByRole('dialog', { name: '사건 기록' })).toBeInTheDocument()
      await act(() => new Promise((r) => setTimeout(r, 20)))
      act(() => window.history.back())
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      u.unmount()
      await act(() => new Promise((r) => setTimeout(r, 20)))
    }
  })
})

const baseTruth: TruthDTO = {
  motive: '동기문장',
  story: ['전말문장'],
  timeline: [{ time: '10:00', text: '타임라인문장' }],
  keyEvidence: [{ title: '핵심제목', explanation: '핵심해설' }],
  endings: [{ characterId: 'c1', text: '엔딩문장' }],
}
const item = (n: number, over: Partial<EvidenceRecordItemDTO> = {}): EvidenceRecordItemDTO => ({
  ref: `ref${n}`,
  title: `증거 ${n}번`,
  type: 'text',
  locationName: '서재',
  rounds: ['현장 조사'],
  status: 'shared',
  content: { paragraphs: [`본문${n}끝`] },
  links: [],
  ...over,
})
const fullTruth: TruthDTO = {
  ...baseTruth,
  characterSecrets: [{ characterId: 'c3', secrets: ['비밀문장'], relationships: ['관계문장'], motive: '속동기문장', notes: [] }],
  evidenceRecord: {
    total: 4,
    found: 2,
    autoRevealed: 1,
    missed: 1,
    items: [
      item(1, { category: 'decisive', meaning: '의미문장', explanation: '해설문장', links: ['ref4'] }),
      item(2, { status: 'unshared' }),
      item(3, { status: 'auto' }),
      item(4, { status: 'missed', type: 'image', content: { image: { url: '/api/rooms/ABCD/assets/evidence/x', alt: '합성 사진' } } }),
    ],
  },
}
const truthPanel = (truth: TruthDTO) => render(<TruthPanel token="t" state={makeState()} truth={truth} />)
const showAll = () => fireEvent.click(screen.getByRole('button', { name: '한 번에 모두 보기' }))
const headings = () => screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)
const toggle = (n: number) => screen.getByRole('button', { name: new RegExp(`증거 ${n}번.*`), expanded: false })

describe('결과 화면의 새 섹션', () => {
  it('서버가 보내지 않으면 기존 섹션만 있다', () => {
    truthPanel(baseTruth)
    showAll()
    expect(headings()).toEqual(['범행 동기와 사건 전말', '전체 타임라인', '증거별 해설 (복선 회수)', '캐릭터별 엔딩'])
  })

  it('순서대로 한 단계씩 열린다', () => {
    const { container } = truthPanel(fullTruth)
    expect(container.innerHTML).not.toContain('비밀문장')
    fireEvent.click(screen.getByRole('button', { name: '다음: 전체 타임라인' }))
    fireEvent.click(screen.getByRole('button', { name: '다음: 인물별 숨겨진 비밀' }))
    expect(container.textContent).toContain('속동기문장')
    expect(container.innerHTML).not.toContain('증거 1번')
    fireEvent.click(screen.getByRole('button', { name: '다음: 전체 증거 기록' }))
    expect(container.innerHTML).not.toContain('핵심해설')
    showAll()
    expect(headings()).toEqual([
      '범행 동기와 사건 전말',
      '전체 타임라인',
      '인물별 숨겨진 비밀',
      '전체 증거 기록',
      '증거별 해설 (복선 회수)',
      '캐릭터별 엔딩',
    ])
  })

  it('펼치기 전에는 내용이 DOM 에 없고 이미지를 요청하지 않는다', async () => {
    const { container } = truthPanel(fullTruth)
    showAll()
    await act(async () => {})
    for (const s of ['본문1끝', '의미문장', '해설문장', '합성 사진']) expect(container.innerHTML, s).not.toContain(s)
    expect(assets()).toHaveLength(0)
    fireEvent.click(toggle(1))
    expect(container.textContent).toContain('본문1끝')
    expect(container.textContent).toContain('의미문장')
    expect(container.textContent).toContain('결정적 증거')
    expect(container.innerHTML).not.toContain('본문2끝')
    expect(assets()).toHaveLength(0)
    fireEvent.click(toggle(4))
    await waitFor(() => expect(assets()).toHaveLength(1))
    expect(container.innerHTML).not.toMatch(/ref[1-4]/)
  })

  it('개수를 보여 주고 상태별로 거르며, 연결된 증거로 가면 거르기가 풀리고 펼쳐진다', () => {
    const { container } = truthPanel(fullTruth)
    showAll()
    const counts = container.querySelector('.rec-counts') as HTMLElement
    expect(counts.textContent).toBe('총4개발견2개자동 공개1개미발견1개')
    fireEvent.click(screen.getByRole('radio', { name: /발견·미공유/ }))
    const list = () => screen.getByRole('list', { name: '전체 증거 목록' })
    expect(within(list()).getAllByRole('listitem')).toHaveLength(1)
    expect(list()).toHaveTextContent('증거 2번')
    fireEvent.click(screen.getByRole('radio', { name: /공용 공개/ }))
    fireEvent.click(toggle(1))
    fireEvent.click(screen.getByRole('button', { name: '4. 증거 4번' }))
    expect(screen.getByRole('radio', { name: /전체/ })).toBeChecked()
    expect(screen.getByRole('button', { name: /^증거 4번/, expanded: true })).toHaveFocus()
  })

  it('증거가 40개를 넘어도 모두 접힌 목록으로 보여 준다', () => {
    const items = Array.from({ length: 45 }, (_, i) => item(i + 1, { status: 'missed' }))
    const { container } = truthPanel({ ...baseTruth, evidenceRecord: { total: 45, found: 0, autoRevealed: 0, missed: 45, items } })
    showAll()
    expect(within(screen.getByRole('list', { name: '전체 증거 목록' })).getAllByRole('button', { expanded: false })).toHaveLength(45)
    expect(container.innerHTML).not.toContain('본문1끝')
    fireEvent.click(screen.getByRole('radio', { name: /공용 공개/ }))
    expect(screen.getByText('조건에 맞는 증거가 없습니다.')).toBeInTheDocument()
  })
})
