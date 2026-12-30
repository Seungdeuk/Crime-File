import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { RoleCardDTO, StateDTO } from '../api/types.ts'
import { makePhase, makeState } from '../test/gameState.ts'
import { ROUND_INTRO_MS } from './game/RoundIntro.tsx'
import { Started } from './Started.tsx'

const role = vi.hoisted((): RoleCardDTO => ({
  character: { id: 'c2', name: '김합성', age: 30, job: '교사', persona: '차분', publicBio: '' },
  relationToVictim: '동료',
  relations: [],
  whereabouts: '집',
  knownFacts: [],
  secrets: ['비밀 하나'],
  goal: '목표',
  actingNotes: '',
  privateUpdates: [],
}))
vi.mock('../api/client.ts', async (orig) => ({
  ...(await orig<typeof import('../api/client.ts')>()),
  get: vi.fn().mockResolvedValue(role),
  post: vi.fn().mockResolvedValue({ state: null }),
}))
vi.mock('../components/EvidenceBoard.tsx', () => ({ default: () => <div>증거함 내용</div> }))
vi.mock('./game/InvestigationPanel.tsx', () => ({ InvestigationPanel: () => <div>조사 패널</div> }))
vi.mock('./game/VotePanel.tsx', () => ({ VotePanel: () => <div>투표 패널</div> }))
vi.mock('./game/ResultPanel.tsx', () => ({ ResultPanel: () => <div>결과 패널</div> }))
vi.mock('./game/TruthPanel.tsx', () => ({ TruthPanel: () => <div>전말</div> }))

function renderStarted(state: StateDTO, extra: { connStatus?: 'connecting' | 'connected' | 'reconnecting' | 'polling'; clockOffset?: number } = {}) {
  const props = { code: 'ABCD', token: 't', onState: vi.fn(), refresh: vi.fn(), clockOffset: 0, ...extra }
  const utils = render(<Started {...props} state={state} />)
  return { ...utils, props, again: (s: StateDTO) => utils.rerender(<Started {...props} state={s} />) }
}

describe('Started', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('no network')))
    window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
  })
  afterEach(() => vi.unstubAllGlobals())

  it('MC 본문에서 현재 방의 공개 인물과 피해자만 강조한다', () => {
    const phase = makePhase({ type: 'briefing', mcText: '한유진은 윤지호와 참가자1을 만났다.' })
    const state = makeState({ phase, victim: { name: '윤지호' } })
    state.players[0].publicName = '한유진'
    const { container, again } = renderStarted(state)
    const marks = () => Array.from(container.querySelectorAll('.gm-mc__text mark'), (e) => e.textContent)
    expect(marks()).toEqual(['한유진', '윤지호'])
    again(makeState({ phase }))
    expect(marks()).toEqual([])
  })

  it.each([
    ['briefing', '진행자 안내'],
    ['introduction', '등장인물'],
    ['investigation', '조사 패널'],
    ['discussion', '자유 토론'],
    ['midgame', '사건이 전개됩니다'],
    ['final_defense', '발언 순서와 시간은 앱이 정하지 않습니다'],
    ['vote', '투표 패널'],
  ])('screen for %s round', (type, text) => {
    renderStarted(makeState({ phase: makePhase({ type, ...(type === 'discussion' ? { title: '자유 토론' } : {}) }) }))
    expect(screen.getAllByText(new RegExp(text)).length).toBeGreaterThan(0)
  })

  it('investigation shows consent only in the stage action and keeps timer, charges and connection in the status bar', () => {
    const state = makeState({
      phase: makePhase({ type: 'investigation', title: '현장 조사', advanceMode: 'all_ready' }),
      roundReady: { you: false, count: 2, total: 4, members: [] },
      investigation: { mode: 'location', chargesTotal: 3, chargesLeft: 2, locations: [] },
    })
    renderStarted(state, { connStatus: 'polling' })
    const bar = screen.getByRole('region', { name: '진행 상태' })
    expect(bar).toHaveTextContent('현장 조사')
    expect(screen.getByRole('group', { name: '단계 진행' })).toHaveTextContent('동의 2/4명')
    expect(bar).not.toHaveTextContent('동의 2/4명')
    expect(bar).toHaveTextContent('조사 기회 2회')
    expect(bar).toHaveTextContent('주기적 갱신 중')
    expect(screen.getByLabelText(/남은 시간 \d+:\d\d/)).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: '라운드 남은 시간' })).toBeInTheDocument()
  })

  it('역할 숙지 하단에는 집계와 본인 동작만 표시하고 다른 탭에서는 숨긴다', async () => {
    const phase = makePhase({ type: 'role_read', advanceMode: 'all_ready' })
    const roundReady = { you: false, count: 2, total: 4, members: [] }
    const { again } = renderStarted(makeState({ phase, roundReady }))
    const group = () => screen.queryByRole('group', { name: '단계 진행' })
    expect(group()).toHaveTextContent('동의 2/4명내 역할 먼저 열기')
    expect(screen.queryByRole('button', { name: '역할 확인 완료' })).toBeNull()
    await screen.findByRole('button', { name: '역할 열기' })
    fireEvent.click(screen.getByRole('button', { name: '내 역할 먼저 열기' }))
    expect(screen.getByRole('tab', { name: '핵심' })).toBeInTheDocument()
    expect(group()).toHaveTextContent('동의 2/4명역할 확인 완료')
    expect(screen.queryByLabelText('참가자별 동의 상태')).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: '인물' }))
    expect(group()).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: '진행' }))
    again(makeState({ phase, roundReady: { ...roundReady, you: true, count: 3 } }))
    expect(group()).toHaveTextContent('동의 3/4명동의 취소')
    expect(screen.getByRole('button', { name: '동의 취소' })).toBeEnabled()
  })

  it('중지와 동의 상태 수신 전에는 이유와 함께 막고 자동 진행이면 하단 조작을 없앤다', () => {
    const phase = makePhase({ type: 'briefing', advanceMode: 'all_ready' })
    const { again } = renderStarted(makeState({ phase, roundReady: null }))
    const action = () => screen.getByRole('button', { name: '브리핑 건너뛰기' })
    expect(action()).toBeDisabled()
    expect(screen.getByRole('group', { name: '단계 진행' })).toHaveTextContent('동의 정보 확인 중')
    again(makeState({ phase: { ...phase, paused: true }, roundReady: { you: false, count: 0, total: 4, members: [] } }))
    expect(action()).toBeDisabled()
    expect(screen.getByRole('group', { name: '단계 진행' })).toHaveTextContent('일시정지')
    again(makeState({ phase: makePhase({ type: 'briefing' }) }))
    expect(screen.queryByRole('group', { name: '단계 진행' })).toBeNull()
  })

  it('flags an almost expired timer with text as well as colour', () => {
    renderStarted(makeState({ phase: makePhase({ endsAt: Date.now() + 10_000 }) }))
    expect(screen.getByText('곧 끝나요')).toBeInTheDocument()
  })

  it('shows paused banner and stops the clock', () => {
    renderStarted(makeState({ phase: makePhase({ paused: true, pausedRemainingMs: 45_000 }) }))
    expect(screen.getByRole('alert')).toHaveTextContent('일시정지 중')
    expect(screen.getByText('정지됨')).toBeInTheDocument()
    expect(screen.getByLabelText('남은 시간 0:45')).toBeInTheDocument()
  })

  it('shows the reconnecting state in the status bar', () => {
    renderStarted(makeState(), { connStatus: 'reconnecting' })
    expect(screen.getByRole('region', { name: '진행 상태' })).toHaveTextContent('재연결 중')
  })

  it('announces a round change in a live region, but not on first render', () => {
    const { again } = renderStarted(makeState({ phase: makePhase({ roundId: 'r0', title: '첫 라운드' }) }))
    const live = screen.getAllByRole('status').find((el) => el.classList.contains('gm-intro-live'))!
    expect(live).toHaveAttribute('aria-live', 'polite')
    expect(live).toBeEmptyDOMElement()
    again(makeState({ phase: makePhase({ roundId: 'r1', type: 'briefing', title: '사건 브리핑 시간', mcText: '사건을 설명합니다' }) }))
    expect(live).toHaveTextContent('사건 브리핑 시간')
    // MC 텍스트는 McCard 가 보여 주므로 전환 안내에서는 반복하지 않는다
    expect(live).not.toHaveTextContent('사건을 설명합니다')
    fireEvent.click(screen.getByRole('button', { name: '라운드 안내 닫기' }))
    expect(live).toBeEmptyDOMElement()
  })

  it('round intro disappears by itself', () => {
    vi.useFakeTimers()
    try {
      const { again } = renderStarted(makeState({ phase: makePhase({ roundId: 'r0' }) }))
      again(makeState({ phase: makePhase({ roundId: 'r1', title: '다음' }) }))
      expect(screen.getByRole('button', { name: '라운드 안내 닫기' })).toBeInTheDocument()
      act(() => {
        vi.advanceTimersByTime(ROUND_INTRO_MS + 100)
      })
      expect(screen.queryByRole('button', { name: '라운드 안내 닫기' })).not.toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('keeps the role card state after switching tabs', async () => {
    renderStarted(makeState({ phase: makePhase({ type: 'discussion' }) }))
    fireEvent.click(screen.getByRole('tab', { name: '내 역할' }))
    fireEvent.click(await screen.findByRole('button', { name: '역할 열기' }))
    fireEvent.click(screen.getByRole('tab', { name: '비밀' }))
    expect(screen.getByText('비밀 하나')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: '진행' }))
    expect(document.querySelector('[role="tabpanel"][aria-label="내 역할"]')).toHaveAttribute('hidden')
    // 탭을 떠나면 다시 가려진다 (어깨너머 노출 방지)
    fireEvent.click(screen.getByRole('tab', { name: '내 역할' }))
    expect(screen.queryByText('비밀 하나')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '역할 열기' })).toBeInTheDocument()
  })

  it('tabs support arrow keys and expose selection', () => {
    renderStarted(makeState({ phase: makePhase({ type: 'discussion' }) }))
    const tabs = screen.getByRole('tablist', { name: '게임 화면 전환' })
    fireEvent.keyDown(screen.getByRole('tab', { name: '진행' }), { key: 'ArrowRight' })
    expect(tabs.querySelector('[aria-selected="true"]')).toHaveTextContent('증거함')
  })

  it('discussion shortcut opens the evidence board', () => {
    renderStarted(makeState({ phase: makePhase({ type: 'discussion' }) }))
    fireEvent.click(screen.getByRole('button', { name: '증거함 열기' }))
    expect(screen.getByText('증거함 내용')).toBeVisible()
  })

  it('배치도 데이터가 있어도 상단과 대화상자에 노출하지 않는다', () => {
    const { unmount } = renderStarted(makeState())
    expect(screen.queryByRole('button', { name: '현장 배치도 열기' })).not.toBeInTheDocument()
    unmount()
    renderStarted(makeState({ images: { siteMap: { url: '/api/x/map', alt: '배치도' } } }))
    expect(screen.queryByRole('button', { name: /배치도|평면도/ })).toBeNull()
    expect(screen.queryByRole('dialog', { name: '현장 배치도' })).toBeNull()
    expect(screen.queryByAltText('배치도')).toBeNull()
  })

  it('host pause button is hidden for non-hosts', () => {
    renderStarted(makeState())
    expect(screen.queryByRole('button', { name: /일시정지/ })).not.toBeInTheDocument()
  })

  it('역할 확인 라운드에서는 역할 카드를 진행 탭에서만 마운트한다 (조회·이미지 중복 방지)', async () => {
    const { get } = await import('../api/client.ts')
    vi.mocked(get).mockClear()
    renderStarted(makeState({ phase: makePhase({ type: 'role_read' }) }))
    await screen.findByRole('button', { name: '역할 열기' })
    fireEvent.click(screen.getByRole('tab', { name: '내 역할' }))
    expect(screen.getByText(/진행.+탭에서 확인하고 있습니다/)).toBeInTheDocument()
    // 안내 카드의 이동 버튼("역할 카드 보기")과 별개로, 역할 열기 버튼은 하나뿐이다
    expect(screen.getAllByRole('button', { name: '역할 열기', hidden: true })).toHaveLength(1)
    expect(vi.mocked(get).mock.calls.filter((c) => String(c[0]).endsWith('/me/role'))).toHaveLength(1)
  })

  it('자기소개에서는 내 공개 정보만 먼저 보이고 전체 인물은 접혀 있다', () => {
    const state = makeState({ phase: makePhase({ type: 'introduction' }) })
    const self = state.players.find(p => p.playerId === state.you.playerId)!
    self.publicName = '유진'
    self.publicBio = '공개 소개 문구'
    renderStarted(state)
    const script = screen.getByRole('region', { name: '내 소개 대사' })
    expect(script).toHaveTextContent('저는 유진입니다.')
    expect(script).toHaveTextContent('공개 소개 문구')
    expect(script).not.toHaveTextContent('비밀 하나')
    const details = screen.getByText('등장인물과 관계 보기').closest('details')
    expect(details).not.toHaveAttribute('open')
    fireEvent.click(screen.getByText('등장인물과 관계 보기'))
    expect(details).toHaveAttribute('open')
  })

  it('인물 소개 라운드에서는 등장인물을 진행 탭에서만 보여 주고, 다른 라운드에서는 인물 탭에서 본다', () => {
    const { again } = renderStarted(makeState({ phase: makePhase({ type: 'introduction' }) }))
    fireEvent.click(screen.getByRole('tab', { name: '인물' }))
    expect(screen.getAllByRole('heading', { name: '등장인물', hidden: true })).toHaveLength(1)
    expect(screen.getByText(/진행.+탭에서 확인하고 있습니다/)).toBeInTheDocument()
    again(makeState({ phase: makePhase({ type: 'discussion', roundId: 'r2', roundIndex: 2 }) }))
    expect(screen.getAllByRole('heading', { name: '등장인물', hidden: true })).toHaveLength(1)
    expect(screen.queryByText(/진행.+탭에서 확인하고 있습니다/)).not.toBeInTheDocument()
  })

  it('접속 복구 코드 카드는 모든 탭 아래가 아니라 내 역할 탭에만 있다', async () => {
    renderStarted(makeState({ phase: makePhase({ type: 'discussion' }) }))
    expect(screen.queryByRole('heading', { name: '접속 복구 코드' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: '내 역할' }))
    const heading = screen.getByRole('heading', { name: '접속 복구 코드' })
    expect(heading.closest('[role="tabpanel"]')).toHaveAttribute('aria-label', '내 역할')
  })

  it('탭 이름이 짧다 (큰 글자에서도 잘리지 않게)', () => {
    renderStarted(makeState({ phase: makePhase({ type: 'discussion' }) }))
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['진행', '증거함', '내 역할', '인물'])
  })

  it('메모 같은 입력칸에 포커스가 있는 동안 고정 헤더를 줄이고(compact) 벗어나면 되돌린다', () => {
    renderStarted(makeState({ phase: makePhase({ type: 'discussion' }) }))
    const head = document.querySelector('.gm-head')!
    const box = document.createElement('textarea')
    document.body.appendChild(box)
    expect(head).not.toHaveClass('gm-head--compact')
    act(() => { box.focus() })
    expect(head).toHaveClass('gm-head--compact')
    act(() => { box.blur() })
    expect(head).not.toHaveClass('gm-head--compact')
    box.remove()
  })

  it('연결이 정상이면 상태 바의 칩 하나만 보이고, 도움말 버튼은 48px 클래스(sm)로 상단 줄에 있다', () => {
    renderStarted(makeState({ phase: makePhase({ type: 'discussion' }), images: { siteMap: { url: '/api/x', alt: null } } as StateDTO['images'] }))
    expect(screen.getAllByText('연결됨')).toHaveLength(1)
    const btn = screen.getByRole('button', { name: '도움말 열기' })
    expect(screen.queryByRole('button', { name: /배치도|평면도/ })).toBeNull()
    expect(btn.closest('.gm-status__top')).not.toBeNull()
    expect(btn.closest('.gm-status__chips')).toBeNull()
  })

  it('연결 확인 중에는 끊김이 아닌 중립 문구', () => {
    renderStarted(makeState(), { connStatus: 'connecting' })
    expect(screen.getByRole('region', { name: '진행 상태' })).toHaveTextContent('연결 확인 중')
  })

  it('라운드 전환 안내를 탭하면 닫힌다', () => {
    const { again } = renderStarted(makeState({ phase: makePhase({ roundId: 'r0' }) }))
    again(makeState({ phase: makePhase({ roundId: 'r1', title: '다음 라운드' }) }))
    const live = screen.getAllByRole('status').find((el) => el.classList.contains('gm-intro-live'))!
    expect(live).toHaveTextContent('다음 라운드')
    fireEvent.click(live.querySelector('.gm-intro')!)
    expect(live).toBeEmptyDOMElement()
  })
})
