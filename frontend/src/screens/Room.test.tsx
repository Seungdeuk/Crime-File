import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { RoomLoadError } from '../hooks/useRoomState.ts'
import { makePhase, makeState } from '../test/gameState.ts'
import { Room } from './Room.tsx'

const hook = vi.hoisted(() => ({ value: {} as Record<string, unknown> }))
vi.mock('../hooks/useRoomState.ts', async (orig) => ({
  ...(await orig<typeof import('../hooks/useRoomState.ts')>()),
  useRoomState: () => hook.value,
}))
vi.mock('./Started.tsx', () => ({ Started: () => <div>진행 화면</div> }))
vi.mock('./Lobby.tsx', () => ({ Lobby: () => <div>대기실</div> }))
vi.mock('../api/session.ts', () => ({ clearSession: vi.fn() }))

const retry = vi.fn()
function setHook(over: Record<string, unknown>) {
  hook.value = { state: null, status: 'connecting', clockOffset: 0, applyState: vi.fn(), refresh: vi.fn(), loadError: null, retry, ...over }
}
const view = () => render(<Room code="ABCD" session={{ token: 't', playerId: 'p', seatNo: 1 }} onAuthLost={vi.fn()} />)

describe('Room 오류 화면 (MED7)', () => {
  beforeEach(() => {
    retry.mockReset()
    window.history.replaceState(null, '', '/r/ABCD')
  })

  it.each<[RoomLoadError, string]>([
    ['room_not_found', '방을 찾을 수 없습니다'],
    ['room_expired', '만료된 방입니다'],
    ['offline', '서버에 연결할 수 없습니다'],
    ['reconnecting', '다시 연결하는 중입니다'],
  ])('상태가 없고 %s 이면 스켈레톤이 아니라 안내 화면(재시도·홈)을 보여 준다', (kind, title) => {
    setHook({ loadError: kind })
    view()
    expect(screen.getByText(title)).toBeInTheDocument()
    expect(screen.queryByText('방 정보를 불러오는 중')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '다시 시도' }))
    expect(retry).toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '처음 화면으로' }))
    expect(window.location.pathname).toBe('/')
  })

  it('방이 열려 있던 중 사라져도(404/410) 열려 있던 화면 대신 안내 화면', () => {
    setHook({ state: makeState({ phase: makePhase() }), loadError: 'room_expired', status: 'polling' })
    view()
    expect(screen.getByText('만료된 방입니다')).toBeInTheDocument()
    expect(screen.queryByText('진행 화면')).not.toBeInTheDocument()
  })

  it('이미 상태가 있으면 일시적 네트워크 오류는 화면을 가리지 않는다', () => {
    setHook({ state: makeState(), loadError: 'offline', status: 'reconnecting' })
    view()
    expect(screen.getByText('진행 화면')).toBeInTheDocument()
  })

  it('정상일 때는 스켈레톤(로딩) → 진행 화면, 진행 중에는 연결됨 배너를 그리지 않는다', () => {
    setHook({ state: null })
    const { unmount } = view()
    expect(screen.getByText('방 정보를 불러오는 중')).toBeInTheDocument()
    unmount()
    setHook({ state: makeState(), status: 'connected' })
    view()
    expect(screen.getByText('진행 화면')).toBeInTheDocument()
    expect(screen.queryByText('연결됨')).not.toBeInTheDocument()
  })

  it('진행 중 연결 문제가 있으면 배너로 알린다', () => {
    setHook({ state: makeState(), status: 'polling' })
    view()
    expect(screen.getByText(/몇 초마다 화면을 갱신/)).toBeInTheDocument()
  })
})
