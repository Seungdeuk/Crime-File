import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { StateDTO } from '../api/types.ts'
import { parseRoute } from '../nav.ts'
import { EpisodeDetail } from './EpisodeDetail.tsx'
import { ErrorScreen } from './ErrorScreen.tsx'
import type { ErrorKind } from './ErrorScreen.tsx'
import { Home } from './Home.tsx'
import { Join } from './Join.tsx'
import { Lobby } from './Lobby.tsx'

const SCENARIOS = [
  { id: 'syn-location', episode: 1, title: '합성 사건', publicSynopsis: '공개 시놉시스', genres: ['추리'], difficulty: 2, estimatedMinutes: 60, supportedPlayers: [4, 5, 6], props: null, rules: null, hasPoster: true },
  { id: 'ep00', episode: 0, title: '프롤로그', publicSynopsis: '연습', genres: [], difficulty: 1, estimatedMinutes: { min: 20, max: 30 }, supportedPlayers: [4], props: null, rules: null },
]

type Handler = (url: string, init?: RequestInit) => { status?: number; body: unknown } | 'network'
let calls: { url: string; method: string; body: Record<string, unknown> | null }[] = []
function stubFetch(h: Handler) {
  calls = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, method: init?.method ?? 'GET', body: init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null })
    const r = h(url, init)
    if (r === 'network') throw new TypeError('x')
    const status = r.status ?? 200
    return { ok: status < 400, status, headers: new Headers(), json: async () => r.body } as Response
  }))
}
const err = (status: number, code: string, message = '실패') => ({ status, body: { error: { code, message } } })

beforeEach(() => { window.history.replaceState(null, '', '/') })
afterEach(() => { vi.unstubAllGlobals() })

describe('Home', () => {
  const base: Handler = (url) => {
    if (url === '/api/config') return { body: { publicBaseUrl: 'http://x.test' } }
    if (url === '/api/scenarios') return { body: SCENARIOS }
    return { body: {} }
  }
  it('uses poster image only when hasPoster, else typographic poster', async () => {
    stubFetch(base)
    const { container } = render(<Home />)
    await screen.findByText('합성 사건')
    const imgs = container.querySelectorAll('img[loading="lazy"]')
    expect(imgs.length).toBe(1)
    expect(imgs[0].getAttribute('src')).toBe('/api/scenarios/syn-location/poster')
    expect(screen.getByRole('img', { name: '프롤로그 표지' })).toBeInTheDocument()
  })
  it('뒤로가기로 홈이 복원되면 현재 입장 세션으로 이어하기를 갱신한다', async () => {
    stubFetch(base)
    render(<Home />)
    await screen.findByText('합성 사건')
    const key = 'crimefile:SYN123'
    try {
      localStorage.setItem(key, JSON.stringify({ token: 'test', playerId: 'p', seatNo: 1, at: Date.now() }))
      fireEvent(window, new Event('pageshow'))
      expect(screen.getByText('SYN123')).toBeInTheDocument()
      localStorage.removeItem(key)
      fireEvent(window, new Event('pageshow'))
      expect(screen.queryByText('SYN123')).not.toBeInTheDocument()
    } finally {
      localStorage.removeItem(key)
    }
  })
  it('공개 표지 실패 시 제목을 유지하고 게임 방법을 화면 이동 없이 확인한다', async () => {
    stubFetch(base)
    render(<Home />)
    const logo = screen.getByRole('img', { name: 'CRIME FILE' })
    fireEvent.error(logo)
    expect(screen.getByRole('heading', { name: 'CRIME FILE' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: '게임 방법' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('범인만 거짓말')
  })

  it('shows offline error with retry', async () => {
    stubFetch(() => 'network')
    render(<Home />)
    expect(await screen.findByText('서버에 연결할 수 없습니다')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '다시 시도' })).toBeInTheDocument()
  })
  it.each(['ab', 'ABCD', 'ABCDI2', 'ABCD23X'])('rejects invalid join code %s', async (code) => {
    stubFetch(base)
    render(<Home />)
    await userEvent.type(screen.getByLabelText('방 코드 (6자리)'), code)
    await userEvent.click(screen.getByRole('button', { name: '참가하기' }))
    expect(screen.getByRole('alert')).toHaveTextContent('방 코드는 6자리입니다.')
    expect(window.location.pathname).toBe('/')
  })
})

describe('EpisodeDetail', () => {
  const base: Handler = (url) => (url === '/api/scenarios' ? { body: SCENARIOS } : { body: {} })
  it('submits the create-room payload', async () => {
    stubFetch((u, i) => (u === '/api/rooms' && i?.method === 'POST' ? { status: 201, body: { roomCode: 'ABC123', token: 't', playerId: 'p', seatNo: 1 } } : base(u, i)))
    render(<EpisodeDetail id="syn-location" />)
    await screen.findByText('공개 시놉시스')
    await userEvent.click(screen.getByRole('radio', { name: /5명/ }))
    await userEvent.type(screen.getByLabelText('내 닉네임'), '  민수 ')
    await userEvent.click(screen.getByRole('button', { name: '방 만들기' }))
    await waitFor(() => expect(calls.some((c) => c.url === '/api/rooms')).toBe(true))
    const c = calls.find((x) => x.url === '/api/rooms')!
    expect(c.body).toMatchObject({ scenarioId: 'syn-location', players: 5, nickname: '민수' })
    await waitFor(() => expect(window.location.pathname).toBe('/r/ABC123'))
  })
  it('requires a nickname and shows the error on the field', async () => {
    stubFetch(base)
    render(<EpisodeDetail id="syn-location" />)
    await screen.findByText('공개 시놉시스')
    await userEvent.click(screen.getByRole('button', { name: '방 만들기' }))
    expect(screen.getByRole('alert')).toHaveTextContent('닉네임')
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
  })
  it('shows synopsis and players; unknown id shows not-found without the id', async () => {
    stubFetch(() => ({ body: SCENARIOS }))
    const { unmount } = render(<EpisodeDetail id="syn-location" />)
    expect(await screen.findByText('공개 시놉시스')).toBeInTheDocument()
    expect(screen.getByText('4/5/6인 · 60분')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: '난이도 중급' })).toHaveTextContent('★★★☆☆중급')
    expect(document.body).not.toHaveTextContent(/EP\.\s*\d/i)
    unmount()
    render(<EpisodeDetail id="secret-xyz" />)
    expect(await screen.findByText('에피소드를 찾을 수 없습니다')).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('secret-xyz')
  })
})

describe('난이도 한글 표기와 준비물·규칙 (D-10)', () => {
  const rich = [{ ...SCENARIOS[0], difficulty: 'beginner', props: ['스마트폰 한 대씩', '조용한 공간'], rules: ['서로의 화면을 보지 않습니다', 42, '  '] }]
  it('목록과 상세 모두 영문 난이도 대신 초급/중급/고급, 모르는 값은 미정', async () => {
    stubFetch((u) => (u === '/api/config' ? { body: { publicBaseUrl: '' } } : { body: [rich[0], { ...rich[0], id: 'b', title: '둘째', difficulty: 'intermediate' }, { ...rich[0], id: 'c', title: '셋째', difficulty: 'weird-x' }] }))
    const { container, unmount } = render(<Home />)
    await screen.findByText('합성 사건')
    expect(screen.getByRole('img', { name: '난이도 초급' })).toHaveTextContent('★★☆☆☆초급')
    expect(screen.getByRole('img', { name: '난이도 중급' })).toHaveTextContent('★★★☆☆중급')
    expect(screen.getByRole('img', { name: '난이도 미정' })).toHaveTextContent('미정')
    expect(container.textContent).not.toMatch(/beginner|intermediate|weird-x/)
    unmount()
  })
  it('상세 화면은 API 가 준 준비물·규칙(문자열만)을 보여 준다', async () => {
    stubFetch(() => ({ body: rich }))
    render(<EpisodeDetail id="syn-location" />)
    expect(await screen.findByText('스마트폰 한 대씩')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '준비물' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '진행 규칙' })).toBeInTheDocument()
    expect(screen.getByText('서로의 화면을 보지 않습니다')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: '난이도 초급' })).toHaveTextContent('★★☆☆☆초급')
    expect(document.body.textContent).not.toContain('42')
  })
  it('준비물·규칙이 없으면 해당 카드를 만들지 않는다', async () => {
    stubFetch(() => ({ body: SCENARIOS }))
    render(<EpisodeDetail id="syn-location" />)
    await screen.findByText('공개 시놉시스')
    expect(screen.queryByRole('heading', { name: '준비물' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: '진행 규칙' })).not.toBeInTheDocument()
  })
})

describe('routing', () => {
  it('keeps room route and adds episode route', () => {
    expect(parseRoute('/r/abc123')).toEqual({ name: 'room', code: 'ABC123' })
    expect(parseRoute('/episodes/ep00')).toEqual({ name: 'episode', id: 'ep00' })
    expect(parseRoute('/nope')).toEqual({ name: 'home' })
  })
})

describe('Join', () => {
  const noop = () => {}
  it('hides the join form when the room already started but keeps recovery', async () => {
    stubFetch(() => ({ body: { status: 'RUNNING', scenarioTitle: '합성 사건', targetPlayers: 4, joined: 4 } }))
    render(<Join code="ABC123" onSession={noop} />)
    await screen.findByText(/이미 게임이 시작된 방/)
    expect(screen.queryByRole('heading', { name: '참가하기' })).toBeNull()
    expect(screen.getByRole('heading', { name: '접속 복구' })).toBeInTheDocument()
  })
  it('shows the join form for a lobby room', async () => {
    stubFetch(() => ({ body: { status: 'LOBBY', scenarioTitle: '합성 사건', targetPlayers: 4, joined: 1 } }))
    render(<Join code="ABC123" onSession={noop} />)
    expect(await screen.findByRole('heading', { name: '참가하기' })).toBeInTheDocument()
    const summary = screen.getByText('접속 복구').closest('summary')!
    expect(summary.closest('details')).not.toHaveAttribute('open')
    await userEvent.click(summary)
    expect(screen.getByRole('button', { name: '복구하기' })).toBeVisible()
  })
  it('404 shows not-found screen without leaking the code', async () => {
    stubFetch(() => err(404, 'room_not_found', '방을 찾을 수 없습니다.'))
    render(<Join code="ABC123" onSession={noop} />)
    expect(await screen.findByText('방을 찾을 수 없습니다')).toBeInTheDocument()
    expect(document.body.textContent).not.toContain('ABC123')
  })
  it('malformed code length shows invalid-code screen', async () => {
    stubFetch(() => err(404, 'room_not_found'))
    render(<Join code="ABCD" onSession={noop} />)
    expect(await screen.findByText('올바르지 않은 방 코드입니다')).toBeInTheDocument()
  })
})

function lobbyState(over: { isHost: boolean; ready: boolean; canStart: boolean; others?: boolean }): StateDTO {
  const p = (id: string, n: number, host: boolean, ready: boolean) => ({ playerId: id, nickname: `P${n}`, seatNo: n, isHost: host, ready, connected: true })
  return {
    version: 1, serverTime: 0,
    room: { code: 'ABC123', status: 'LOBBY', scenarioTitle: '합성 사건', targetPlayers: 4 },
    you: { playerId: 'me', isHost: over.isHost, ready: over.ready, seatNo: 1, nickname: 'P1' },
    players: [p('me', 1, over.isHost, over.ready), p('o2', 2, !over.isHost, !!over.others)],
    canStart: over.canStart,
  } as unknown as StateDTO
}

describe('Lobby', () => {
  const props = { code: 'ABC123', token: 't', onState: () => {}, onLeft: () => {} }
  it('host: does not start before canStart, shows conditions', async () => {
    stubFetch(() => ({body:{}}))
    render(<Lobby {...props} state={lobbyState({ isHost: true, ready: false, canStart: false })} />)
    await new Promise(resolve => setTimeout(resolve, 10))
    expect(calls.some(c=>c.url.endsWith('/start'))).toBe(false)
    expect(screen.getByRole('button', { name: '역할 배정 준비 완료' })).toBeEnabled()
    expect(screen.getByText(/전원이 준비하면 자동으로/)).toBeInTheDocument()
    expect(screen.getAllByText('방장').length).toBeGreaterThan(0)
  })
  it('host: starts once when canStart; non-host cannot start', async () => {
    stubFetch(() => ({body:{}}))
    const { unmount } = render(<Lobby {...props} state={lobbyState({ isHost: true, ready: true, canStart: true })} />)
    await waitFor(()=>expect(calls.filter(c=>c.url.endsWith('/start'))).toHaveLength(1))
    expect(screen.getByRole('button', { name: '준비 취소' })).toBeInTheDocument()
    unmount()
    render(<Lobby {...props} state={lobbyState({ isHost: false, ready: true, canStart: true })} />)
    await new Promise(resolve => setTimeout(resolve, 10))
    expect(calls.filter(c=>c.url.endsWith('/start'))).toHaveLength(1)
    expect(screen.queryByRole('button', { name: '게임 시작' })).toBeNull()
    expect(screen.queryByRole('button', { name: '방장 넘기기' })).toBeNull()
  })
  it('ready toggle posts ready=true; host transfer needs inline confirmation', async () => {
    stubFetch(() => ({ body: {} }))
    render(<Lobby {...props} state={lobbyState({ isHost: true, ready: false, canStart: false })} />)
    await userEvent.click(screen.getByRole('button', { name: '역할 배정 준비 완료' }))
    await waitFor(() => expect(calls.find((c) => c.url.endsWith('/ready'))?.body).toMatchObject({ ready: true }))
    fireEvent.click(screen.getByRole('button', { name: '방장 넘기기' }))
    expect(calls.some((c) => c.url.endsWith('/transfer-host'))).toBe(false)
    await userEvent.click(screen.getByRole('button', { name: '넘기기' }))
    await waitFor(() => expect(calls.find((c) => c.url.endsWith('/transfer-host'))?.body).toMatchObject({ toPlayerId: 'o2' }))
  })
})

describe('ErrorScreen copy', () => {
  const kinds: ErrorKind[] = ['offline', 'room_not_found', 'room_expired', 'invalid_code', 'reconnecting', 'polling', 'aborted', 'closed', 'episode_not_found', 'generic']
  it.each(kinds)('%s has a title and no internal identifiers', (k) => {
    render(<ErrorScreen kind={k} />)
    const text = document.body.textContent ?? ''
    expect(screen.getByRole('heading').textContent!.length).toBeGreaterThan(3)
    expect(text).not.toMatch(/[a-z0-9]+-[a-z0-9-]+|\/api|ep0|scenario_|_id|undefined/i)
  })
})

describe('공개 사건 목록과 상세 소개', () => {
  const item = { ...SCENARIOS[0], id: 'syn-catalog', title: '완벽한 얼굴', episode: 2,
    supportedPlayers: [4], genres: ['범죄 추리', '심리 미스터리'], difficulty: 'advanced',
    estimatedMinutes: { min: 60, max: 90 } }

  it('같은 표지와 등급을 쓰고 목록·소개·오류 대체 화면에서 번호를 숨긴다', async () => {
    stubFetch((url) => ({ body: url === '/api/config' ? { publicBaseUrl: '' } : [item] }))
    const home = render(<Home />)
    const card = await screen.findByRole('link', { name: item.title })
    expect(card).toHaveAttribute('href', '/episodes/syn-catalog')
    expect(card).toHaveTextContent('병원 · 심리 미스터리')
    expect(card).toHaveTextContent('네 사람은 왜 모였을까?')
    expect(card).toHaveTextContent('4인 · 60~90분★★★☆☆')
    expect(card).not.toHaveTextContent('고급')
    expect(card).not.toHaveTextContent(/EP\.\s*\d|공개 시놉시스/i)
    const poster = card.querySelector('img')!.getAttribute('src')
    expect(poster).toMatch(/clinic-door.*\.webp/)
    home.unmount()
    render(<EpisodeDetail id={item.id} />)
    expect(await screen.findByRole('heading', { name: item.title })).toBeInTheDocument()
    expect(screen.getByText('공개 시놉시스')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: '난이도 중급' }).textContent).toBe('★★★☆☆')
    const img = screen.getByRole('img', { name: item.title + ' 포스터' })
    expect(img).toHaveAttribute('src', poster)
    fireEvent.error(img)
    expect(screen.getByRole('img', { name: item.title + ' 표지' })).toBeInTheDocument()
    expect(screen.getAllByText(item.title)).toHaveLength(1)
    expect(document.body).not.toHaveTextContent(/EP\.\s*\d/i)
    expect(calls.every(c => c.url === '/api/scenarios' || c.url === '/api/config')).toBe(true)
  })

  it('없는 선택 정보와 비공개 포스터는 표시하지 않는다', async () => {
    const sparse = { ...SCENARIOS[0], genres: [], difficulty: null, estimatedMinutes: null, hasPoster: false }
    stubFetch(() => ({ body: [sparse] }))
    render(<EpisodeDetail id={sparse.id} />)
    await screen.findByRole('heading', { name: sparse.title })
    expect(document.querySelector('.cf-case__tags, .cf-grade, .cf-poster img')).toBeNull()
    expect(screen.getByText('4/5/6인')).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/undefined|null|미정|EP\.\s*\d/i)
  })
})
