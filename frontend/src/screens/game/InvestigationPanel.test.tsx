import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EvidenceCardDTO, InvestigationDTO, StateDTO } from '../../api/types.ts'
import { mockImageFetch } from '../../test/imageMocks.ts'
import { makePhase, makeState } from '../../test/gameState.ts'
import { InvestigationPanel } from './InvestigationPanel.tsx'

const post = vi.hoisted(() => vi.fn())
vi.mock('../../api/client.ts', async (orig) => ({
  ...(await orig<typeof import('../../api/client.ts')>()),
  post,
  get: vi.fn().mockResolvedValue({}),
}))

function card(over: Partial<EvidenceCardDTO> = {}): EvidenceCardDTO {
  return {
    ref: 'ev-ref-1',
    title: '찢어진 영수증',
    type: 'text',
    locationId: 'loc-a',
    locationName: '서재',
    acquiredRound: '현장 조사 1',
    content: { paragraphs: ['합계 12,000원'] },
    shared: false,
    ...over,
  }
}

function locationState(over: Partial<InvestigationDTO> = {}, extra: Partial<StateDTO> = {}): StateDTO {
  return makeState({
    phase: makePhase({ type: 'investigation', title: '현장 조사 1' }),
    investigation: {
      mode: 'location',
      chargesTotal: 2,
      chargesLeft: 2,
      locations: [
        { id: 'loc-a', name: '서재', description: '책이 가득한 방', visited: false },
        { id: 'loc-b', name: '정원', description: '비에 젖은 정원', visited: true, image: { url: '/api/img/b', alt: null } },
      ],
      ...over,
    },
    ...extra,
  })
}

function setup(state: StateDTO) {
  const props = { code: 'ABCD', token: 't', onState: vi.fn(), refresh: vi.fn(), onOpenBoard: vi.fn() }
  return { props, ...render(<InvestigationPanel {...props} state={state} />) }
}

describe('InvestigationPanel', () => {
  beforeEach(() => {
    post.mockReset()
    post.mockResolvedValue({ state: null })
    mockImageFetch()
    window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
  })
  afterEach(() => vi.unstubAllGlobals())

  it('shows personal charges, location cards with state text, and no hidden info for unvisited places', () => {
    setup(locationState())
    expect(screen.getByText('2 / 2')).toBeInTheDocument()
    expect(screen.getByText(/참가자마다 따로/)).toBeInTheDocument()
    const a = screen.getByRole('heading', { name: '서재' }).closest('section') as HTMLElement
    const b = screen.getByRole('heading', { name: '정원' }).closest('section') as HTMLElement
    expect(a).toHaveTextContent('조사 가능')
    expect(b).toHaveTextContent('조사함')
    expect(within(a).queryByText(/증거/)).toBeNull() // 미조사 장소는 증거 정보를 가장하지 않는다
  })

  it('offers location cards without displaying a supplied site map', () => {
    setup(locationState({}, { images: { siteMap: { url: '/api/img/map', alt: '1층 배치' } } }))
    expect(screen.queryByRole('heading', { name: /전체 현장 배치도/ })).toBeNull()
    expect(screen.queryByRole('button', { name: '1층 배치 크게 보기' })).toBeNull()
    expect(screen.getByRole('button', { name: '이 장소 조사하기' })).toBeEnabled()
  })

  it('does not call the API until the confirm sheet is accepted, then posts the location id', async () => {
    const { props } = setup(locationState())
    fireEvent.click(screen.getByRole('button', { name: '이 장소 조사하기' }))
    expect(post).not.toHaveBeenCalled()
    const sheet = screen.getByRole('dialog')
    expect(sheet).toHaveTextContent('확정 후 변경할 수 없고 조사 기회 1회가 사용됩니다')
    expect(sheet).toHaveTextContent('같은 라운드에 같은 장소를 다시 보는 것은 무료')
    expect(sheet).toHaveTextContent('2회 → 1회')
    fireEvent.click(within(sheet).getByRole('button', { name: '취소' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(post).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: '이 장소 조사하기' }))
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '조사 확정' }))
    await screen.findByText(/조사 결과가 내 증거함에 반영/)
    expect(post).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledWith('/rooms/ABCD/investigate', { roundIndex: 0, locationId: 'loc-a' }, 't')
    expect(props.onState).not.toHaveBeenCalled() // state:null → 적용할 상태 없음
  })

  it('disables investigating when no charges are left, and explains why', () => {
    setup(locationState({ chargesLeft: 0 }))
    expect(screen.getByRole('button', { name: '이 장소 조사하기' })).toBeDisabled()
    expect(screen.getAllByText(/조사 기회를 모두 사용|남은 조사 기회가 없습니다/).length).toBeGreaterThan(0)
    expect(screen.getByText('0 / 2')).toBeInTheDocument()
  })

  it('disables investigating while paused', () => {
    setup(locationState({}, { phase: makePhase({ type: 'investigation', title: '현장 조사 1', paused: true }) }))
    expect(screen.getByRole('button', { name: '이 장소 조사하기' })).toBeDisabled()
    expect(screen.getByText(/일시정지 중/)).toBeInTheDocument()
  })

  it('shows the detail image and found evidence for a visited place, and marks this round\'s evidence', async () => {
    const state = locationState(
      {},
      {
        evidence: {
          mine: [
            card({ ref: 'r1', title: '이번 증거', locationId: 'loc-b', acquiredRound: '현장 조사 1' }),
            card({ ref: 'r0', title: '지난 증거', locationId: 'loc-b', acquiredRound: '이전 라운드' }),
          ],
          shared: [],
          places: [{ id: 'loc-b', name: '정원', description: '비에 젖은 정원', detailImage: { url: '/api/img/b-detail', alt: '정원 상세' } }],
        },
      },
    )
    setup(state)
    expect(await screen.findByRole('button', { name: '정원 상세 크게 보기' })).toBeInTheDocument()
    // 장소 목록에 이미 있는 증거는 위에 따로 반복하지 않는다 (Phase 7: 한 곳에만 표시)
    expect(screen.queryByRole('heading', { name: '이번 라운드에 새로 얻은 증거' })).toBeNull()
    expect(screen.getAllByText('이번 증거')).toHaveLength(1)
    expect(screen.getAllByText('지난 증거')).toHaveLength(1)
    // 이번 라운드 표시는 이번 라운드에 얻은 것에만 붙는다
    expect(screen.getAllByText('이번 라운드 새 증거')).toHaveLength(1)
    expect(screen.getByText('이번 증거').closest('li')).toHaveTextContent('이번 라운드 새 증거')
    // 재열람: 눌러서 펼치면 내용이 보인다
    const list = screen.getByRole('list', { name: '정원에서 얻은 증거' })
    fireEvent.click(within(list).getByRole('button', { name: /지난 증거/ }))
    expect(within(list).getByText('합계 12,000원')).toBeInTheDocument()
    expect(screen.getByText(/다시 보는 것은 조사 기회를 쓰지 않습니다/)).toBeInTheDocument()
  })

  it('evidence mode: sealed card opens only after confirmation and posts the evidence ref', async () => {
    const state = makeState({
      phase: makePhase({ type: 'investigation', title: '증거 조사' }),
      investigation: {
        mode: 'evidence',
        chargesTotal: 1,
        chargesLeft: 1,
        locations: [
          {
            id: 'loc-a',
            name: '서재',
            description: '책이 가득한 방',
            visited: false,
            cards: [
              { ref: 'seal-1', title: '봉인 A', teaser: '낡은 종이', opened: false },
              { ref: 'ev-ref-1', title: '이미 연 증거', teaser: '', opened: true },
            ],
          },
        ],
      },
      evidence: { mine: [card()], shared: [], places: [] },
    })
    setup(state)
    expect(screen.getByRole('heading', { name: '증거 조사' })).toBeInTheDocument()
    expect(screen.getByText('낡은 종이')).toBeInTheDocument()
    expect(screen.getByText('열람함')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '봉인 열기' }))
    expect(post).not.toHaveBeenCalled()
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '열기 확정' }))
    await screen.findByText(/조사 결과가 내 증거함에 반영/)
    expect(post).toHaveBeenCalledWith('/rooms/ABCD/investigate', { roundIndex: 0, evidenceRef: 'seal-1' }, 't')
  })

  const consentState = () => locationState({}, { phase: makePhase({ type: 'investigation', title: '현장 조사 1', advanceMode: 'all_ready' }) })

  it('links to the evidence box and the consent button', () => {
    const { props } = setup(consentState())
    fireEvent.click(screen.getAllByRole('button', { name: /증거함 열기/ })[0])
    expect(props.onOpenBoard).toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: "'조사 마침' 버튼으로 이동" }))
    expect(window.scrollTo).toHaveBeenCalled() // 앵커가 없으면 맨 아래로
  })

  it('timer 라운드에는 동의 영역으로 이동하는 버튼이 없다', () => {
    setup(locationState())
    expect(screen.queryByRole('button', { name: /버튼으로 이동|동의 영역/ })).toBeNull()
  })

  it('버튼으로 이동은 ReadyPanel 앵커(id)로 스크롤하고, 동의 안내 문구는 중복하지 않는다', () => {
    const anchor = document.createElement('section')
    anchor.id = 'ready-panel'
    anchor.scrollIntoView = vi.fn()
    document.body.appendChild(anchor)
    try {
      setup(consentState())
      fireEvent.click(screen.getByRole('button', { name: "'조사 마침' 버튼으로 이동" }))
      expect(anchor.scrollIntoView).toHaveBeenCalled()
      expect(document.body.textContent).not.toMatch(/다음 단계 진행 동의/)
    } finally {
      anchor.remove()
    }
  })

  it('does not leak internal ids into the DOM', () => {
    const { container } = setup(
      locationState({}, { evidence: { mine: [card({ locationId: 'loc-a' })], shared: [], places: [] } }),
    )
    expect(container.innerHTML).not.toMatch(/loc-a|loc-b|ev-ref-1/)
  })
})
