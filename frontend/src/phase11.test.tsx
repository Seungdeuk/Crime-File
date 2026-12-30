import { SecondsGroup, Tm } from './ui/TimeText.tsx'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.tsx'
import type { HotspotObjectDTO, RoleCardDTO, StateDTO } from './api/types.ts'
import { EvidenceBody, EvidenceDetail } from './components/EvidenceDetail.tsx'
import { InvestigationPanel } from './screens/game/InvestigationPanel.tsx'
import { MiniTimer } from './screens/game/MiniTimer.tsx'
import { PeoplePanel } from './screens/game/PeoplePanel.tsx'
import { Recovery } from './screens/game/Recovery.tsx'
import { RoleCard } from './screens/game/RoleCard.tsx'
import { makePhase, makePlayer, makeState } from './test/gameState.ts'
import { mockImageFetch } from './test/imageMocks.ts'
import { trimSeconds } from './ui/time.ts'

const post = vi.hoisted(() => vi.fn())
const get = vi.hoisted(() => vi.fn())
vi.mock('./api/client.ts', async (orig) => ({ ...(await orig<typeof import('./api/client.ts')>()), post, get }))

const scenario = (over: Record<string, unknown>) => ({
  id: 'syn-a', episode: 1, title: '합성 사건 가', publicSynopsis: '합성 소개 글', genres: [], difficulty: 'beginner',
  estimatedMinutes: 60, supportedPlayers: [4, 5], props: [], rules: [], availability: 'available', ...over,
})
const LIST = [
  scenario({}),
  scenario({ id: 'syn-soon', episode: 2, title: '합성 사건 나', availability: 'coming_soon', difficulty: null, estimatedMinutes: null, supportedPlayers: [] }),
]

beforeEach(() => {
  post.mockReset().mockResolvedValue({})
  get.mockReset()
  window.history.replaceState(null, '', '/')
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
  mockImageFetch()
})
afterEach(() => {
  localStorage.clear()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('사건 기록 목록', () => {
  beforeEach(() => {
    get.mockImplementation(async (path: string) => (path === '/config' ? { publicBaseUrl: '' } : LIST))
  })

  it('카드에는 번호 없이 제목·인원·시간·난이도가 있고, 카드 하나가 링크 하나다', async () => {
    render(<App />)
    const link = await screen.findByRole('link', { name: '합성 사건 가' })
    expect(link).toHaveAttribute('href', '/episodes/syn-a')
    expect(link).not.toHaveTextContent(/EP\.\s*\d/i)
    expect(link).toHaveTextContent('4/5인 · 60분★★☆☆☆초급')
    expect(within(link).getByRole('img', { name: '난이도 초급' })).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('합성 소개 글')
    expect(screen.queryByLabelText('내 닉네임')).toBeNull()
    expect(screen.getByRole('heading', { name: '코드로 참가' })).toBeInTheDocument()
  })

  it('제작 예정은 잠금과 COMING SOON 을 보이고 선택할 수 없다', async () => {
    render(<App />)
    await screen.findByText('합성 사건 나')
    expect(screen.getAllByRole('link')).toHaveLength(1)
    const card = screen.getByText('합성 사건 나').closest('li')!
    expect(card).toHaveTextContent('COMING SOON')
    expect(card.querySelector('a, button, input, [tabindex]')).toBeNull()
    fireEvent.click(screen.getByText('합성 사건 나'))
    expect(window.location.pathname).toBe('/')
    expect(post).not.toHaveBeenCalled()
  })

  it('고르면 소개와 방 만들기가 나오고, 뒤로 돌아오면 보던 스크롤 위치로 간다', async () => {
    render(<App />)
    const link = await screen.findByRole('link', { name: /합성 사건 가/ })
    Object.defineProperty(window, 'scrollY', { configurable: true, value: 320 })
    try {
      fireEvent.click(link)
      expect(await screen.findByText('합성 소개 글')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: '방 만들기' })).toBeInTheDocument()
      vi.mocked(window.scrollTo).mockClear()
      fireEvent.click(screen.getByRole('button', { name: '← 사건 기록 목록' }))
      await screen.findByRole('link', { name: /합성 사건 가/ })
      expect(window.location.pathname).toBe('/')
      expect(window.scrollTo).toHaveBeenCalledWith(0, 320)
    } finally {
      Object.defineProperty(window, 'scrollY', { configurable: true, value: 0 })
    }
  })

  it('사건 소개는 공개 시놉시스에 따로 쓴 인물 단락만 옮기고 배정 정보를 요청하지 않는다', async () => {
    window.history.replaceState(null, '', '/episodes/syn-a')
    get.mockImplementation(async (path: string) => {
      if (path === '/scenarios') return [{ ...LIST[0], publicSynopsis: '사건 개요\n\n[등장인물]\n합성 인물의 공개 소개\n\n마지막 단락' }]
      throw new Error('허용되지 않은 경로')
    })
    render(<App />)
    const people = await screen.findByRole('region', { name: '등장인물' })
    expect(people).toHaveTextContent('합성 인물의 공개 소개')
    expect(screen.getByText(/사건 개요/)).toHaveTextContent('마지막 단락')
    expect(get.mock.calls.every(args => args[0] === '/scenarios')).toBe(true)
  })

  it('옛 ?episode= 링크는 그 사건의 소개 화면이다', async () => {
    window.history.replaceState(null, '', '/?episode=syn-a')
    render(<App />)
    expect(await screen.findByText('합성 소개 글')).toBeInTheDocument()
    expect(window.location.pathname).toBe('/episodes/syn-a')
  })

  it('제작 예정의 주소로 직접 와도 방을 만들 수 없다', async () => {
    window.history.replaceState(null, '', '/episodes/syn-soon')
    render(<App />)
    expect(await screen.findByText(/아직 방을 만들 수 없습니다/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '방 만들기' })).toBeNull()
  })
})

const obj = (ref: string, over: Partial<HotspotObjectDTO> = {}): HotspotObjectDTO => ({
  ref, label: `합성 물건 ${ref}`, x: 0.1, y: 0.1, w: 0.5, h: 0.5, checked: false, checkedBefore: false, ...over,
})
const hotspot = (objects: HotspotObjectDTO[]): StateDTO =>
  makeState({
    phase: makePhase({ type: 'investigation', title: '수사 1', roundIndex: 3 }),
    investigation: {
      mode: 'hotspot', chargesTotal: 2, chargesLeft: 1,
      locations: [{ id: 'l', name: '가 방', description: '', visited: true, detail: { image: { url: '/api/img/a', alt: '가 방 상세' }, objectsLeft: 3, objects } }],
    },
    evidence: { mine: [], shared: [], places: [] },
  })

async function openPlace(objects: HotspotObjectDTO[]) {
  const view = render(<InvestigationPanel code="ABCD" token="t" state={hotspot(objects)} onState={() => {}} refresh={() => {}} onOpenBoard={() => {}} />)
  fireEvent.click(within(screen.getByRole('list', { name: '장소 목록' })).getByRole('button', { name: /가 방/ }))
  const picture = screen.queryByRole('group', { name: '가 방 그림' })
  return { view, picture }
}
const hits = async () => {
  const picture = await screen.findByRole('group', { name: '가 방 그림' })
  await waitFor(() => expect(picture.querySelector('[data-hit]')).not.toBeNull())
  return { picture, hit: [...picture.querySelectorAll<HTMLElement>('[data-hit]')] }
}

describe('투명 핫스팟', () => {
  it('첫 입장에서는 물건부터 보여 주고 사진 우선으로 바꾼 선택도 기억한다', async () => {
    const first = await openPlace([obj('1')])
    const { picture } = await hits()
    const list = screen.getByRole('list', { name: '오브젝트 목록' })
    expect(list.compareDocumentPosition(picture) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '사진으로 고르기' }))
    first.view.unmount()
    await openPlace([obj('1')])
    expect(screen.getByRole('button', { name: '이름으로 고르기' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('그림에는 표시·이름이 없고 목록은 그림 아래에 있다. 확인한 것·퍼즐도 같은 모양이며 작은 것이 위다', async () => {
    localStorage.setItem('crimefile:text-investigate', '0')
    await openPlace([obj('small', { w: 0.1, h: 0.1, checked: true, result: { evidenceRefs: [] } }), obj('big')])
    const { picture, hit } = await hits()
    expect(hit).toHaveLength(2)
    expect(hit[0].style.width).toBe('50%')
    expect(hit[1].style.width).toBe('10%')
    for (const h of hit) {
      expect(h.textContent).toBe('')
      expect(h.className).toBe('hs-hit')
      expect(h.getAttribute('aria-label')).toBeNull()
      expect(h.getAttribute('title')).toBeNull()
    }
    expect(picture.textContent).not.toMatch(/합성 물건|확인함|잠김/)
    const list = screen.getByRole('list', { name: '오브젝트 목록' })
    expect(list).toHaveTextContent('합성 물건 small')
    expect(picture.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('누르면 확인 시트만 열리고, 확정할 때만 요청한다', async () => {
    await openPlace([obj('1')])
    const { hit } = await hits()
    fireEvent.click(hit[0], { detail: 1 })
    expect(screen.getByRole('dialog')).toHaveTextContent('합성 물건 1')
    expect(post).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '조사 확정' }))
    await waitFor(() => expect(post).toHaveBeenCalledOnce())
  })

  it('빈 곳을 누르거나 끌거나 두 손가락으로 벌려도 아무 일이 없다', async () => {
    await openPlace([obj('1')])
    const { picture, hit } = await hits()
    const at = (id: number, x: number) => ({ pointerId: id, pointerType: 'touch', clientX: x, clientY: 0, button: 0 })
    fireEvent.click(picture, { detail: 1 })
    fireEvent.click(within(picture).getByRole('img'), { detail: 1 })
    fireEvent.pointerDown(hit[0], at(1, 10))
    fireEvent.pointerMove(hit[0], at(1, 80))
    fireEvent.pointerUp(hit[0], at(1, 80))
    fireEvent.click(hit[0], { detail: 1 })
    fireEvent.pointerDown(hit[0], at(1, -20))
    fireEvent.pointerDown(picture, at(2, 20))
    fireEvent.pointerMove(picture, at(2, 60))
    fireEvent.pointerUp(picture, at(2, 60))
    fireEvent.pointerUp(hit[0], at(1, -20))
    fireEvent.click(hit[0], { detail: 1 })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('확인한 곳을 다시 누르면 요청 없이 결과를 연다', async () => {
    await openPlace([obj('1', { checked: true, result: { note: '합성 메모', evidenceRefs: [] } })])
    const { hit } = await hits()
    fireEvent.click(hit[0], { detail: 1 })
    expect(screen.getByRole('dialog')).toHaveTextContent('합성 메모')
    expect(screen.queryByRole('button', { name: '조사 확정' })).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('이름으로 고르기를 켜면 그림 위에 목록이 나오고 기기에 기억된다', async () => {
    localStorage.setItem('crimefile:text-investigate', '0')
    const first = await openPlace([obj('1')])
    fireEvent.click(screen.getByRole('button', { name: '이름으로 고르기' }))
    expect(screen.getByRole('list', { name: '오브젝트 목록' })).toHaveTextContent('합성 물건 1')
    first.view.unmount()
    await openPlace([obj('1')])
    expect(screen.getByRole('button', { name: '사진으로 고르기' })).toHaveAttribute('aria-pressed', 'true')
    const { picture } = await hits()
    const list = screen.getByRole('list', { name: '오브젝트 목록' })
    expect(list).toBeInTheDocument()
    expect(list.compareDocumentPosition(picture) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('그림을 불러오지 못하면 목록을 자동으로 보인다', async () => {
    localStorage.setItem('crimefile:text-investigate', '0')
    mockImageFetch(() => true)
    await openPlace([obj('1')])
    expect(await screen.findByRole('list', { name: '오브젝트 목록' })).toBeInTheDocument()
    expect(await screen.findByText('이미지를 불러오지 못했습니다. 목록에서도 고를 수 있습니다.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '이름으로 고르기' })).toHaveAttribute('aria-pressed', 'false')
  })
})

const role = (over: Partial<RoleCardDTO> = {}): RoleCardDTO => ({
  character: { id: 'c2', name: '인물2', age: 30, job: '교사', persona: '차분함', publicBio: '' },
  relationToVictim: '합성 피해자 관계 본문',
  relations: [
    { to: 'c1', text: '공개 본문', label: '동창', public: true },
    { to: 'c3', text: '비밀 본문', label: '빚', public: false },
  ],
  whereabouts: '원문 행적 20:15:30 복도',
  knownFacts: [], secrets: [], goal: '목표', actingNotes: '', privateUpdates: [], ...over,
})

async function openRole(r: RoleCardDTO, state: StateDTO, tab: string) {
  get.mockResolvedValue(r)
  const view = render(<RoleCard code="ABCD" token="t" state={state} />)
  fireEvent.click(await screen.findByRole('button', { name: '역할 열기' }))
  fireEvent.click(screen.getByRole('tab', { name: tab }))
  return view
}

describe('관계도', () => {
  const players = [
    makePlayer(1, { victimTie: '조카', publicRelations: [{ to: 'c3', text: '공개 설명', label: '동업' }] }),
    makePlayer(2),
    makePlayer(3, { victimTie: '이웃' }),
    makePlayer(4),
  ]

  it('전체 관계도는 피해자와 좌석 순 인물, 공개된 선만 같은 모양으로 그린다', () => {
    render(<PeoplePanel state={makeState({ players, victim: { name: '합성 피해자', intro: '합성 피해자 소개' } })} token="t" />)
    const map = screen.getByRole('group', { name: '전체 관계도' })
    expect(within(map).getAllByRole('button').map((b) => b.textContent!.slice(1))).toEqual(['합성 피해자', '참가자1(인물1)', '참가자2(인물2)', '참가자3(인물3)', '참가자4(인물4)'])
    expect(new Set([...map.querySelectorAll('button')].map((b) => b.className))).toEqual(new Set(['rm-node']))
    const lines = [...map.querySelectorAll('path')]
    expect(lines).toHaveLength(3)
    expect(new Set(lines.map((l) => l.getAttribute('class')))).toEqual(new Set(['rm-line']))
    expect(map.textContent).toContain('조카')
    expect(map.textContent).not.toContain('나만 봄')
    fireEvent.click(within(map).getByRole('button', { name: '합성 피해자 자세히 보기' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('합성 피해자 소개')
  })

  it('victim 이 없으면 "피해자"로 그리고 이름 첫 글자를 쓴다', () => {
    render(<PeoplePanel state={makeState()} token="t" />)
    const node = within(screen.getByRole('group', { name: '전체 관계도' })).getByRole('button', { name: '피해자 자세히 보기' })
    expect(node.textContent).toBe('피피해자')
  })

  it('개인 관계도는 역할을 연 동안에만 있고, 비공개 선에만 "나만 봄"을 붙인다', async () => {
    await openRole(role(), makeState({ players }), '관계')
    const map = screen.getByRole('group', { name: '내 관계도' })
    expect(map.querySelectorAll('path')).toHaveLength(3)
    const labels = [...map.querySelectorAll('.rm-label')].map((l) => l.textContent)
    expect(labels).toEqual(['나만 봄', '동창', '빚나만 봄'])
    expect(screen.getByRole('tabpanel').querySelector('.cf-badge--case')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '가리기' }))
    expect(screen.queryByRole('group', { name: '내 관계도' })).toBeNull()
  })
})

describe('행적 타임라인', () => {
  const players = [makePlayer(1, { publicName: '김가람' }), makePlayer(2), makePlayer(3, { publicName: '이나래' }), makePlayer(4)]

  it('met 이 있으면 그 인물, 없으면 본문에 나온 이름(성을 뺀 이름 포함)을 표시하고 눌러 펼친다', async () => {
    await openRole(
      role({ timeline: [{ time: '20:00', text: '가람과 마주쳤다', met: null }, { time: '21:00', text: '혼자 있었다', met: ['c3'] }] }),
      makeState({ players }),
      '행적',
    )
    fireEvent.click(screen.getByText('행적 진술 원문'))
    expect(await screen.findByText('20:15')).toBeInTheDocument()
    expect(screen.getByText('행적 진술 원문').parentElement).toHaveTextContent('원문 행적 20:15 복도')
    expect(screen.getByText('관련 인물: 김가람')).toBeInTheDocument()
    expect(screen.getByText('관련 인물: 이나래')).toBeInTheDocument()
    const head = screen.getByRole('button', { name: /20:00/ })
    expect(head).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(head)
    expect(head).toHaveAttribute('aria-expanded', 'true')
  })
})

describe('시각 표기', () => {
  it('초만 자르고 m:ss·"N초 후"는 그대로다', () => {
    expect(trimSeconds('21:05:33~21:10:00에 나감')).toBe('21:05~21:10에 나감')
    expect(trimSeconds('남은 1:30, 30초 후')).toBe('남은 1:30, 30초 후')
  })

  it('단서 화면은 분 단위를 유지하고, 초가 있던 글 묶음에는 "초 단위 보기"가 있고 원문을 다시 보인다', () => {
    const card = {
      ref: 'e', title: '합성 기록', type: 'record' as const, locationId: 'l', locationName: '가 방', acquiredRound: '수사 1', shared: false,
      content: { paragraphs: ['21:05:33 문이 열림'] },
    }
    const { container, unmount } = render(<EvidenceDetail card={card} token="t" />)
    expect(container.textContent).toContain('21:05 문이 열림')
    expect(container.textContent).not.toContain('21:05:33')
    expect(container.querySelector('.cf-time')!.textContent).toBe('21:05')
    expect(screen.queryByRole('button', { name: '초 단위 보기' })).toBeNull()
    const text = card.content.paragraphs[0]
    const group = render(<SecondsGroup source={text}><Tm text={text} /></SecondsGroup>)
    expect(group.container.textContent).toContain('21:05 문이 열림')
    fireEvent.click(screen.getByRole('button', { name: '초 단위 보기' }))
    expect(group.container.textContent).toContain('21:05:33 문이 열림')
    expect(container.textContent).not.toContain('21:05:33')
    group.unmount()
    unmount()
    render(<EvidenceDetail card={{ ...card, content: { paragraphs: ['21:05 문이 열림'] } }} token="t" />)
    expect(screen.queryByRole('button', { name: '초 단위 보기' })).toBeNull()
  })

  it('묶음 밖의 글도 초 없이 보이고, 역할 카드는 전환 하나를 쓴다', async () => {
    const { container, unmount } = render(<EvidenceBody card={{ title: 't', content: { lines: ['20:00:09 | 입장'] } }} token="t" />)
    expect(container.textContent).toContain('20:00')
    expect(container.textContent).not.toContain('20:00:09')
    unmount()
    await openRole(role(), makeState(), '행적')
    expect(screen.getByRole('tabpanel').textContent).toContain('원문 행적 20:15 복도')
    expect(screen.getAllByRole('button', { name: '초 단위 보기' })).toHaveLength(1)
  })

  it('타이머는 바뀌지 않는다', () => {
    const state = makeState({ phase: makePhase({ paused: true, pausedRemainingMs: 61_000, endsAt: null }) })
    const head = document.createElement('div')
    const time = document.createElement('div')
    time.className = 'gm-status__time'
    time.getBoundingClientRect = () => ({ bottom: -1 }) as DOMRect
    head.appendChild(time)
    const { container } = render(<MiniTimer state={state} clockOffset={0} head={head} />)
    act(() => { window.dispatchEvent(new Event('scroll')) })
    expect(container.querySelector('.gm-mini__time')!.textContent).toBe('1:01')
    expect(screen.queryByRole('button', { name: '초 단위 보기' })).toBeNull()
  })

  it('복구 코드 만료 시각은 시:분까지만이다', async () => {
    post.mockResolvedValue({ recoveryCode: 'ABCD-1234', expiresAt: new Date(2030, 0, 1, 13, 45, 59).getTime() })
    const { container } = render(<Recovery code="ABCD" token="t" />)
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '복구 코드 발급' })) })
    expect(container.textContent).toContain('01:45')
    expect(container.textContent).not.toContain(':59')
  })
})
