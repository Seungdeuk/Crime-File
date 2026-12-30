import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './api/client.ts'
import type { EvidenceCardDTO, HotspotObjectDTO, InvestigationDTO, StateDTO } from './api/types.ts'
import EvidenceBoard from './components/EvidenceBoard.tsx'
import { InvestigationLog } from './components/InvestigationLog.tsx'
import { InvestigationPanel } from './screens/game/InvestigationPanel.tsx'
import { ReadyPanel } from './screens/game/ReadyPanel.tsx'
import { EvidenceRecord } from './screens/game/result/EvidenceRecord.tsx'
import { stepGuide } from './screens/game/stepGuides.ts'
import { makePhase, makeState } from './test/gameState.ts'
import { mockImageFetch } from './test/imageMocks.ts'

const post = vi.hoisted(() => vi.fn())
vi.mock('./api/client.ts', async (orig) => ({
  ...(await orig<typeof import('./api/client.ts')>()),
  post,
  get: vi.fn().mockResolvedValue({}),
}))

const card: EvidenceCardDTO = {
  ref: 'ev-1',
  title: '합성 쪽지',
  type: 'text',
  locationId: 'loc-a',
  locationName: '가 방',
  acquiredRound: '수사 1',
  content: { paragraphs: ['쪽지 본문'] },
  shared: false,
}

function obj(ref: string, over: Partial<HotspotObjectDTO> = {}): HotspotObjectDTO {
  return { ref, label: `물건 ${ref}`, x: 0.1, y: 0.2, w: 0.3, h: 0.25, checked: false, checkedBefore: false, ...over }
}

function inv(objects?: HotspotObjectDTO[], objectsLeft = 3, over: Partial<InvestigationDTO> = {}): InvestigationDTO {
  return {
    mode: 'hotspot',
    chargesTotal: 2,
    chargesLeft: 2,
    objectsPerLocation: 3,
    siteMap: { url: '/api/img/map', alt: '합성 평면도' },
    locations: [
      {
        id: 'loc-a',
        name: '가 방',
        description: '첫 번째 방',
        visited: !!objects,
        mapArea: { x: 0.05, y: 0.1, w: 0.4, h: 0.5 },
        detail: objects ? { image: { url: '/api/img/a', alt: '가 방 상세' }, objectsLeft, objects } : undefined,
      },
      { id: 'loc-b', name: '나 방', description: '두 번째 방', visited: false, mapArea: { x: 0.5, y: 0.1, w: 0.45, h: 0.5 } },
    ],
    ...over,
  }
}

function hs(i: InvestigationDTO, extra: Partial<StateDTO> = {}, roundIndex = 3): StateDTO {
  return makeState({
    phase: makePhase({ type: 'investigation', title: '수사 1', roundIndex }),
    investigation: i,
    evidence: { mine: [card], shared: [], places: [] },
    ...extra,
  })
}

const props = () => ({ code: 'ABCD', token: 't', onState: vi.fn(), refresh: vi.fn(), onOpenBoard: vi.fn(), onStale: vi.fn() })

function setup(state: StateDTO) {
  const p = props()
  const view = render(<InvestigationPanel {...p} state={state} />)
  return { p, update: (s: StateDTO) => view.rerender(<InvestigationPanel {...p} state={s} />), ...view }
}

const list = (name: string) => screen.getByRole('list', { name })
const enter = () => fireEvent.click(within(list('장소 목록')).getByRole('button', { name: /가 방/ }))
const pick = (ref: string) => fireEvent.click(within(list('오브젝트 목록')).getByRole('button', { name: new RegExp(`물건 ${ref}`) }))
const confirmSheet = (name = '조사 확정') => fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name }))

describe('hotspot 조사 패널', () => {
  beforeEach(() => {
    // 이전 버전에서 글로 조사하기를 선택한 기기도 목록 우선으로 복원한다.
    localStorage.setItem('crimefile:text-investigate', '1')
    post.mockReset()
    post.mockResolvedValue({})
    mockImageFetch()
  })
  afterEach(() => {
    localStorage.clear()
    vi.unstubAllGlobals()
  })

  it('장소 카드만 보여 주고, 장소 내부 그림과 오브젝트는 함께 확대·복원한다', async () => {
    setup(hs(inv([obj('1')])))
    expect(screen.queryByRole('group', { name: '평면도' })).toBeNull()
    expect(screen.queryByRole('button', { name: /평면도|확대|축소|원래 크기/ })).toBeNull()
    enter()
    const map = await screen.findByRole('group', { name: '가 방 그림' })
    const a = map.querySelector<HTMLElement>('[data-hit]')!
    expect(a.style.left).toBe('10%')
    expect(a.style.top).toBe('20%')
    expect(a.style.width).toBe('30%')
    expect(a.style.height).toBe('25%')
    const canvas = a.parentElement as HTMLElement
    expect(canvas).toContainElement(within(map).getByRole('img', { name: '가 방 상세' }))
    expect(canvas.style.transform).toBe('translate(0px) scale(1)')
    fireEvent.click(screen.getByRole('button', { name: '가 방 그림 확대' }))
    expect(canvas.style.transform).toBe('translate(0px) scale(1.5)')
    expect(a.style.left).toBe('10%')
    fireEvent.click(screen.getByRole('button', { name: '가 방 그림 원래 크기' }))
    expect(canvas.style.transform).toBe('translate(0px) scale(1)')
    fireEvent.click(screen.getByRole('button', { name: '← 다른 장소 보기' }))
    expect(screen.getByText('1차 수사 · 남은 장소 2곳')).toBeInTheDocument()
    expect(within(list('장소 목록')).getByRole('button', { name: '나 방' })).toBeInTheDocument()
  })

  it('장소 수에 맞춰 카드가 나오며 미리보기만 받는다. 평면도는 요청하지 않는다', async () => {
    const { calls, fetch } = mockImageFetch()
    const locations = Array.from({ length: 7 }, (_, i) => ({
      ...inv().locations[0], id: `place-${i}`, name: `방 ${i}`, image: { url: `/api/img/thumb/${i}`, alt: `그림 ${i}` },
    }))
    setup(hs(inv(undefined, 3, { locations })))
    expect(within(list('장소 목록')).getAllByRole('button')).toHaveLength(7)
    expect(await screen.findByRole('img', { name: '그림 6' })).toBeInTheDocument()
    expect(calls).toEqual(locations.map((l) => l.image.url))
    expect(fetch).toHaveBeenCalledWith('/api/img/thumb/0', expect.objectContaining({
      headers: expect.objectContaining({ Authorization: 'Bearer t' }), cache: 'no-store',
    }))
    expect(screen.queryByRole('button', { name: /평면도/ })).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('장소 선택과 남은 기회는 서버 상태를 따른다. 확인 전 취소는 무료다', async () => {
    const { update } = setup(hs(inv()))
    const card = within(list('장소 목록')).getByRole('button', { name: '가 방' })
    expect(card).toHaveAccessibleDescription('조사 가능')
    const tile = card.closest('li')
    fireEvent.click(card)
    expect(tile).toHaveAttribute('data-selected', 'true')
    expect(card).toHaveAccessibleDescription('선택됨')
    expect(screen.getByRole('dialog')).toHaveTextContent('첫 번째 방')
    fireEvent.click(screen.getByRole('button', { name: '취소' }))
    expect(tile).toHaveAttribute('data-selected', 'false')
    fireEvent.click(card)
    expect(tile).toHaveAttribute('data-selected', 'true')
    update(hs(inv([obj('1')], 1, { chargesLeft: 0 })))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByText('1차 수사 · 남은 장소 0곳')).toBeInTheDocument()
    expect(within(list('장소 목록')).getByRole('button', { name: '나 방' })).toBeDisabled()
    expect(card).toHaveAccessibleDescription('조사 중 · 1회 남음')
    update(hs(inv([obj('1')], 0, { chargesLeft: 0 })))
    expect(card).toHaveAccessibleDescription('조사 완료')
    expect(tile).toHaveTextContent('조사 완료')
    fireEvent.click(card)
    await screen.findByRole('group', { name: '가 방 그림' })
    fireEvent.click(screen.getByRole('button', { name: '← 다른 장소 보기' }))
    expect(list('장소 목록')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /평면도/ })).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('조사 요청 도중 다른 물건과 그림을 연타해도 한 번만 요청한다', async () => {
    let resolve!: (v: unknown) => void
    post.mockReturnValue(new Promise((r) => (resolve = r)))
    setup(hs(inv([obj('1'), obj('2')])))
    enter()
    const picture = await screen.findByRole('group', { name: '가 방 그림' })
    pick('1')
    confirmSheet()
    pick('2')
    fireEvent.click(picture.querySelectorAll('[data-hit]')[1])
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(post).toHaveBeenCalledOnce()
    expect(post).toHaveBeenCalledWith('/rooms/ABCD/investigate', { roundIndex: 3, hotspotRef: '1' }, 't')
    await act(async () => resolve({}))
  })

  it('평면도나 mapArea 가 없으면 목록만 보인다', () => {
    setup(hs(inv(undefined, 3, { siteMap: undefined })))
    expect(screen.queryByRole('group', { name: '평면도' })).toBeNull()
    expect(list('장소 목록')).toBeInTheDocument()
  })

  it('새 장소는 확인 후 locationId 를 보내고, 응답이 오면 장소 화면이 된다', async () => {
    const { update } = setup(hs(inv()))
    enter()
    expect(post).not.toHaveBeenCalled()
    expect(screen.getByRole('dialog')).toHaveTextContent('장소 조사 1회를 씁니다')
    expect(screen.getByRole('dialog')).toHaveTextContent('물건을 조사해야')
    confirmSheet('장소 입장')
    await waitFor(() => expect(post).toHaveBeenCalledOnce())
    expect(post.mock.calls[0][0]).toBe('/rooms/ABCD/investigate')
    expect(post.mock.calls[0][1]).toEqual({ roundIndex: 3, locationId: 'loc-a' })
    update(hs(inv([obj('1')])))
    expect(await screen.findByRole('heading', { name: '가 방' })).toBeInTheDocument()
    expect(screen.getByText('더 조사할 수 있는 물건 3개')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '← 다른 장소 보기' })).toBeInTheDocument()
  })

  it('지난 라운드에 확인한 곳은 결과가 달라질 가능성과 조사 비용을 확정 전에 안내한다', () => {
    setup(hs(inv([obj('1', { checkedBefore: true })])))
    enter()
    pick('1')
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('라운드에 따라 조사 결과가 달라질 수 있습니다')
    expect(dialog).toHaveTextContent('조사 1회를 씁니다')
    expect(post).not.toHaveBeenCalled()
  })

  it('다녀온 장소는 확인·요청 없이 들어가고, 새 오브젝트는 hotspotRef 를 보낸다', async () => {
    const { update } = setup(hs(inv([obj('1')])))
    enter()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(post).not.toHaveBeenCalled()
    pick('1')
    expect(screen.getByRole('dialog')).toHaveTextContent('조사 1회를 씁니다')
    confirmSheet()
    await waitFor(() => expect(post).toHaveBeenCalledOnce())
    expect(post.mock.calls[0][1]).toEqual({ roundIndex: 3, hotspotRef: '1' })
    update(hs(inv([obj('1', { checked: true, result: { evidenceRefs: ['ev-1'] } })], 2)))
    const sheet = await screen.findByRole('dialog')
    expect(sheet).toHaveTextContent('합성 쪽지')
    expect(sheet).toHaveTextContent('쪽지 본문')
    fireEvent.click(within(sheet).getByRole('button', { name: /공용 증거함에 공개/ }))
    fireEvent.click(screen.getByRole('button', { name: '공개하기' }))
    await waitFor(() => expect(post).toHaveBeenLastCalledWith('/rooms/ABCD/evidence/share', { evidenceRef: 'ev-1' }, 't'))
  })

  it('조사한 오브젝트는 확인·요청 없이 결과를 다시 보여 준다 (결과 4종)', async () => {
    const done = (ref: string, result: HotspotObjectDTO['result']) => obj(ref, { checked: true, result })
    setup(
      hs(
        inv(
          [
            done('1', { evidenceRefs: ['ev-1'] }),
            done('2', { note: '합성 설명', evidenceRefs: [] }),
            done('3', { zoomImage: { url: '/api/img/z', alt: '합성 확대' }, evidenceRefs: [] }),
            done('4', { evidenceRefs: [] }),
          ],
          0,
        ),
      ),
    )
    enter()
    const open = (ref: string) => {
      pick(ref)
      const result = screen.getByRole('dialog')
      expect(result).toHaveTextContent('남은 물건 조사 0회')
      expect(result).toHaveTextContent('시간이 끝나면 자동으로 넘어갑니다.')
      return result
    }
    const close = () => fireEvent.click(screen.getByRole('button', { name: '닫기' }))
    expect(open('1')).toHaveTextContent('쪽지 본문')
    close()
    expect(open('2')).toHaveTextContent('합성 설명')
    expect(screen.queryByText('이번 조사에서는 별다른 단서를 찾지 못했습니다.')).toBeNull()
    close()
    expect(await within(open('3')).findByRole('img', { name: '합성 확대' })).toBeInTheDocument()
    expect(screen.getByText('이번 조사에서는 별다른 단서를 찾지 못했습니다.')).toBeInTheDocument()
    close()
    expect(open('4')).toHaveTextContent('이번 조사에서는 별다른 단서를 찾지 못했습니다.')
    expect(post).not.toHaveBeenCalled()
  })

  it('오브젝트 횟수를 다 쓰면 남은 것은 누를 수 없고 이유를 알린다', async () => {
    setup(hs(inv([obj('1', { checked: true, result: { evidenceRefs: [] } }), obj('2')], 0)))
    enter()
    const map = await screen.findByRole('group', { name: '가 방 그림' })
    // 그림 위에는 비활성 표시가 없다. 누르면 이유를 알려 주고 확인창·요청이 없다.
    await waitFor(() => expect(map.querySelectorAll('[data-hit]')).toHaveLength(2))
    fireEvent.click(map.querySelectorAll('[data-hit]')[1])
    expect(screen.getByText('이 장소의 남은 조사 횟수가 없습니다.')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(post).not.toHaveBeenCalled()
    expect(within(list('오브젝트 목록')).getByRole('button', { name: '물건 2' })).toBeDisabled()
    expect(within(list('오브젝트 목록')).getByRole('button', { name: /물건 1/ })).toBeEnabled()
    expect(screen.getByText(/조사 횟수를 다 써서/)).toBeInTheDocument()
  })

  it('장소 횟수를 다 쓰면 새 장소는 누를 수 없고 다녀온 곳은 들어갈 수 있다', () => {
    setup(hs(inv([obj('1')], 3, { chargesLeft: 0 })))
    expect(within(list('장소 목록')).getByRole('button', { name: '나 방' })).toBeDisabled()
    expect(within(list('장소 목록')).getByRole('button', { name: /가 방/ })).toBeEnabled()
    expect(screen.getByText(/남은 장소 조사 기회가 없습니다/)).toBeInTheDocument()
  })

  it('조사 전 오브젝트 버튼은 데이터가 같으면 DOM 모양이 같다', async () => {
    setup(hs(inv([obj('1'), obj('2')])))
    enter()
    const shape = (root: HTMLElement) =>
      within(root)
        .getAllByRole('button')
        .map((b) => b.outerHTML.replace(/물건 \d/g, '물건'))
    const map = await screen.findByRole('group', { name: '가 방 그림' })
    await waitFor(() => expect(map.querySelectorAll('[data-hit]')).toHaveLength(2))
    const [m1, m2] = [...map.querySelectorAll('[data-hit]')].map((e) => e.outerHTML)
    expect(m1).toBe(m2)
    const [l1, l2] = shape(list('오브젝트 목록'))
    expect(l1).toBe(l2)
    expect(screen.queryByText('확인함')).toBeNull()
  })

  it('라운드가 바뀌면 확인창이 닫히고 장소 화면도 처음으로 돌아간다', () => {
    const { update } = setup(hs(inv([obj('1')])))
    enter()
    pick('1')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    update(hs(inv([obj('1')]), {}, 5))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.queryByRole('list', { name: '오브젝트 목록' })).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('라운드가 바뀐 뒤 늦게 온 응답은 창을 열지 않는다', async () => {
    let resolve!: (v: unknown) => void
    post.mockReturnValue(new Promise((r) => (resolve = r)))
    const { update } = setup(hs(inv([obj('1')])))
    enter()
    pick('1')
    confirmSheet()
    update(hs(inv([obj('1', { checked: true, result: { evidenceRefs: [] } })]), {}, 5))
    await act(async () => resolve({}))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('늦은 응답은 그 사이 옮긴 화면을 바꾸지 않는다', async () => {
    let resolve!: (v: unknown) => void
    post.mockReturnValue(new Promise((r) => (resolve = r)))
    const { update } = setup(hs(inv([obj('1')])))
    enter()
    pick('1')
    confirmSheet()
    fireEvent.click(screen.getByRole('button', { name: '← 다른 장소 보기' }))
    update(hs(inv([obj('1', { checked: true, result: { evidenceRefs: [] } })])))
    await act(async () => resolve({}))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(list('장소 목록')).toBeInTheDocument()
  })

  it('stale_round 는 바깥 안내에 맡긴다', async () => {
    post.mockRejectedValue(new ApiError(409, 'stale_round', 'x'))
    const { p } = setup(hs(inv()))
    enter()
    confirmSheet('장소 입장')
    await waitFor(() => expect(p.onStale).toHaveBeenLastCalledWith(true))
    expect(p.refresh).toHaveBeenCalled()
  })
})

describe('hotspot 주변 화면', () => {
  it('조사 종료 동의 확인창은 남은 장소와 오브젝트 기회를 알린다', () => {
    const state = hs(inv([obj('1'), obj('2')], 1, { chargesLeft: 1 }), {
      phase: makePhase({ type: 'investigation', advanceMode: 'all_ready' }),
      roundReady: { you: false, count: 0, total: 4, members: [] },
    })
    render(<ReadyPanel code="ABCD" token="t" state={state} onState={() => {}} refresh={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: '조사 종료 동의' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('남은 장소 1곳, 다녀온 장소의 남은 조사 1회')
  })

  it('단계 안내는 장소 카드에서 시작한다', () => {
    expect(stepGuide(hs(inv())).steps[0]).toBe('장소 카드에서 조사할 곳을 고릅니다.')
  })

  it('조사 기록을 라운드별로 보여 주고, 없으면 그리지 않는다', () => {
    const { container, rerender } = render(<InvestigationLog log={undefined} />)
    expect(container).toBeEmptyDOMElement()
    rerender(<InvestigationLog log={[{ roundIndex: 3, roundTitle: '수사 1', entries: [{ playerId: 'p1', name: '인물1(참가자1)', locations: ['가 방', '나 방'] }] }]} />)
    expect(screen.getByRole('list', { name: '수사 1 조사 기록' })).toHaveTextContent('인물1(참가자1) — 가 방, 나 방')
    expect(screen.getByText('장소에 갔다고 모든 물건을 본 것은 아닙니다.')).toBeInTheDocument()
  })

  it('증거함에 조사 기록이 들어간다', () => {
    const state = hs(inv(), { investigationLog: [{ roundIndex: 1, roundTitle: '수사 0', entries: [] }] })
    render(<EvidenceBoard code="ABCD" token="t" state={state} />)
    expect(screen.getByRole('heading', { name: '조사 기록' })).toBeInTheDocument()
  })

  it('결과 증거 기록에 찾은 사람과 오브젝트 이름을 보여 준다', () => {
    const item = { type: 'text' as const, locationName: '가 방', rounds: [], status: 'missed' as const, content: {}, links: [] }
    render(
      <EvidenceRecord
        token="t"
        record={{
          total: 2,
          found: 1,
          autoRevealed: 0,
          missed: 1,
          items: [
            { ...item, ref: 'a', title: '찾은 것', status: 'shared', foundBy: ['인물1(참가자1)'], objectName: '합성 서랍' },
            { ...item, ref: 'b', title: '못 찾은 것', foundBy: [] },
          ],
        }}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: '모두 펼치기' }))
    expect(screen.getByText('찾은 사람: 인물1(참가자1)')).toBeInTheDocument()
    expect(screen.getByText('찾은 사람: 아무도 찾지 못함')).toBeInTheDocument()
    expect(screen.getByText(/오브젝트: 합성 서랍/)).toBeInTheDocument()
  })

  it('기존 location·evidence 화면에는 평면도 수사 요소가 없다', () => {
    for (const mode of ['location', 'evidence'] as const) {
      const state = hs({ mode, chargesTotal: 2, chargesLeft: 2, locations: [{ id: 'l', name: '서재', description: '방', visited: false, cards: [] }] })
      const { unmount } = render(<InvestigationPanel {...props()} state={state} />)
      expect(screen.getByRole('heading', { name: mode === 'location' ? '현장 조사' : '증거 조사' })).toBeInTheDocument()
      expect(screen.getByText('2 / 2')).toBeInTheDocument()
      expect(screen.queryByRole('list', { name: '장소 목록' })).toBeNull()
      expect(screen.queryByText(/차 수사/)).toBeNull()
      unmount()
    }
  })
})
