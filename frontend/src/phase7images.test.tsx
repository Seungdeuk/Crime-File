import { act, fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearSession, saveSession } from './api/session.ts'
import type { EvidenceRecordItemDTO, StateDTO, TruthDTO } from './api/types.ts'
import { GameImage } from './components/GameImage.tsx'
import { IMAGE_CACHE_MAX, clearImageCache } from './components/imageCache.ts'
import { useAuthImage } from './components/useAuthImage.ts'
import { Room } from './screens/Room.tsx'
import { TruthPanel } from './screens/game/TruthPanel.tsx'
import { mockImageFetch, mockIntersectionObserver } from './test/imageMocks.ts'
import { makePlayer, makeState } from './test/gameState.ts'

/** Phase 7 추가 요구: 이미지 메모리 캐시, 종료 후 결과 화면. 모든 값은 합성이다. */

const room = vi.hoisted(() => ({ state: null as unknown }))
vi.mock('./hooks/useRoomState.ts', () => ({
  useRoomState: () => ({ state: room.state, status: 'connected', clockOffset: 0, applyState: () => {}, refresh: () => {}, loadError: null, retry: () => {} }),
}))
vi.mock('./screens/Lobby.tsx', () => ({ Lobby: () => <div>대기실</div> }))
vi.mock('./screens/Started.tsx', () => ({ Started: () => <div>게임</div> }))

let made = 0
let revoked: string[] = []
function stubImages(fail?: (url: string) => boolean) {
  const m = mockImageFetch(fail)
  made = 0
  revoked = []
  URL.createObjectURL = vi.fn(() => `blob:${++made}`)
  URL.revokeObjectURL = vi.fn((u: string) => void revoked.push(u))
  return m
}
afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
})

/** 훅을 한 번 띄워 그림을 받은 뒤 닫는다. 받은(또는 캐시의) object URL 을 돌려준다. */
async function view(url: string, token = 't') {
  const h = renderHook(() => useAuthImage(url, token))
  await waitFor(() => expect(h.result.current.loading).toBe(false))
  const out = h.result.current.objectUrl
  h.unmount()
  return out
}

describe('이미지 메모리 캐시', () => {
  it('같은 토큰+URL 은 다시 받지 않고, 첫 렌더부터 보여 준다. 요청은 no-store 다', async () => {
    const { calls, fetch } = stubImages()
    const first = await view('/api/a')
    expect(fetch).toHaveBeenCalledWith('/api/a', { headers: { Authorization: 'Bearer t' }, cache: 'no-store' })
    const again = renderHook(() => useAuthImage('/api/a', 't'))
    expect(again.result.current.objectUrl).toBe(first)
    expect(calls).toHaveLength(1)
    expect(revoked).toEqual([])
    expect(localStorage.length + sessionStorage.length).toBe(0)
  })

  it('토큰이 다르면 섞이지 않는다', async () => {
    const { calls } = stubImages()
    const mine = await view('/api/a', 't1')
    const other = await view('/api/a', 't2')
    expect(other).not.toBe(mine)
    expect(calls).toHaveLength(2)
  })

  it('404·권한 오류는 캐시하지 않는다', async () => {
    let deny = true
    const { calls } = stubImages(() => deny)
    expect(await view('/api/a')).toBeNull()
    deny = false
    expect(await view('/api/a')).not.toBeNull()
    expect(calls).toHaveLength(2)
  })

  it('상한을 넘으면 오래 안 쓴 것부터 해제하고(LRU), 보이는 중인 것은 남긴다', async () => {
    const { calls } = stubImages()
    const shown = renderHook(() => useAuthImage('/api/shown', 't'))
    await waitFor(() => expect(shown.result.current.objectUrl).not.toBeNull())
    const oldest = await view('/api/0')
    const second = await view('/api/1')
    await view('/api/0') // 다시 써서 최근 것이 된다
    for (let i = 2; i < IMAGE_CACHE_MAX; i++) await view(`/api/${i}`)
    expect(revoked).toEqual([second])
    expect(revoked).not.toContain(oldest)
    expect(revoked).not.toContain(shown.result.current.objectUrl)
    const before = calls.length
    await view('/api/1')
    expect(calls.length).toBe(before + 1)
  })

  it('비우면 모두 해제하고, 화면에 남은 그림은 다시 받는다', async () => {
    const { calls } = stubImages()
    const shown = renderHook(() => useAuthImage('/api/a', 't'))
    await waitFor(() => expect(shown.result.current.objectUrl).toBe('blob:1'))
    act(() => clearImageCache())
    expect(revoked).toEqual(['blob:1'])
    await waitFor(() => expect(shown.result.current.objectUrl).toBe('blob:2'))
    expect(calls).toHaveLength(2)
  })

  it('화면에 보이기 전에는 여전히 받지 않는다 (캐시에 있어도 쓰지 않는다)', async () => {
    const { calls } = stubImages()
    await view('/api/a')
    const io = mockIntersectionObserver()
    render(<GameImage image={{ url: '/api/b', alt: '나중 그림' }} token="t" />)
    render(<GameImage image={{ url: '/api/a', alt: '받은 그림' }} token="t" />)
    expect(calls).toHaveLength(1)
    expect(screen.queryByRole('img', { name: '받은 그림' })).toBeNull()
    act(() => io.show())
    await waitFor(() => expect(calls).toHaveLength(2))
    expect(screen.getByRole('img', { name: '받은 그림' })).toBeInTheDocument()
  })

  it('세션 삭제와 토큰 변경(복구)에서 비운다. 같은 토큰을 다시 저장하면 남긴다', async () => {
    stubImages()
    saveSession('ABCD', { token: 't', playerId: 'p', seatNo: 1 })
    await view('/api/a')
    saveSession('ABCD', { token: 't', playerId: 'p', seatNo: 1 })
    expect(revoked).toEqual([])
    saveSession('ABCD', { token: 'new', playerId: 'p', seatNo: 1 })
    expect(revoked).toEqual(['blob:1'])
    await view('/api/a', 'new')
    clearSession('ABCD')
    expect(revoked).toEqual(['blob:1', 'blob:2'])
  })

  const roomState = (status: string): StateDTO =>
    makeState({ room: { code: 'ABCD', status, scenarioId: 's', scenarioTitle: '합성', targetPlayers: 4 } })
  const session = { token: 't', playerId: 'p', seatNo: 1 }
  const ui = (code = 'ABCD') => <Room code={code} session={session} onAuthLost={() => {}} />

  it.each(['FINISHED', 'ABORTED'])('방 상태가 %s 로 바뀌면 비운다', async (to) => {
    stubImages()
    room.state = roomState('RUNNING')
    const r = render(ui())
    await view('/api/a')
    r.rerender(ui())
    expect(revoked).toEqual([])
    room.state = roomState(to)
    r.rerender(ui())
    expect(revoked).toEqual(['blob:1'])
  })

  it('방 화면을 떠나거나 다른 방으로 가면 비운다', async () => {
    stubImages()
    room.state = roomState('RUNNING')
    const r = render(ui())
    await view('/api/a')
    r.rerender(ui('EFGH'))
    expect(revoked).toEqual(['blob:1'])
    await view('/api/a')
    r.unmount()
    expect(revoked).toEqual(['blob:1', 'blob:2'])
  })
})

describe('종료 후 결과 화면', () => {
  beforeEach(() => stubImages())
  const items: EvidenceRecordItemDTO[] = Array.from({ length: 26 }, (_, i) => ({
    ref: `ref${i}`,
    title: `기록 ${i}번`,
    type: 'text',
    locationName: i % 2 ? '창고' : '복도',
    rounds: ['조사'],
    status: i < 3 ? 'missed' : 'shared',
    content: { paragraphs: [`내용${i}끝`] },
    explanation: `풀이${i}끝`,
    links: [],
  }))
  const truth: TruthDTO = {
    motive: '동기',
    story: [],
    timeline: [],
    keyEvidence: [],
    endings: [],
    characterSecrets: Array.from({ length: 6 }, (_, i) => ({ characterId: `c${i + 1}`, secrets: [`속사정${i}`], relationships: [], notes: [] })),
    evidenceRecord: { total: 26, found: 23, autoRevealed: 0, missed: 3, items },
  }
  const show = () => {
    const players = Array.from({ length: 6 }, (_, i) => makePlayer(i + 1))
    const u = render(<TruthPanel token="t" state={makeState({ players })} truth={truth} />)
    fireEvent.click(screen.getByRole('button', { name: '한 번에 모두 보기' }))
    return u
  }
  const list = () => screen.getByRole('list', { name: '전체 증거 목록' })
  const expanded = () => within(list()).queryAllByRole('button', { expanded: true }).length

  it('증거는 기본 접힘이고 모두 펼치기/접기가 있으며, 해설은 펼친 항목 안에 있다', () => {
    const { container } = show()
    expect(within(list()).getAllByRole('listitem')).toHaveLength(26)
    expect(expanded()).toBe(0)
    expect(container.textContent).not.toContain('풀이0끝')
    fireEvent.click(screen.getByRole('button', { name: '모두 펼치기' }))
    expect(expanded()).toBe(26)
    expect(screen.getByText('풀이0끝').closest('li')).toHaveTextContent('기록 0번')
    fireEvent.click(screen.getByRole('button', { name: '모두 접기' }))
    expect(expanded()).toBe(0)
  })

  it('상태(미발견)와 장소로 함께 거른다', () => {
    show()
    fireEvent.click(screen.getByRole('radio', { name: /미발견/ }))
    expect(within(list()).getAllByRole('listitem')).toHaveLength(3)
    fireEvent.change(screen.getByRole('combobox', { name: '장소별 거르기' }), { target: { value: '창고' } })
    expect(within(list()).getAllByRole('listitem')).toHaveLength(1)
    expect(list()).toHaveTextContent('기록 1번')
  })

  it('긴 목록에는 위로 돌아가기가 있고, 짧으면 없다', () => {
    show()
    const up = screen.getByRole('button', { name: '목록 맨 위로' })
    fireEvent.click(up)
    expect(document.activeElement).toHaveClass('rec-top')
    fireEvent.click(screen.getByRole('radio', { name: /미발견/ }))
    expect(screen.queryByRole('button', { name: '목록 맨 위로' })).toBeNull()
  })

  it('인물 6명의 비밀은 접어 두고, 하나씩 또는 모두 펼친다', () => {
    const { container } = show()
    const people = () => [...container.querySelectorAll<HTMLDetailsElement>('details.rs-person')]
    expect(people()).toHaveLength(6)
    expect(people().some((d) => d.open)).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: '인물 모두 펼치기' }))
    expect(people().every((d) => d.open)).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: '인물 모두 접기' }))
    expect(people().some((d) => d.open)).toBe(false)
  })
})
