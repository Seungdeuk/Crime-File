import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EvidenceCardDTO, StateDTO, TruthDTO } from '../api/types.ts'
import { makePhase, makePlayer, makeState } from '../test/gameState.ts'
import { Started } from './Started.tsx'

/**
 * Phase 4 Security (프런트 DOM 스포일러·이미지 규율). 구현 테스트를 재사용하지 않고 실제 하위 패널(결과·투표·증거함)을 렌더한다.
 * 검사 대상은 `document.body.innerHTML` 전체(hidden·display:none·aria-hidden 포함).
 * 모든 값은 합성이다.
 */

const ROLE = {
  character: { id: 'c2', name: '김합성', age: 30, job: '교사', persona: '차분', publicBio: '' },
  relationToVictim: '동료',
  relations: [],
  whereabouts: '집',
  knownFacts: [],
  secrets: ['MYSECRET_ONLY_ME'],
  goal: '목표',
  actingNotes: '',
  privateUpdates: [],
}
const BOARD = { note: '', noteRev: 0, suspectId: null, starred: [] }

interface Call {
  url: string
  headers: Record<string, string>
}
let calls: Call[] = []
let assetFail = false

function installFetch() {
  calls = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: { headers?: Record<string, string> }) => {
      calls.push({ url, headers: { ...(init?.headers ?? {}) } })
      const hdr = (type: string | null) => ({ get: (): string | null => type })
      const ok = (body: unknown) => ({ ok: true, status: 200, headers: hdr('application/json'), json: async () => body })
      if (url.includes('/assets/')) {
        if (assetFail)
          return { ok: false, status: 404, headers: hdr('application/json'), blob: async () => new Blob(), json: async () => ({}) }
        return { ok: true, status: 200, headers: hdr('image/png'), blob: async () => new Blob(['x'], { type: 'image/png' }) }
      }
      if (url.endsWith('/me/role')) return ok(ROLE)
      if (url.endsWith('/me/board')) return ok(BOARD)
      return { ok: false, status: 404, headers: hdr(null), json: async () => ({ error: { code: 'not_found', message: '없음' } }) }
    }),
  )
  URL.createObjectURL = vi.fn(() => 'blob:mock')
  URL.revokeObjectURL = vi.fn()
}

class IO {
  cb: (e: { isIntersecting: boolean }[]) => void
  constructor(cb: (e: { isIntersecting: boolean }[]) => void) {
    this.cb = cb
    ios.push(this)
  }
  observe() {}
  unobserve() {}
  disconnect() {}
}
let ios: IO[] = []
const showAll = () => act(() => ios.forEach((o) => o.cb([{ isIntersecting: true }])))

function mount(state: StateDTO) {
  const props = { code: 'ABCD', token: 'TOKEN_SECRET_VALUE', onState: vi.fn(), refresh: vi.fn(), clockOffset: 0 }
  const u = render(<Started {...props} state={state} />)
  return { ...u, props, again: (s: StateDTO) => u.rerender(<Started {...props} state={s} />) }
}
const html = () => document.body.innerHTML
/** class 속성(레이아웃용 이름)을 뺀 마크업: 속성값·텍스트의 문자열만 검사한다. */
const htmlNoClass = () => html().replace(/ class="[^"]*"/g, '')

function players5() {
  return [1, 2, 3, 4, 5].map((n) => makePlayer(n, { publicName: `인물${n}`, job: `직업${n}`, age: 20 + n }))
}
function base(over: Partial<StateDTO> = {}): StateDTO {
  return makeState({
    players: players5(),
    room: { code: 'ABCD', status: 'RUNNING', scenarioId: 'syn-sec', scenarioTitle: '합성 사건', targetPlayers: 5 },
    ...over,
  })
}

beforeEach(() => {
  ios = []
  assetFail = false
  installFetch()
  vi.stubGlobal('IntersectionObserver', IO)
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('결과 단계별 스포일러 (서버가 준 만큼만 DOM 에)', () => {
  const truth: TruthDTO = {
    motive: 'ZMOTIVE_MARK',
    story: ['ZSTORY_MARK'],
    timeline: [{ time: '10:00', text: 'ZTIMELINE_MARK' }],
    keyEvidence: [{ title: 'ZKEYEV_TITLE', explanation: 'ZKEYEV_EXPL' }],
    endings: [{ characterId: 'c2', text: 'ZENDING_MARK_C2' }, { characterId: 'c4', text: 'ZENDING_MARK_C4' }],
  }
  const result = (step: number, over = {}) => ({ step, final: false, ...over })
  // 진범 c4(인물4) 는 득표 목록에 없다. 지목 c3(인물3).
  const stage = (step: number): StateDTO => {
    const r: Record<string, unknown> = result(step)
    if (step >= 1) r.counts = [{ characterId: 'c3', count: 3 }, { characterId: 'c5', count: 1 }]
    if (step >= 2) r.accusedId = 'c3'
    if (step >= 3) r.culpritId = 'c4'
    if (step >= 4) r.winner = 'culprit'
    return base({ room: { code: 'ABCD', status: 'RESULT', scenarioId: 'syn-sec', scenarioTitle: '합성 사건', targetPlayers: 5 }, phase: null, result: r as never })
  }

  it('step 0: 어떤 결과 필드도 보이지 않는다', () => {
    mount(stage(0))
    const h = html()
    for (const s of ['인물3', '인물4', '인물5', '3표', '1표', '실제 범인', '지목된 인물', '검거 성공', '검거 실패', '성공', '실패', 'ZMOTIVE_MARK'])
      expect(h, s).not.toContain(s)
    expect(h).toContain('개표를 시작합니다')
  })

  it('step 1: 득표만. 지목·범인·승패 없음, 진범 이름은 DOM 어디에도 없음', () => {
    mount(stage(1))
    const h = html()
    expect(h).toContain('인물3')
    expect(h).toContain('3표')
    for (const s of ['인물4', '실제 범인', '지목된 인물', '검거', '진범', 'rs-culprit', 'ZMOTIVE_MARK']) expect(h, s).not.toContain(s)
    expect(h).not.toContain('누가 누구에게')
  })

  it('step 2: 지목은 보이되 범인·승패는 없다', () => {
    mount(stage(2))
    const h = html()
    expect(h).toContain('지목된 인물')
    for (const s of ['인물4', '실제 범인', '검거 성공', '검거 실패', '진범']) expect(h, s).not.toContain(s)
  })

  it('step 3: 범인은 보이되 승패는 없다', () => {
    mount(stage(3))
    const h = html()
    expect(h).toContain('실제 범인')
    expect(h).toContain('인물4')
    for (const s of ['검거 성공', '검거 실패', 'ZMOTIVE_MARK']) expect(h, s).not.toContain(s)
  })

  it('step 4: 승패는 보이되 동기·전말은 없다 (FINISHED 전)', () => {
    mount(stage(4))
    const h = html()
    expect(h).toContain('검거 실패')
    for (const s of ['ZMOTIVE_MARK', 'ZSTORY_MARK', 'ZTIMELINE_MARK', 'ZKEYEV', 'ZENDING_MARK', '사건의 진상']) expect(h, s).not.toContain(s)
  })

  it('FINISHED: 진상은 한 단계씩만 DOM 에 (아직 열리지 않은 단계는 숨김 DOM 도 없다), 전환은 사용자 행동으로만', () => {
    const s = stage(4)
    s.room.status = 'FINISHED'
    s.result = { ...(s.result as object), final: true, truth } as never
    mount(s)
    const h = html()
    expect(h).toContain('ZMOTIVE_MARK')
    for (const t of ['ZTIMELINE_MARK', 'ZKEYEV_EXPL', 'ZENDING_MARK_C4']) expect(h, t).not.toContain(t)
  })

  it('RESULT 에서 폴링이 한 단계 앞선 상태를 받아도 그 이전 상태 렌더가 미래 정보를 만들지 않는다 (재렌더 시퀀스)', () => {
    const u = mount(stage(1))
    expect(html()).not.toContain('인물4')
    u.again(stage(2))
    expect(html()).not.toContain('인물4')
    u.again(stage(3))
    expect(html()).toContain('인물4')
  })
})

describe('투표', () => {
  const voteState = (youVoted: boolean, target?: string | null): StateDTO =>
    base({
      phase: makePhase({ type: 'vote', title: '투표', roundId: 'r-vote' }),
      vote: { voteRound: 1, candidates: ['c1', 'c2', 'c3', 'c4', 'c5'], youVoted, youTarget: target, votedCount: youVoted ? 3 : 2, total: 5 },
    })

  it('본인은 후보에 표시되지 않고, 임시 지목이나 타인 선택은 없다', () => {
    mount(voteState(false))
    expect(html()).not.toContain('참가자2(인물2) 선택')
    expect(screen.queryByRole('radio', { name: /인물2/ })).toBeNull() // c2 = 나
    expect(html()).toContain('참가자3(인물3) 선택')
    expect(html()).toContain('2 / 5명 제출')
  })

  it('제출 후: 내 선택과 제출 수만. 타인 선택·집계·득표 없음', () => {
    mount(voteState(true, 'c3'))
    const h = html()
    expect(h).toContain('인물3')
    expect(h).toContain('3 / 5명 제출')
    for (const s of ['인물1', '인물4', '인물5', '3표', '1표', '→', '누가 누구에게']) expect(h, s).not.toContain(s)
  })

  it('제출 후 기권은 기권으로만 표시', () => {
    mount(voteState(true, null))
    expect(html()).toContain('기권')
    expect(html()).not.toContain('인물3')
  })
})

describe('증거 카드와 이미지', () => {
  const card: EvidenceCardDTO = {
    ref: 'e0123456789abcdef',
    title: '메모',
    type: 'text',
    locationId: 'atrium',
    locationName: '로비',
    acquiredRound: 'r-inv1',
    content: { paragraphs: ['본문 문단'] },
    shared: false,
  }
  const imgCard: EvidenceCardDTO = {
    ...card,
    ref: 'e1111111111111111',
    title: '사진',
    type: 'image',
    content: { image: { url: '/api/rooms/ABCD/assets/evidence/e1111111111111111', alt: '사진 대체 텍스트' }, transcript: '판독' },
  }
  const withEv = (): StateDTO =>
    base({
      phase: makePhase({ type: 'discussion', title: '토론', roundId: 'r-talk1' }),
      evidence: { mine: [card, imgCard], shared: [], places: [] },
    })

  it('증거 카드에 kind/importance/ID/파일 경로 문자열이 없다', async () => {
    mount(withEv())
    fireEvent.click(screen.getByRole('tab', { name: /증거함/ }))
    await waitFor(() => expect(screen.getAllByText(/메모|사진/).length).toBeGreaterThan(0))
    const h = htmlNoClass().toLowerCase()
    for (const s of ['kind', 'importance', 'decisive', 'red_herring', 'macguffin', 'pointsto', 'mandatory', 'availablerounds', 'private/', '.png', 'ev-', 'importance'])
      expect(h, s).not.toContain(s)
    // 모든 증거 카드는 같은 구조의 클래스·속성을 쓴다 (분류별 data 속성 없음)
    expect(document.querySelectorAll('[data-kind],[data-importance],[data-category]').length).toBe(0)
  })

  it('이미지 실패 문구는 일반 문구뿐이고 alt/aria-label/title/본문 어디에도 URL·ref·경로가 없다', async () => {
    assetFail = true
    const s = base({ images: { briefing: { url: '/api/rooms/ABCD/assets/briefing', alt: '브리핑 이미지' } }, phase: makePhase({ type: 'briefing', roundId: 'r-brief' }) })
    mount(s)
    await showAll()
    await waitFor(() => expect(screen.getAllByText(/이미지를 불러오지 못했습니다/).length).toBeGreaterThan(0))
    const attrs = Array.from(document.querySelectorAll('[alt],[aria-label],[title]')).map(
      (e) => `${e.getAttribute('alt') ?? ''}|${e.getAttribute('aria-label') ?? ''}|${e.getAttribute('title') ?? ''}`,
    )
    const text = document.body.textContent ?? ''
    for (const blob of [...attrs, text]) {
      for (const bad of ['/api/', 'assets', 'briefing', '.png', 'private', 'e0123', 'TOKEN_SECRET_VALUE', '404', 'not_found'])
        expect(blob, bad).not.toContain(bad)
    }
    expect(html()).not.toContain('TOKEN_SECRET_VALUE')
  })

  it('비공개 이미지 요청은 Authorization(Bearer) 가 붙은 fetch 로만 나가고, <img src> 는 blob 뿐이며 <link>/배경 url() 이 없다', async () => {
    const s = base({
      images: { briefing: { url: '/api/rooms/ABCD/assets/briefing', alt: 'b' }, siteMap: { url: '/api/rooms/ABCD/assets/sitemap', alt: 's' } },
      phase: makePhase({ type: 'briefing', roundId: 'r-brief' }),
    })
    mount(s)
    await showAll()
    await waitFor(() => expect(calls.some((c) => c.url.includes('/assets/'))).toBe(true))
    for (const c of calls.filter((c) => c.url.includes('/assets/'))) {
      expect(c.url.startsWith('/api/rooms/ABCD/assets/')).toBe(true)
      expect(c.headers.Authorization).toBe('Bearer TOKEN_SECRET_VALUE')
    }
    for (const img of Array.from(document.querySelectorAll('img'))) {
      expect(img.getAttribute('src') ?? '', 'img src').toMatch(/^(blob:|data:)/)
      expect(img.getAttribute('srcset')).toBeNull()
    }
    expect(document.querySelectorAll('link[rel=preload],link[rel=prefetch],link[rel=preconnect]').length).toBe(0)
    expect(html()).not.toMatch(/url\(\s*['"]?\/api\//)
    expect(document.querySelectorAll('picture,source,video,audio,iframe,embed,object').length).toBe(0)
  })

  it('화면에 보이기 전에는 지연 이미지(장소 미리보기 등)를 요청하지 않는다', async () => {
    const s = base({
      phase: makePhase({ type: 'investigation', roundId: 'r-inv1', title: '조사' }),
      investigation: {
        mode: 'location', chargesTotal: 2, chargesLeft: 2,
        locations: [{ id: 'atrium', name: '로비', description: 'd', image: { url: '/api/rooms/ABCD/assets/locprev/atrium', alt: 'a' }, visited: false }],
      },
    })
    mount(s)
    await act(async () => {})
    // IntersectionObserver 가 아직 아무 요소도 보이지 않는다고 알리지 않은 동안에는 locprev 요청이 없다
    expect(calls.filter((c) => c.url.includes('/locprev/')).length).toBe(0)
    await showAll()
    await waitFor(() => expect(calls.some((c) => c.url.includes('/locprev/atrium'))).toBe(true))
  })

  it('원본 토큰은 DOM 에 나타나지 않는다 (모든 화면)', () => {
    mount(withEv())
    expect(html()).not.toContain('TOKEN_SECRET_VALUE')
  })
})
