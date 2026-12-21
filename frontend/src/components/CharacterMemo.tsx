import { useContext, useId, useRef, useState } from 'react'
import type { PlayerDTO } from '../api/types.ts'
import { playerLabel } from '../game/names.ts'
import { cleanNote, NOTE_MAX, type BoardHook, type SaveStatus } from '../hooks/useBoard.ts'
import { Banner, Button } from '../ui/index.tsx'
import { BoardCtx } from './boardCtx.ts'
import { useKeepVisible } from './useKeepVisible.ts'
import './characterMemo.css'

const quote = '│ '
const status: Record<SaveStatus, string> = {
  idle: '자동 저장',
  dirty: '입력 중…',
  saving: '저장 중…',
  saved: '저장됨',
  conflict: '전체 메모 변경 충돌',
  error: '저장 실패 · 자동 재시도 중',
}

// 인용 줄만 편집한다. 제목이 모호할 때는 편집하지 않고 원문을 보존한다.
function section(note: string, heading: string) {
  const lines = note.split('\n')
  const start = lines.indexOf(heading)
  if (start === -1) return { before: (note ? note + '\n\n' : '') + heading + '\n', value: '', after: '' }
  if (lines.lastIndexOf(heading) !== start || !lines[start + 1]?.startsWith(quote)) return null
  let end = start + 1
  while (lines[end]?.startsWith(quote)) end++
  return {
    before: lines.slice(0, start + 1).join('\n') + '\n',
    value: lines.slice(start + 1, end).map(line => line.slice(quote.length)).join('\n'),
    after: end < lines.length ? '\n' + lines.slice(end).join('\n') : '',
  }
}

function MemoEditor({ board, writable, player }: { board: BoardHook; writable: boolean; player: PlayerDTO }) {
  const ref = useRef<HTMLTextAreaElement>(null)
  const keep = useKeepVisible(ref)
  const [warning, setWarning] = useState('')
  if (board.loadError) return (
    <Banner tone="warn" role="alert">
      메모를 불러오지 못했습니다. <Button small onClick={board.reload}>다시 불러오기</Button>
    </Banner>
  )
  if (!board.loaded) return <p role="status">개인 메모를 불러오는 중…</p>

  const heading = `[${player.seatNo}번 · ${player.publicName}]`
  const part = section(board.note, heading)
  if (!part || cleanNote(heading) !== heading || /[\r\n]/.test(heading)) {
    return <p role="alert">인물 구획을 구분할 수 없습니다. 증거함의 전체 메모에서 확인하세요.</p>
  }

  function edit(value: string) {
    if (!part || !writable) return
    const next = part.before + value.split('\n').map(line => quote + line).join('\n') + part.after
    // 전체 메모의 뒤쪽 내용이 길이 제한이나 정규화로 손상되지 않게 한다.
    if (next.length > NOTE_MAX) return setWarning('전체 메모 한도를 초과합니다. 내용을 줄여 주세요.')
    if (cleanNote(next) !== next) return setWarning('저장할 수 없는 문자가 있습니다. 전체 메모를 확인하세요.')
    setWarning('')
    board.setNote(next)
  }

  return (
    <>
      <textarea
        ref={ref}
        aria-label={`${playerLabel(player)} 인물 메모`}
        value={part.value}
        onChange={e => edit(e.currentTarget.value)}
        onFocus={keep.onFocus}
        onBlur={keep.onBlur}
        readOnly={!writable}
        rows={3}
        placeholder={writable ? '이 인물에게 물어볼 내용을 적어 두세요.' : '작성한 메모가 없습니다.'}
      />
      <div className="cm-foot">
        <span role="status">{writable ? status[board.saveStatus] : '읽기 전용'}</span>
        <span>전체 메모 {board.note.length}/{NOTE_MAX}</span>
      </div>
      {warning && <p role="alert">{warning}</p>}
      {writable && board.saveStatus === 'error' && <Button small onClick={board.retrySave}>지금 다시 저장</Button>}
      {writable && board.saveStatus === 'conflict' && (
        <Banner tone="warn" role="alert">
          <p>다른 기기에서 전체 메모를 바꿨습니다. 선택은 다른 인물과 자유 메모에도 적용됩니다.</p>
          <Button small onClick={board.takeServer}>서버 기록 불러오기</Button>
          <Button small onClick={board.keepMine}>지금 쓴 내용으로 덮어쓰기</Button>
        </Banner>
      )}
    </>
  )
}

export function CharacterMemo({ player }: { player: PlayerDTO }) {
  const ctx = useContext(BoardCtx)
  const [open, setOpen] = useState(false)
  const region = useId()
  if (!ctx || !player.characterId || !player.publicName) return null
  return (
    <div className="cm-note">
      <Button small aria-expanded={open} aria-controls={region} aria-label={`${playerLabel(player)} 내 메모`} onClick={() => {
        if (!open) ctx.want()
        setOpen(!open)
      }}>
        {open ? '내 메모 접기' : '내 메모'}
      </Button>
      <div id={region} hidden={!open}>
        {open && <MemoEditor board={ctx.board} writable={ctx.writable} player={player} />}
      </div>
    </div>
  )
}
