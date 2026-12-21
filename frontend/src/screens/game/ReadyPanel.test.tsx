import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { RoundReadyDTO } from '../../api/types.ts'
import { makePhase, makeState } from '../../test/gameState.ts'
import { ReadyPanel } from './ReadyPanel.tsx'

const post = vi.fn()
vi.mock('../../api/client.ts', async (orig) => ({ ...(await orig<typeof import('../../api/client.ts')>()), post: (...a: unknown[]) => post(...a) }))

const members = (readyIds: string[]): RoundReadyDTO['members'] =>
  ['c1', 'c2', 'c3', 'c4'].map((id) => ({ characterId: id, ready: readyIds.includes(id), connected: id !== 'c4' }))

function setup(opts: { you: boolean; ready: string[]; paused?: boolean; charges?: number; type?: string }) {
  const state = makeState({
    phase: makePhase({ type: opts.type ?? 'role_read', roundIndex: 3, advanceMode: 'all_ready', paused: opts.paused ?? false }),
    roundReady: { you: opts.you, count: opts.ready.length, total: 4, members: members(opts.ready) },
    investigation: opts.charges != null ? { mode: 'location', chargesTotal: 3, chargesLeft: opts.charges, locations: [] } : null,
  })
  const onState = vi.fn()
  render(<ReadyPanel code="ABCD" token="t" state={state} onState={onState} refresh={vi.fn()} />)
  return { onState }
}

describe('ReadyPanel', () => {
  beforeEach(() => post.mockReset().mockResolvedValue({ state: makeState() }))

  it('renders nothing for timer rounds', () => {
    const state = makeState()
    const { container } = render(<ReadyPanel code="A" token="t" state={state} onState={vi.fn()} refresh={vi.fn()} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('shows count/total and per-member state with text', () => {
    setup({ you: false, ready: ['c1'], type: 'discussion' })
    expect(screen.getByText(/동의 1 \/ 4명/)).toBeInTheDocument()
    const list = screen.getByRole('list', { name: '참가자별 동의 상태' })
    expect(list.querySelectorAll('li')).toHaveLength(4)
    expect(screen.getByText('접속 끊김')).toBeInTheDocument()
    expect(screen.getAllByText('대기 중')).toHaveLength(3)
  })

  it('역할 숙지에서는 구버전 서버가 명단을 보내도 합계만 표시한다', () => {
    setup({ you: false, ready: ['c1'] })
    expect(screen.getByText('현재 1/4')).toBeInTheDocument()
    expect(document.querySelector('.gm-ready-list')).toBeNull()
    expect(screen.queryByText('접속 끊김')).toBeNull()
  })

  it('ready click posts roundIndex and applies the returned state', async () => {
    const { onState } = setup({ you: false, ready: [] })
    fireEvent.click(screen.getByRole('button', { name: '역할 확인 완료' }))
    await waitFor(() => expect(onState).toHaveBeenCalled())
    expect(post).toHaveBeenCalledWith('/rooms/ABCD/round/ready', { roundIndex: 3 }, 't')
  })

  it('cancel click posts roundIndex to unready', async () => {
    setup({ you: true, ready: ['c2'] })
    fireEvent.click(screen.getByRole('button', { name: '동의 취소' }))
    await waitFor(() => expect(post).toHaveBeenCalled())
    expect(post).toHaveBeenCalledWith('/rooms/ABCD/round/unready', { roundIndex: 3 }, 't')
  })

  it('announces all-ready completion', () => {
    setup({ you: true, ready: ['c1', 'c2', 'c3', 'c4'] })
    expect(screen.getByText(/전원 동의 완료/)).toBeInTheDocument()
  })

  it('warns that investigation charges do not carry over', () => {
    setup({ you: false, ready: [], charges: 2 })
    expect(screen.getByText(/남은 조사 기회 2회는 다음 라운드로 이월되지 않습니다/)).toBeInTheDocument()
  })

  it('disables both buttons while paused', () => {
    setup({ you: false, ready: [], paused: true })
    expect(screen.getByRole('button', { name: '역할 확인 완료' })).toBeDisabled()
    expect(screen.getByText(/일시정지 중에는 동의하거나 취소할 수 없습니다/)).toBeInTheDocument()
  })

  it('disables cancel while paused', () => {
    setup({ you: true, ready: ['c2'], paused: true })
    expect(screen.getByRole('button', { name: '동의 취소' })).toBeDisabled()
  })

  it('동의 문구가 통일되어 있다: 제목 "다음 단계로 진행", 버튼은 단계 이름/"동의 취소"', () => {
    setup({ you: false, ready: [] })
    expect(screen.getByRole('heading', { name: '다음 단계로 진행' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: '다음 단계로 진행' })).toHaveAttribute('id', 'ready-panel')
    expect(screen.getByRole('button', { name: '역할 확인 완료' })).toHaveTextContent('역할 확인 완료')
    cleanup()
    setup({ you: true, ready: [] })
    expect(screen.getByRole('button', { name: '동의 취소' })).toHaveTextContent('동의 취소')
  })
})
