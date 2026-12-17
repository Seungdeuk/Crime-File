import { useContext, useEffect, useRef, type RefObject } from 'react'
import type { EvidenceCardDTO } from '../api/types.ts'
import { MEMO_MAX, type EvidenceMemos, type MemoStatus } from '../hooks/useEvidenceMemos.ts'
import { BoardCtx } from './boardCtx.ts'
import { useKeepVisible } from './useKeepVisible.ts'
import { useSavedToast } from './useSavedToast.ts'
import './board.css'

const MEMO_TEXT: Record<MemoStatus, string> = {
  idle: '자동 저장됩니다',
  dirty: '입력 중...',
  saving: '저장 중...',
  saved: '저장됨',
  error: '저장하지 못했습니다',
}

export function MemoField({ card, memos, readOnly, disabled }: { card: EvidenceCardDTO; memos: EvidenceMemos; readOnly: boolean; disabled: boolean }) {
  const ref = useRef<HTMLTextAreaElement>(null)
  const keep = useKeepVisible(ref as RefObject<HTMLElement | null>)
  const text = memos.textOf(card.ref)
  const status = memos.statusOf(card.ref)
  const error = memos.errorOf(card.ref)
  const toast = useSavedToast(status === 'saved')
  return (
    <div className="eb-memo">
      <label>
        <span className="eb-memo-label">내 메모</span>
        <textarea
          ref={ref}
          className="eb-textarea eb-memo-input"
          value={text}
          onChange={(e) => {
            toast.edit()
            memos.set(card.ref, e.target.value)
          }}
          onFocus={() => {
            toast.focus()
            keep.onFocus()
          }}
          onBlur={() => {
            toast.blur()
            keep.onBlur()
          }}
          maxLength={MEMO_MAX}
          rows={3}
          readOnly={readOnly}
          disabled={disabled}
          aria-label={`${card.title} 내 메모`}
        />
      </label>
      <div className="eb-note-foot">
        <span className={`eb-status eb-status--${status}`} role="status">
          {MEMO_TEXT[status]}
          {error ? ` (${error})` : ''}
        </span>
        <span className="muted">
          {text.length}/{MEMO_MAX}
        </span>
      </div>
    </div>
  )
}

/** 증거함 밖(조사 결과 시트)에서 쓰는 메모 입력. 게임 화면의 공용 기록이 없으면 그리지 않는다. */
export function BoardMemo({ card }: { card: EvidenceCardDTO }) {
  const ctx = useContext(BoardCtx)
  const want = ctx?.want
  useEffect(() => want?.(), [want])
  if (!ctx) return null
  return <MemoField card={card} memos={ctx.board.memos} readOnly={!ctx.writable} disabled={!ctx.board.loaded} />
}
