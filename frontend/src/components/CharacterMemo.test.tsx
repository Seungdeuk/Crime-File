import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client.ts'
import { DEBOUNCE_MS, NOTE_MAX } from '../hooks/useBoard.ts'
import { makePlayer, makeState } from '../test/gameState.ts'
import { BoardProvider } from './BoardContext.tsx'
import { CharacterMemo } from './CharacterMemo.tsx'

const api = vi.hoisted(() => ({ getBoard: vi.fn(), saveNote: vi.fn() }))
vi.mock('../api/board.ts', () => api)

const record = (note: string, noteRev = 3) => ({ note, noteRev, starred: [] })
const flush = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })
function mount(token = 'owner', finished = false) {
  const state = makeState()
  if (finished) state.room.status = 'FINISHED'
  return render(
    <BoardProvider code="ABCD" token={token} state={state}>
      <CharacterMemo player={makePlayer(1)} />
      <CharacterMemo player={makePlayer(2)} />
    </BoardProvider>,
  )
}
async function open(n = 1) {
  fireEvent.click(screen.getByRole('button', { name: `참가자${n}(인물${n}) 내 메모` }))
  await flush()
}
const field = (n = 1) => screen.getByRole('textbox', { name: `참가자${n}(인물${n}) 인물 메모` })
const type = (value: string, n = 1) => fireEvent.change(field(n), { target: { value } })

describe('인물별 개인 메모', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    api.getBoard.mockReset().mockResolvedValue(record('자유 기록'))
    api.saveNote.mockReset().mockImplementation(async (_code, _token, note, revision) => record(note, revision + 1))
  })
  afterEach(() => vi.useRealTimers())

  it('열기 전에는 요청하지 않고, 인물 구획을 열어도 기록 자체는 수정하지 않는다', async () => {
    mount()
    await flush()
    expect(api.getBoard).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '참가자1(인물1) 내 메모' }))
    expect(screen.queryByRole('textbox')).toBeNull()
    await flush()
    expect(field()).toHaveValue('')
    await open(2)
    await flush(DEBOUNCE_MS)
    expect(api.getBoard).toHaveBeenCalledTimes(1)
    expect(api.getBoard).toHaveBeenCalledWith('ABCD', 'owner')
    expect(api.saveNote).not.toHaveBeenCalled()
  })

  it('서로 다른 인물을 빠르게 편집해도 전체 메모와 다른 구획을 보존해 한 번 저장한다', async () => {
    mount()
    await open()
    type('한 줄')
    await open(2)
    type('비교할 질문', 2)
    type('확인할 것\n두 번째 줄')
    await flush(DEBOUNCE_MS - 1)
    expect(api.saveNote).not.toHaveBeenCalled()
    await flush(1)
    const expected = '자유 기록\n\n[1번 · 인물1]\n│ 확인할 것\n│ 두 번째 줄\n\n[2번 · 인물2]\n│ 비교할 질문'
    expect(api.saveNote).toHaveBeenCalledTimes(1)
    expect(api.saveNote).toHaveBeenCalledWith('ABCD', 'owner', expected, 3, false)
    expect(field(2)).toHaveValue('비교할 질문')
  })

  it('저장한 본인 세션에서만 복원되며 다른 참가자 메모는 표시하지 않는다', async () => {
    const notes = new Map<string, string>()
    api.getBoard.mockImplementation(async (_code, token) => record(notes.get(token) ?? ''))
    api.saveNote.mockImplementation(async (_code, token, note) => {
      notes.set(token, note)
      return record(note, 4)
    })
    const first = mount('guest')
    await open()
    type('나만 보는 기록')
    await flush(DEBOUNCE_MS)
    first.unmount()
    const host = mount('host')
    await open()
    expect(field()).toHaveValue('')
    host.unmount()
    mount('guest', true)
    await open()
    expect(field()).toHaveValue('나만 보는 기록')
    expect(field()).toHaveAttribute('readonly')
    expect(api.saveNote).toHaveBeenCalledTimes(1)
  })

  it('입력량에 제목과 인용 줄을 포함하고 한도를 넘을 때 원문을 자르지 않는다', async () => {
    const heading = '[1번 · 인물1]\n│ '
    const trailing = '\n' + '가'.repeat(NOTE_MAX - heading.length - 2)
    api.getBoard.mockResolvedValue(record(heading + '안' + trailing))
    mount()
    await open()
    type('안녕')
    expect(screen.getByRole('alert')).toHaveTextContent('한도')
    expect(field()).toHaveValue('안')
    type('끝')
    await flush(DEBOUNCE_MS)
    expect(api.saveNote).toHaveBeenCalledWith('ABCD', 'owner', heading + '끝' + trailing, 3, false)
  })

  it.each(['[1번 · 인물1]\n본문', '[1번 · 인물1]\n│ 원문\n[1번 · 인물1]\n│ 중복'])('기존 구획이 모호하면 편집을 차단한다 %#', async note => {
    api.getBoard.mockResolvedValue(record(note))
    mount()
    await open()
    expect(screen.getByRole('alert')).toHaveTextContent('전체 메모')
    expect(screen.queryByRole('textbox')).toBeNull()
    expect(api.saveNote).not.toHaveBeenCalled()
  })

  it('다른 기기와 충돌하면 자동 덮어쓰기를 멈추고 직접 선택할 때만 기존 기록을 복원한다', async () => {
    api.getBoard.mockResolvedValueOnce(record('')).mockResolvedValue(record('[1번 · 인물1]\n│ 기존 기록', 4))
    api.saveNote.mockRejectedValueOnce(new ApiError(409, 'note_conflict', '충돌'))
    mount()
    await open()
    type('초안')
    await flush(DEBOUNCE_MS * 3)
    expect(field()).toHaveValue('초안')
    expect(api.saveNote).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: '서버 기록 불러오기' }))
    expect(field()).toHaveValue('기존 기록')
  })
})
