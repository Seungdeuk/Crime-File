import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { RoleCardDTO } from '../../api/types.ts'
import { makePhase, makePlayer, makeState } from '../../test/gameState.ts'
import { RoleCard } from './RoleCard.tsx'

const get = vi.fn()
vi.mock('../../api/client.ts', async (orig) => ({ ...(await orig<typeof import('../../api/client.ts')>()), get: (...a: unknown[]) => get(...a) }))

const role = (over: Partial<RoleCardDTO> = {}): RoleCardDTO => ({
  character: { id: 'c2', name: '김합성', age: 30, job: '교사', persona: '차분한 사람', publicBio: '' },
  relationToVictim: '동료',
  relations: [{ to: 'c1', text: '오랜 친구' }],
  whereabouts: '도서관에 있었다',
  knownFacts: ['사실 하나'],
  secrets: ['비밀 하나'],
  goal: '의심을 피한다',
  actingNotes: '',
  privateUpdates: [],
  ...over,
})

const openRole = async () => fireEvent.click(await screen.findByRole('button', { name: '역할 열기' }))
const section = (name: string) => fireEvent.click(screen.getByRole('tab', { name }))

describe('RoleCard', () => {
  beforeEach(() => get.mockReset())

  it('starts covered and shows nothing secret', async () => {
    get.mockResolvedValue(role())
    const { container } = render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    expect(await screen.findByText('역할 정보가 가려져 있습니다.')).toBeInTheDocument()
    expect(container.innerHTML).not.toContain('비밀 하나')
    expect(container.innerHTML).not.toContain('의심을 피한다')
    expect(screen.queryByRole('tablist')).toBeNull()
  })

  it('"역할 열기"/"가리기" 토글이고, 길게 누르기·체크박스는 없다', async () => {
    get.mockResolvedValue(role())
    render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    await openRole()
    expect(screen.getByText('의심을 피한다')).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).toBeNull()
    expect(screen.queryByRole('button', { name: /누르고/ })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '가리기' }))
    expect(screen.queryByText('의심을 피한다')).toBeNull()
  })

  it('섹션 탭 다섯 개로 나뉘고, 고른 구분의 내용만 DOM 에 있다', async () => {
    get.mockResolvedValue(role())
    render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    await openRole()
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['핵심', '관계', '비밀', '행적', '연기'])
    expect(screen.queryByText('비밀 하나')).toBeNull()
    section('비밀')
    expect(screen.getByText('비밀 하나')).toBeInTheDocument()
    expect(screen.queryByText('의심을 피한다')).toBeNull()
  })

  it('새 키가 없는 시나리오: 행적은 whereabouts, 원문은 전체 나열, 빈 비밀은 안내', async () => {
    get.mockResolvedValue(role({ secrets: [] }))
    render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    await openRole()
    expect(screen.queryByText('요약')).toBeNull()
    section('행적')
    expect(screen.getByText('도서관에 있었다')).toBeInTheDocument()
    expect(screen.getByText('사실 하나')).toBeInTheDocument()
    for (const t of ['들은 것', '추측', '모르는 것']) expect(screen.queryByText(t)).toBeNull()
    section('비밀')
    expect(screen.getByText('따로 표시된 비밀이 없습니다. 연기 카드에서 원문을 확인하세요.')).toBeInTheDocument()
    section('연기')
    const summary = screen.getByText('역할 대본 원문')
    fireEvent.click(summary)
    const original = within(summary.parentElement!)
    for (const t of ['차분한 사람', '도서관에 있었다', '사실 하나', '의심을 피한다']) expect(await original.findByText(t)).toBeInTheDocument()
  })

  it('가린 뒤 다시 열면 직전의 비밀 탭이 아니라 핵심부터 보인다', async () => {
    get.mockResolvedValue(role())
    render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    await openRole()
    section('비밀')
    fireEvent.click(screen.getByRole('button', { name: '가리기' }))
    await openRole()
    expect(screen.getByRole('tab', { name: '핵심' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.queryByText('비밀 하나')).toBeNull()
  })

  it('구조화된 역할은 빈 칸도 행적 탭의 제목이 같아, 화면 모양으로 역할이 갈리지 않는다', async () => {
    const headings = async (over: Partial<RoleCardDTO>) => {
      get.mockResolvedValue(role({ timeline: [{ time: '21:00', text: '한 일' }], ...over }))
      const { container } = render(<RoleCard code="ABCD" token="t" state={makeState()} />)
      await openRole()
      section('행적')
      const out = Array.from(container.querySelectorAll('h4'), (h) => h.textContent)
      cleanup()
      return out
    }
    const full = await headings({ heard: ['말'], guesses: ['짐작'], unknowns: ['모름'] })
    expect(await headings({ knownFacts: [] })).toEqual(full)
    expect(full).toEqual(expect.arrayContaining(['직접 아는 것', '들은 것', '추측', '모르는 것']))
  })

  it('새 키가 있으면 요약·타임라인·들은 것·추측·모르는 것·원문을 보여 준다', async () => {
    get.mockResolvedValue(
      role({
        summary: ['요약 하나'],
        timeline: [{ time: '저녁 8시쯤', place: '복도', text: '첫 줄\n둘째 줄' }, { time: '21:00', text: '그다음' }],
        heard: ['들은 말'],
        guesses: ['짐작 하나'],
        unknowns: ['모르는 일'],
        fullScript: ['원문 첫 문단\n원문 다음 문단'],
      }),
    )
    const { container } = render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    await openRole()
    expect(screen.getByText('요약 하나')).toBeInTheDocument()
    section('행적')
    expect(container.querySelectorAll('.gm-timeline > li')).toHaveLength(2)
    expect(screen.getByText('저녁 8시쯤')).toBeInTheDocument()
    expect(screen.getByText('복도')).toBeInTheDocument()
    // 줄바꿈 단위로 문단이 나뉜다
    expect(screen.getByText('첫 줄').tagName).toBe('P')
    expect(screen.getByText('둘째 줄').tagName).toBe('P')
    expect(screen.queryByText('도서관에 있었다')).toBeNull()
    for (const t of ['직접 아는 것', '들은 말', '짐작 하나', '모르는 일']) expect(screen.getByText(t)).toBeInTheDocument()
    section('연기')
    expect(screen.queryByText('원문 첫 문단')).toBeNull()
    fireEvent.click(screen.getByText('역할 대본 원문'))
    expect(await screen.findByText('원문 첫 문단')).toBeInTheDocument()
    expect(screen.getByText('원문 다음 문단')).toBeInTheDocument()
    expect(screen.queryByText('요약 하나')).toBeNull()
  })

  it('관계: 공개/나만 봄을 표시하고 다른 인물의 공개 관계를 보여 준다', async () => {
    get.mockResolvedValue(role({ relations: [{ to: 'c1', text: '오랜 친구', public: true }, { to: 'c3', text: '빚이 있다', public: false }] }))
    const players = [makePlayer(1, { publicRelations: [{ to: 'c3', text: '직장 선후배' }] }), makePlayer(2), makePlayer(3)]
    render(<RoleCard code="ABCD" token="t" state={makeState({ players })} />)
    await openRole()
    section('관계')
    expect(screen.getByText('오랜 친구').closest('li')).toHaveTextContent('공개')
    expect(screen.getByText('빚이 있다').closest('li')).toHaveTextContent('나만 봄')
    expect(screen.getByText('참가자1(인물1) → 참가자3(인물3)')).toBeInTheDocument()
    expect(screen.getByText('직장 선후배')).toBeInTheDocument()
  })

  it('말하기 지침은 범인과 무고한 사람이 같은 위치·같은 모양이고 글만 다르다', async () => {
    const shape = async (over: Partial<RoleCardDTO>) => {
      get.mockResolvedValue(role({ actingNotes: '말투 안내', answerGuide: '대답 안내', ...over }))
      const { container } = render(<RoleCard code="ABCD" token="t" state={makeState()} />)
      await openRole()
      section('연기')
      const guide = screen.getByRole('region', { name: '말하기 지침' })
      const doc = container.querySelector('.gm-script') as HTMLElement
      const out = {
        position: [...doc.children].indexOf(guide),
        siblings: doc.children.length,
        cls: guide.className,
        lead: guide.querySelector('strong')!.textContent,
        paragraphs: [...guide.querySelectorAll('li')].map((item) => item.textContent),
      }
      expect(container.textContent).not.toMatch(/범인 전용|범인 지침/)
      cleanup()
      return out
    }
    const innocent = await shape({})
    const culprit = await shape({ culpritBrief: '들키지 말 것' })
    expect(culprit.position).toBe(innocent.position)
    expect(culprit.siblings).toBe(innocent.siblings)
    expect(culprit.cls).toBe(innocent.cls)
    expect(innocent.lead).toBe('당신은 범인이 아닙니다. 질문받으면 아는 사실대로 답하세요.')
    expect(culprit.lead).toBe('당신은 범인입니다. 거짓말할 수 있습니다.')
    expect(innocent.paragraphs).toEqual(['말투 안내', '대답 안내'])
    expect(culprit.paragraphs).toEqual(['말투 안내', '대답 안내', '들키지 말 것'])
  })

  it('announces newly arrived private updates after a refetch', async () => {
    get.mockResolvedValueOnce(role())
    const state0 = makeState()
    const { rerender } = render(<RoleCard code="ABCD" token="t" state={state0} />)
    await screen.findByText('역할 정보가 가려져 있습니다.')
    get.mockResolvedValueOnce(role({ privateUpdates: [{ id: 'u1', title: '새 단서', body: '본문' }] }))
    rerender(<RoleCard code="ABCD" token="t" state={makeState({ phase: makePhase({ roundIndex: 1 }) })} />)
    expect(await screen.findByText(/새 개인 정보 1건이 도착했습니다/)).toBeInTheDocument()
    // 아직 가려져 있으므로 내용은 보이지 않는다
    expect(screen.queryByText('새 단서')).not.toBeInTheDocument()
    await openRole()
    await waitFor(() => expect(screen.queryByText(/새 개인 정보/)).not.toBeInTheDocument())
    expect(within(screen.getByRole('tabpanel', { name: '핵심 정보' })).getByText('새 단서')).toBeInTheDocument()
  })
})

describe('개인 카드 넘기기', () => {
  beforeEach(() => {
    get.mockReset().mockResolvedValue(role())
    sessionStorage.clear()
  })

  it('가로로만 넘기고 맨 끝과 첫 장에서 멈춘다. 서버 호출은 첫 조회뿐이다', async () => {
    render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    await openRole()
    const swipe = (dx: number, dy: number) => {
      const page = screen.getByRole('tabpanel')
      fireEvent.touchStart(page, { touches: [{ clientX: 180, clientY: 200 }] })
      fireEvent.touchEnd(page, { touches: [], changedTouches: [{ clientX: 180 + dx, clientY: 200 + dy }] })
    }
    swipe(90, 0)
    swipe(-80, 120)
    swipe(-16, 1)
    expect(screen.getByText('핵심 · 1 / 5')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '이전 카드' })).toBeDisabled()
    swipe(-80, 6)
    expect(screen.getByRole('group', { name: '내 관계도' })).toBeInTheDocument()
    swipe(85, 6)
    fireEvent.click(screen.getByRole('button', { name: '다음 카드' }))
    expect(screen.getByText('관계 · 2 / 5')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '이전 카드' }))
    fireEvent.keyDown(screen.getByRole('tab', { name: '핵심' }), { key: 'End' })
    swipe(-120, 0)
    expect(screen.getByRole('tab', { name: '연기' })).toHaveFocus()
    expect(screen.getByRole('button', { name: '다음 카드' })).toBeDisabled()
    expect(screen.getByText('연기 · 5 / 5')).toBeInTheDocument()
    expect(screen.getByText(/저는 김합성입니다/)).toHaveTextContent('교사')
    expect(screen.getByText(/인물1 씨/)).toBeInTheDocument()
    expect(screen.queryByText('비밀 하나')).toBeNull()
    expect(get).toHaveBeenCalledExactlyOnceWith('/rooms/ABCD/me/role', 't')
  })

  it('새로고침 뒤에도 먼저 가리고, 직접 이어 읽기를 눌러야 같은 사람의 직전 장이 복원된다', async () => {
    const props = { code: 'ABCD', token: 'original', state: makeState() }
    const first = render(<RoleCard {...props} />)
    await openRole()
    section('비밀')
    expect(Object.values(sessionStorage)).toEqual(['2'])
    expect(Object.keys(sessionStorage).join()).not.toContain('original')
    first.unmount()
    const view = render(<RoleCard {...props} />)
    const resume = await screen.findByRole('button', { name: '이어 읽기' })
    expect(screen.queryByText('비밀 하나')).toBeNull()
    fireEvent.click(resume)
    expect(screen.getByText('비밀 하나')).toBeInTheDocument()
    view.rerender(<RoleCard {...props} token="new" state={makeState({ you: { ...props.state.you, playerId: 'p3' } })} />)
    await screen.findByRole('button', { name: '역할 열기' })
    expect(screen.queryByText('비밀 하나')).toBeNull()
    expect(screen.queryByRole('button', { name: '이어 읽기' })).toBeNull()
  })

  it('연기 지시문의 줄바꿈과 문장 경계를 구분하고 역할을 다 읽고 닫아도 열람 번호 외의 내용은 저장하지 않는다', async () => {
    const before = JSON.stringify(localStorage)
    get.mockResolvedValue(role({
      actingNotes: '연기 연습. 시간은 13:00.\n답변 연습.',
      culpritBrief: '합성 전용 비공개 문장',
      fullScript: ['합성 대본 원문'],
    }))
    render(<RoleCard code="ABCD" token="opaque-session" state={makeState()} />)
    await openRole()
    for (const title of ['관계', '비밀', '행적', '연기']) section(title)
    const scope = within(screen.getByRole('region', { name: '말하기 지침' }))
    expect(scope.getAllByRole('listitem').map((entry) => entry.textContent)).toEqual([
      '연기 연습.', '시간은 13:00.', '답변 연습.', '합성 전용 비공개 문장',
    ])
    fireEvent.click(screen.getByText('역할 대본 원문'))
    await screen.findByText('합성 대본 원문')
    fireEvent.click(screen.getByRole('button', { name: '가리기' }))
    expect(document.body.innerHTML).not.toContain('합성 전용 비공개 문장')
    expect(document.body.innerHTML).not.toContain('합성 대본 원문')
    expect(JSON.stringify(localStorage)).toBe(before)
    expect({ ...sessionStorage }).toEqual({ 'crimefile:role-page:ABCD:p2': '4' })
  })
})

describe('RoleCard: 자동으로 다시 가리기', () => {
  beforeEach(() => get.mockReset())

  async function opened() {
    await openRole()
    section('비밀')
    expect(screen.getByText('비밀 하나')).toBeInTheDocument()
  }

  it('다른 탭으로 가면(active=false) 다시 가린다', async () => {
    get.mockResolvedValue(role())
    const state = makeState()
    const ui = render(<RoleCard code="ABCD" token="t" state={state} active />)
    await opened()
    ui.rerender(<RoleCard code="ABCD" token="t" state={state} active={false} />)
    ui.rerender(<RoleCard code="ABCD" token="t" state={state} active />)
    expect(screen.queryByText('비밀 하나')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '역할 열기' })).toBeInTheDocument()
  })

  it('화면이 가려지면(visibilitychange hidden) 다시 가린다', async () => {
    get.mockResolvedValue(role())
    render(<RoleCard code="ABCD" token="t" state={makeState()} />)
    await opened()
    const desc = Object.getOwnPropertyDescriptor(Document.prototype, 'visibilityState')
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' })
    try {
      act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    } finally {
      delete (document as unknown as Record<string, unknown>).visibilityState
      if (desc) Object.defineProperty(Document.prototype, 'visibilityState', desc)
    }
    expect(screen.queryByText('비밀 하나')).not.toBeInTheDocument()
  })

  it('라운드가 바뀌면 다시 가린다', async () => {
    get.mockResolvedValue(role())
    const ui = render(<RoleCard code="ABCD" token="t" state={makeState({ phase: makePhase({ roundIndex: 0 }) })} />)
    await opened()
    ui.rerender(<RoleCard code="ABCD" token="t" state={makeState({ phase: makePhase({ roundIndex: 1, roundId: 'r1' }) })} />)
    expect(screen.queryByText('비밀 하나')).not.toBeInTheDocument()
  })
})
