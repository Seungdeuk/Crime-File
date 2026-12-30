import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { ResultDTO, StateDTO, TruthDTO } from '../../../api/types.ts'
import { ResultPanel } from '../ResultPanel.tsx'
import { TruthPanel } from '../TruthPanel.tsx'
import { VotePanel } from '../VotePanel.tsx'

const post = vi.fn()
vi.mock('../../../api/client.ts', async (orig) => {
  const m = await orig<typeof import('../../../api/client.ts')>()
  return { ...m, post: (...a: unknown[]) => post(...a) }
})

function mkState(over: Partial<StateDTO> = {}): StateDTO {
  const ids = ['c1', 'c2', 'c3']
  return {
    version: 1,
    serverTime: 0,
    room: { code: 'ABCD', status: 'RUNNING', scenarioId: 's', scenarioTitle: 't', targetPlayers: 3 },
    you: { playerId: 'p1', seatNo: 1, nickname: '나', isHost: true, ready: true, characterId: 'c1' },
    players: ids.map((c, i) => ({
      playerId: `p${i + 1}`, seatNo: i + 1, nickname: `닉${i + 1}`, isHost: i === 0, ready: true, connected: true,
      characterId: c, publicName: `이름${i + 1}`, job: `직업${i + 1}`,
    })),
    phase: { roundIndex: 5, roundId: 'r', type: 'vote', title: '투표', mcText: '', durationSec: 60, stage: 'main', advanceMode: 'timer', paused: false },
    vote: { voteRound: 1, candidates: ['c1', 'c2', 'c3'], youVoted: false, votedCount: 1, total: 3 },
    ...over,
  }
}

const truth: TruthDTO = {
  motive: '동기텍스트', story: ['전말텍스트'], timeline: [{ time: '21:00', text: '타임라인텍스트' }],
  keyEvidence: [{ title: '증거제목', explanation: '증거해설텍스트' }],
  endings: [{ characterId: 'c2', text: '남엔딩텍스트' }, { characterId: 'c1', text: '내엔딩텍스트' }],
}

afterEach(() => { post.mockReset(); vi.unstubAllGlobals() })

describe('VotePanel', () => {
  const setup = (state = mkState()) => render(<VotePanel code="ABCD" token="t" state={state} onState={() => {}} refresh={() => {}} />)

  it('후보에 본인이 없고 기권이 있다', () => {
    setup()
    expect(screen.queryByLabelText('닉1(이름1) 선택')).toBeNull()
    expect(screen.getByLabelText('닉2(이름2) 선택')).toBeInTheDocument()
    expect(screen.getByLabelText('기권 선택')).toBeInTheDocument()
  })

  it('확정 전에는 호출하지 않고, 확정하면 target 으로 호출한다', async () => {
    post.mockResolvedValue({ state: mkState() })
    setup()
    fireEvent.click(screen.getByLabelText('닉2(이름2) 선택'))
    fireEvent.click(screen.getByRole('button', { name: '투표하기' }))
    expect(screen.getByText(/확정 후에는 변경할 수 없습니다/)).toBeInTheDocument()
    expect(post).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '투표 확정' }))
    await waitFor(() => expect(post).toHaveBeenCalledOnce())
    expect(post.mock.calls[0][0]).toBe('/rooms/ABCD/vote')
    expect(post.mock.calls[0][1]).toEqual({ target: 'c2' })
  })

  it('후보별로 동일한 사진 자리를 두고 개인 메모 확인으로 자동 지목하지 않는다', () => {
    const onOpenBoard = vi.fn()
    const { container } = render(
      <VotePanel code="ABCD" token="t" state={mkState()} onState={() => {}} refresh={() => {}} onOpenBoard={onOpenBoard} />,
    )
    expect(container.querySelectorAll('.vp-photo')).toHaveLength(2)
    fireEvent.click(screen.getByRole('button', { name: '내 메모 다시 보기' }))
    expect(onOpenBoard).toHaveBeenCalledOnce()
    expect(screen.queryByRole('radio', { checked: true })).toBeNull()
    expect(post).not.toHaveBeenCalled()
    fireEvent.click(container.querySelectorAll('.vp-photo')[1])
    expect(screen.getByLabelText('닉3(이름3) 선택')).toBeChecked()
    expect(screen.getByText('선택됨')).toBeVisible()
  })

  it('확정창이 열린 채로 재투표가 시작되면 이번 선택을 다시 확인해야 한다', () => {
    const { rerender } = setup()
    fireEvent.click(screen.getByLabelText('닉2(이름2) 선택'))
    fireEvent.click(screen.getByRole('button', { name: '투표하기' }))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    const next = mkState({ vote: { voteRound: 2, candidates: ['c2', 'c3'], youVoted: false, votedCount: 0, total: 3 } })
    rerender(<VotePanel code="ABCD" token="t" state={next} onState={() => {}} refresh={() => {}} />)
    fireEvent.click(screen.getByLabelText('닉3(이름3) 선택'))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('기권은 target null', async () => {
    post.mockResolvedValue({ state: mkState() })
    setup()
    fireEvent.click(screen.getByLabelText('기권 선택'))
    fireEvent.click(screen.getByRole('button', { name: '투표하기' }))
    fireEvent.click(screen.getByRole('button', { name: '투표 확정' }))
    await waitFor(() => expect(post).toHaveBeenCalled())
    expect(post.mock.calls[0][1]).toEqual({ target: null })
  })

  it('제출 후에는 내 선택과 N/M명만 보이고 누가 누구에게는 없다', () => {
    const s = mkState({ vote: { voteRound: 1, candidates: ['c2', 'c3'], youVoted: true, youTarget: 'c2', votedCount: 2, total: 3 } })
    const { container } = setup(s)
    expect(screen.getByText(/2 \/ 3명 제출/)).toBeInTheDocument()
    expect(container.textContent).toContain('이름2')
    expect(container.textContent).not.toContain('이름3')
    expect(screen.queryByRole('radio')).toBeNull()
  })

  it('동률 재투표는 서버가 준 후보만 보여 준다', () => {
    const s = mkState({ vote: { voteRound: 2, candidates: ['c2'], youVoted: false, votedCount: 0, total: 3 } })
    setup(s)
    expect(screen.getByLabelText('닉2(이름2) 선택')).toBeInTheDocument()
    expect(screen.queryByLabelText('닉3(이름3) 선택')).toBeNull()
    expect(screen.getByText(/동률/, { selector: '.cf-banner' })).toBeInTheDocument()
  })

  it('재투표 시 본인과 후보가 아닌 사람의 사진은 요청하지 않는다', async () => {
    const imageRequest = vi.fn().mockResolvedValue(new Response(null, { status: 404 }))
    vi.stubGlobal('fetch', imageRequest)
    const state = mkState({ vote: { voteRound: 2, candidates: ['c1', 'c2'], youVoted: false, votedCount: 0, total: 3 } })
    state.players.forEach((player, i) => { player.portrait = { url: '/api/assets/synthetic-' + i } })
    setup(state)
    await waitFor(() => expect(imageRequest).toHaveBeenCalledOnce())
    expect(imageRequest).toHaveBeenCalledWith('/api/assets/synthetic-1', {
      headers: { Authorization: 'Bearer t' }, cache: 'no-store',
    })
    expect(screen.getByLabelText('닉2(이름2) 선택')).toBeEnabled()
  })

  it('이전 라운드 선택은 재투표에서 초기화된다', () => {
    const { rerender } = setup()
    fireEvent.click(screen.getByLabelText('닉2(이름2) 선택'))
    const s2 = mkState({ vote: { voteRound: 2, candidates: ['c2', 'c3'], youVoted: false, votedCount: 0, total: 3 } })
    rerender(<VotePanel code="ABCD" token="t" state={s2} onState={() => {}} refresh={() => {}} />)
    expect(screen.getByRole('button', { name: '대상을 선택하세요' })).toBeDisabled()
  })
})

describe('ResultPanel step 별 렌더링', () => {
  const base: ResultDTO = { step: 0, final: false }
  const r = (result: ResultDTO) => render(<ResultPanel state={mkState()} result={result} />)
  const counts = [{ characterId: 'c2', count: 2 }]

  it('step 0: 아무 정답도 없다', () => {
    const { container } = r(base)
    expect(container.textContent).toContain('개표를 시작')
    expect(container.textContent).not.toContain('실제 범인')
    expect(container.textContent).not.toContain('검거')
  })
  it('step 1: 득표만, ballots 있으면 누가 누구에게', () => {
    const { container } = r({ ...base, step: 1, counts, ballots: [{ voterId: 'c1', targetId: 'c2' }] })
    expect(container.textContent).toContain('2표')
    expect(container.textContent).toContain('누가 누구에게')
    expect(container.textContent).not.toContain('지목된 인물')
  })
  it('step 1: ballots 없으면 누가 누구에게 없음', () => {
    const { container } = r({ ...base, step: 1, counts })
    expect(container.textContent).not.toContain('누가 누구에게')
  })
  it('step 2: 지목됨, 범인 없음', () => {
    const { container } = r({ ...base, step: 2, counts, accusedId: 'c2' })
    expect(container.textContent).toContain('지목된 인물')
    expect(container.textContent).not.toContain('실제 범인')
  })
  it('step 3: 범인 공개, 승패 없음', () => {
    const { container } = r({ ...base, step: 3, counts, accusedId: 'c2', culpritId: 'c3' })
    expect(container.textContent).toContain('실제 범인')
    expect(container.textContent).not.toContain('검거 결과')
  })
  it('step 4: 승패, 아직 사건 종결 도장 없음', () => {
    const { container } = r({ ...base, step: 4, counts, culpritId: 'c3', winner: 'suspects' })
    expect(container.textContent).toContain('검거 성공')
    expect(container.querySelector('[data-stamp]')).toBeNull()
  })
  it('서버가 최종 해설을 보낸 뒤에만 바로가기를 표시한다', () => {
    const { unmount } = r({ ...base, step: 4, counts, culpritId: 'c3', winner: 'suspects' })
    expect(screen.queryByRole('button', { name: '사건 해설 바로가기' })).toBeNull()
    unmount()
    r({ step: 5, final: true, counts, culpritId: 'c3', winner: 'culprit', truth })
    expect(screen.getByRole('button', { name: '사건 해설 바로가기' })).toBeVisible()
  })
  it('FINISHED: 사건 종결 도장', () => {
    const { container } = r({ step: 5, final: true, counts, culpritId: 'c3', winner: 'culprit' })
    expect(container.textContent).toContain('검거 실패')
    expect(container.querySelector('[data-stamp="사건 종결"]')).not.toBeNull()
  })
})

describe('TruthPanel 순차 표시', () => {
  const t = () => render(<TruthPanel token="t" state={mkState()} truth={truth} />)

  it('긴 전말은 한 장씩 읽고 목차로 이동하며 전체 보기에는 모든 문단이 남는다', () => {
    render(<TruthPanel token="t" state={mkState()} truth={{ ...truth, story: ['첫 문단', '둘째 문단', '셋째 문단'] }} />)
    expect(screen.getByText('첫 문단')).toBeVisible()
    expect(screen.queryByText('둘째 문단')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '다음: 사건 전말 2 / 3' }))
    expect(screen.getByText('둘째 문단')).toBeVisible()
    expect(screen.queryByText('동기텍스트')).toBeNull()
    fireEvent.change(screen.getByRole('combobox', { name: '해설 목차' }), { target: { value: '5' } })
    expect(screen.getByText('내엔딩텍스트')).toBeVisible()
    expect(screen.queryByText('셋째 문단')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '한 번에 모두 보기' }))
    for (const text of ['첫 문단', '둘째 문단', '셋째 문단']) expect(screen.getByText(text)).toBeVisible()
  })

  it('처음에는 동기·전말만, 뒤 단계는 DOM 에 없다', () => {
    const { container } = t()
    expect(container.textContent).toContain('동기텍스트')
    expect(container.innerHTML).not.toContain('타임라인텍스트')
    expect(container.innerHTML).not.toContain('증거해설텍스트')
    expect(container.innerHTML).not.toContain('내엔딩텍스트')
    expect(container.innerHTML).not.toContain('남엔딩텍스트')
  })

  it('다음 단계 버튼으로 차례로 열리고 내 엔딩이 먼저 온다', () => {
    const { container } = t()
    fireEvent.click(screen.getByRole('button', { name: /다음: 전체 타임라인/ }))
    expect(container.textContent).toContain('타임라인텍스트')
    expect(container.innerHTML).not.toContain('증거해설텍스트')
    fireEvent.click(screen.getByRole('button', { name: /다음: 증거별 해설/ }))
    fireEvent.click(screen.getByRole('button', { name: /다음: 캐릭터별 엔딩/ }))
    const txt = container.textContent ?? ''
    expect(txt.indexOf('내엔딩텍스트')).toBeGreaterThan(-1)
    expect(txt.indexOf('내엔딩텍스트')).toBeLessThan(txt.indexOf('남엔딩텍스트'))
    expect(screen.getByText('내 엔딩')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /다음/ })).toBeNull()
  })

  it('한 번에 모두 보기', () => {
    const { container } = t()
    fireEvent.click(screen.getByRole('button', { name: '한 번에 모두 보기' }))
    expect(container.textContent).toContain('남엔딩텍스트')
  })

  it('한 장만 열고 이전 버튼으로 돌아가며 해설 페이지 위치를 알려 준다', () => {
    const { container } = t()
    expect(screen.getByText('해설 1 / 4')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '다음: 전체 타임라인' }))
    expect(screen.getByText('해설 2 / 4')).toBeInTheDocument()
    expect(container.querySelectorAll('.rs-section')).toHaveLength(1)
    expect(screen.queryByText('동기텍스트')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '이전' }))
    expect(screen.getByText('동기텍스트')).toBeVisible()
    expect(screen.queryByText('타임라인텍스트')).toBeNull()
  })

  it('분명한 한 손가락 좌우 스와이프만 처리하고 세로 스크롤과 전체 보기를 보호한다', () => {
    t()
    const swipe = (dx: number, dy: number) => {
      const target = screen.getByRole('article', { name: '사건의 진상' })
      fireEvent.touchStart(target, { touches: [{ clientX: 180, clientY: 225 }] })
      fireEvent.touchEnd(target, { touches: [], changedTouches: [{ clientX: 180 + dx, clientY: 225 + dy }] })
    }
    swipe(-60, 140)
    expect(screen.getByText('해설 1 / 4')).toBeInTheDocument()
    swipe(-105, 4)
    expect(screen.getByText('해설 2 / 4')).toBeInTheDocument()
    swipe(105, 0)
    expect(screen.getByText('해설 1 / 4')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '한 번에 모두 보기' }))
    swipe(-120, 0)
    expect(screen.getByText('전체 해설')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: '한 장씩 보기' }))
    expect(screen.getByText('해설 1 / 4')).toBeInTheDocument()
  })

  it('이미지 없는 시나리오도 정상', () => {
    t()
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('reduced-motion 이면 즉시 전체 표시', () => {
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: true, media: q, addEventListener() {}, removeEventListener() {} }))
    const { container } = t()
    expect(container.textContent).toContain('남엔딩텍스트')
    expect(container.textContent).toContain('증거해설텍스트')
    expect(screen.queryByRole('button', { name: /다음/ })).toBeNull()
  })
})
