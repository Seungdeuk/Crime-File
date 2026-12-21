import { playerLabel } from '../game/names.ts'
import { useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from 'react'
import type { EvidenceCardDTO, StateDTO } from '../api/types.ts'
import { shareEvidence } from '../api/board.ts'
import { errorMessage } from '../api/client.ts'
import { NOTE_MAX, useBoard, type SaveStatus } from '../hooks/useBoard.ts'
import type { EvidenceMemos } from '../hooks/useEvidenceMemos.ts'
import { PuzzleList } from '../screens/game/PuzzleList.tsx'
import { PuzzleSheet } from '../screens/game/PuzzleSheet.tsx'
import { Badge, Banner, Button, Card, Icon, Marker, Sheet, Tabs } from '../ui/index.tsx'
import { useIsPhone } from '../ui/useIsPhone.ts'
import { BoardCtx } from './boardCtx.ts'
import { MemoField } from './MemoField.tsx'
import { useKeepVisible } from './useKeepVisible.ts'
import { useSavedToast } from './useSavedToast.ts'
import { EvidenceDetail } from './EvidenceDetail.tsx'
import { InvestigationLog } from './InvestigationLog.tsx'
import { searchText } from './evidenceUtils.ts'
import { ShareSheet } from './ShareSheet.tsx'
import { Tm } from '../ui/TimeText.tsx'
import { NameText } from '../ui/NameHighlight.tsx'
import './board.css'

export interface EvidenceBoardProps {
  code: string
  token: string
  state: StateDTO
  /** 퍼즐 정답·힌트 응답의 상태를 반영한다. 없으면 방의 실시간 갱신에 맡긴다. */
  onState?: (s: StateDTO) => void
  refresh?: () => void
  onStale?: (stale: boolean) => void
}

const noop = () => {}

type Filter = 'all' | 'starred' | 'shared'

const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: '전체' },
  { id: 'starred', label: '중요(별표)' },
  { id: 'shared', label: '공개' },
]

const STATUS_TEXT: Record<SaveStatus, string> = {
  idle: '자동 저장됩니다',
  dirty: '입력 중...',
  saving: '저장 중...',
  saved: '저장됨',
  conflict: '다른 기기에서 바뀐 메모가 있습니다',
  error: '저장하지 못했습니다. 연결되면 자동으로 다시 시도합니다',
}

function EvidenceItem({
  card,
  index,
  token,
  starred,
  canStar,
  isNew,
  canShare,
  sharing,
  onStar,
  onAskShare,
  memos,
  memoReadOnly,
  memoDisabled,
}: {
  card: EvidenceCardDTO
  index: number
  token: string
  starred: boolean
  canStar: boolean
  isNew: boolean
  canShare: boolean
  sharing: boolean
  onStar: () => void
  onAskShare: () => void
  memos: EvidenceMemos
  memoReadOnly: boolean
  memoDisabled: boolean
}) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const toggleRef = useRef<HTMLButtonElement>(null)
  // 폰에서는 목록을 밀지 않고 바텀 시트로 연다.
  const phone = useIsPhone()
  const close = useCallback(() => setOpen(false), [])
  const fold = () => {
    setOpen(false)
    toggleRef.current?.focus({ preventScroll: true })
    toggleRef.current?.scrollIntoView?.({ block: 'center' })
  }
  const body = open && (
    <>
      <EvidenceDetail card={card} token={token} />
      {canShare && !card.shared && (
        <div className="eb-actions">
          <Button small onClick={onAskShare} disabled={sharing}>
            <Icon name="eye" size={18} /> 공용 증거함에 공개
          </Button>
        </div>
      )}
      <MemoField card={card} memos={memos} readOnly={memoReadOnly} disabled={memoDisabled} />
    </>
  )
  return (
    <li className={`eb-item${isNew ? ' eb-item--new' : ''}`}>
      <div className="eb-item-head">
        <button ref={toggleRef} type="button" className="eb-item-toggle" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen((o) => !o)}>
          <Marker>{index + 1}</Marker>
          <span className="eb-item-text">
            <span className="eb-item-title"><Tm text={card.title} /></span>
            <span className="eb-item-meta">
              발견 장소 <NameText text={card.locationName} /> · 획득 라운드 {card.acquiredRound}
            </span>
            {(isNew || card.shared || memos.textOf(card.ref)) && (
              <span className="eb-item-badges">
                {isNew && <Badge tone="host">이번 라운드 획득</Badge>}
                {card.shared && <Badge tone="ok">공개됨</Badge>}
                {memos.textOf(card.ref) && <Badge>메모 있음</Badge>}
              </span>
            )}
          </span>
        </button>
        <button
          type="button"
          className="eb-star"
          aria-pressed={starred}
          aria-label={starred ? `${card.title} 내 별표 해제` : `${card.title} 내 별표 표시`}
          onClick={onStar}
          disabled={!canStar}
        >
          <Icon name="star" size={22} />
          <span aria-hidden="true">내 표시</span>
        </button>
      </div>
      <div id={panelId} hidden={!open || phone} className="eb-detail">
        {!phone && body}
        {!phone && open && (
          <Button small block tone="ghost" onClick={fold} aria-label={`${card.title} 접기`}>접기</Button>
        )}
      </div>
      {phone && (
        <Sheet open={open} onClose={close} title={card.title}>
          {body}
        </Sheet>
      )}
    </li>
  )
}

export default function EvidenceBoard({ code, token, state, onState = noop, refresh = noop, onStale }: EvidenceBoardProps) {
  const status = state.room.status
  const active = status === 'RUNNING' || status === 'RESULT' || status === 'FINISHED'
  const canWrite = status === 'RUNNING' || status === 'RESULT'
  // 게임 화면 안에서는 공용 기록을 쓰고, 단독으로 쓰일 때만 직접 불러온다.
  const common = useContext(BoardCtx)
  const own = useBoard(code, token, active && !common, canWrite)
  const board = common?.board ?? own
  const want = common?.want
  useEffect(() => want?.(), [want])
  const [filter, setFilter] = useState<Filter>('all')
  const [query, setQuery] = useState('')
  const [place, setPlace] = useState('')
  const [round, setRound] = useState('')
  const [shareError, setShareError] = useState<string | null>(null)
  const [sharingRef, setSharingRef] = useState<string | null>(null)
  const [shareTarget, setShareTarget] = useState<EvidenceCardDTO | null>(null)
  const [justShared, setJustShared] = useState<ReadonlySet<string>>(new Set())
  const noteRef = useRef<HTMLTextAreaElement>(null)
  const keep = useKeepVisible(noteRef)
  const noteToast = useSavedToast(board.saveStatus === 'saved')

  const mine = state.evidence?.mine
  const shared = state.evidence?.shared
  const q = query.trim().toLowerCase()
  const roundTitle = status === 'RUNNING' ? (state.phase?.title ?? null) : null

  const mineList = useMemo(() => (mine ?? []).map((c) => (justShared.has(c.ref) ? { ...c, shared: true } : c)), [mine, justShared])
  const sharedList = shared ?? []

  // 서버가 준 순서 그대로 걸러내기만 한다(정렬하지 않는다).
  const pass = (c: EvidenceCardDTO) =>
    (filter !== 'starred' || board.starred.has(c.ref)) &&
    (!place || c.locationName === place) &&
    (!round || c.acquiredRound === round) &&
    (!q || searchText(c).includes(q) || board.memos.textOf(c.ref).toLowerCase().includes(q))
  const all = [...mineList, ...sharedList]
  const places = [...new Set(all.map((c) => c.locationName))]
  const rounds = [...new Set(all.map((c) => c.acquiredRound))]
  const memoProps = { memos: board.memos, memoReadOnly: !canWrite, memoDisabled: !board.loaded }
  const mineShown = filter === 'shared' ? [] : mineList.filter(pass)
  const sharedShown = sharedList.filter(pass)

  const others = state.players.filter((p) => p.playerId !== state.you.playerId && p.characterId)
  const sharedCanWrite = status === 'RUNNING' && !(state.phase?.paused ?? false)

  const closeShare = useCallback(() => setShareTarget(null), [])
  // 퍼즐 시트는 연 라운드에서만 열려 있다.
  const [openPuzzle, setOpenPuzzle] = useState<{ ref: string; round: string } | null>(null)
  const roundKey = `${status}:${state.phase?.roundIndex ?? ''}:${state.phase?.stage ?? ''}`
  const closePuzzle = useCallback(() => setOpenPuzzle(null), [])
  const mineRef = useRef<HTMLHeadingElement>(null)
  const showMine = () => {
    closePuzzle()
    setFilter('all')
    setQuery('')
    setPlace('')
    setRound('')
    window.setTimeout(() => mineRef.current?.scrollIntoView?.({ block: 'start' }), 0)
  }
  const doShare = async (card: EvidenceCardDTO) => {
    setShareTarget(null)
    setSharingRef(card.ref)
    setShareError(null)
    try {
      await shareEvidence(code, token, { evidenceRef: card.ref })
      setJustShared((prev) => new Set(prev).add(card.ref))
    } catch (e) {
      setShareError(errorMessage(e))
    } finally {
      setSharingRef(null)
    }
  }

  if (!active) {
    return (
      <section className="eb" aria-label="증거 보드">
        <p className="muted">게임이 시작되면 개인 수사 기록을 쓸 수 있습니다.</p>
      </section>
    )
  }

  return (
    <section className="eb" aria-label="증거 보드">
      <header className="eb-header">
        <h2>수사 기록</h2>
        <p className="eb-note-hint">별표·메모·임시 지목은 나만 보는 내 표시입니다.</p>
      </header>

      <PuzzleList puzzles={state.puzzles} onOpen={(ref) => setOpenPuzzle({ ref, round: roundKey })} />

      <Tabs tabs={FILTERS} value={filter} onChange={setFilter} label="증거 필터" />
      <input
        type="search"
        className="cf-input eb-search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="제목·내용 검색"
        aria-label="증거 제목 검색"
        maxLength={100}
      />
      <div className="eb-selects">
        <select value={place} onChange={(e) => setPlace(e.target.value)} aria-label="장소별 보기">
          <option value="">모든 장소</option>
          {places.map((p) => (
            <option key={p} value={p}>{p}</option>
          ))}
        </select>
        <select value={round} onChange={(e) => setRound(e.target.value)} aria-label="라운드별 보기">
          <option value="">모든 라운드</option>
          {rounds.map((r) => (
            <option key={r} value={r}>{r}</option>
          ))}
        </select>
      </div>
      {board.starError && <Banner tone="error">{board.starError}</Banner>}
      {shareError && <Banner tone="error">{shareError}</Banner>}
      {board.loadError && (
        <Banner tone="error">
          <p>{board.loadError}</p>
          <Button small onClick={board.reload}>다시 불러오기</Button>
        </Banner>
      )}

      {filter !== 'shared' && (
        <Card className="eb-zone">
          <h3 ref={mineRef} className="eb-zone-title">
            내 증거함 <span className="eb-count">{mineShown.length}개</span>
          </h3>
          {mineShown.length === 0 ? (
            <p className="eb-empty">{mineList.length === 0 ? '아직 얻은 증거가 없습니다.' : '조건에 맞는 증거가 없습니다.'}</p>
          ) : (
            <ul className="eb-list">
              {mineShown.map((c, i) => (
                <EvidenceItem
                  key={c.ref}
                  card={c}
                  index={i}
                  token={token}
                  starred={board.starred.has(c.ref)}
                  canStar={canWrite}
                  isNew={roundTitle !== null && c.acquiredRound === roundTitle}
                  canShare={sharedCanWrite}
                  sharing={sharingRef === c.ref}
                  onStar={() => board.toggleStar(c.ref)}
                  onAskShare={() => setShareTarget(c)}
                  {...memoProps}
                />
              ))}
            </ul>
          )}
        </Card>
      )}

      <Card className="eb-zone">
        <h3 className="eb-zone-title">
          공용 증거함 <span className="eb-count">{sharedShown.length}개</span>
        </h3>
        {sharedShown.length === 0 ? (
          <p className="eb-empty">{sharedList.length === 0 ? '공개된 증거가 아직 없습니다.' : '조건에 맞는 증거가 없습니다.'}</p>
        ) : (
          <ul className="eb-list">
            {sharedShown.map((c, i) => (
              <EvidenceItem
                key={c.ref}
                card={c}
                index={i}
                token={token}
                starred={board.starred.has(c.ref)}
                canStar={canWrite}
                isNew={false}
                canShare={false}
                sharing={false}
                onStar={() => board.toggleStar(c.ref)}
                onAskShare={() => {}}
                {...memoProps}
              />
            ))}
          </ul>
        )}
      </Card>

      <InvestigationLog log={state.investigationLog} />

      <Card className="eb-zone">
        <h3 className="eb-zone-title">전체 메모</h3>
        <textarea
          ref={noteRef}
          className="eb-textarea"
          value={board.note}
          onChange={(e) => {
            noteToast.edit()
            board.setNote(e.target.value)
          }}
          onFocus={() => {
            noteToast.focus()
            keep.onFocus()
          }}
          onBlur={() => {
            noteToast.blur()
            keep.onBlur()
          }}
          maxLength={NOTE_MAX}
          rows={6}
          readOnly={!canWrite}
          disabled={!board.loaded}
          aria-label="개인 메모"
          placeholder="단서, 의심 가는 점, 확인할 일을 적어 두세요."
        />
        <div className="eb-note-foot">
          <span className={`eb-status eb-status--${board.saveStatus}`} role="status">
            {board.saveStatus === 'saved' && <Icon name="check" size={16} />} {STATUS_TEXT[board.saveStatus]}
            {board.saveStatus === 'error' && board.saveError ? ` (${board.saveError})` : ''}
          </span>
          <span className="muted">
            {board.note.length}/{NOTE_MAX}
          </span>
        </div>
        {board.saveStatus === 'error' && (
          <Button small onClick={board.retrySave}>지금 다시 저장</Button>
        )}
        {board.saveStatus === 'conflict' && (
          <Banner tone="warn" role="alert">
            <p>다른 기기에서 이 메모를 먼저 바꿨습니다. 지금 쓴 내용으로 덮어쓰거나, 저장돼 있던 내용을 불러올 수 있습니다.</p>
            <div className="eb-actions">
              <Button small tone="primary" onClick={board.keepMine}>지금 쓴 내용으로 덮어쓰기</Button>
              <Button small onClick={board.takeServer}>저장된 내용 불러오기</Button>
            </div>
          </Banner>
        )}
        {!canWrite && <p className="muted">게임이 끝나 메모를 읽기만 할 수 있습니다.</p>}
      </Card>

      <Card className="eb-zone">
        <h3 className="eb-zone-title">내 임시 지목 (비공개)</h3>
        <p className="eb-note-hint">투표가 아니며 최종 투표에 영향을 주지 않습니다.</p>
        <div className="eb-suspects" role="radiogroup" aria-label="임시 지목">
          <button
            type="button"
            role="radio"
            aria-checked={board.suspectId === null}
            className="eb-pick"
            disabled={!canWrite || !board.loaded}
            onClick={() => board.pickSuspect(null)}
          >
            {board.suspectId === null && <Icon name="check" size={16} />} 판단 보류
          </button>
          {others.map((p) => (
            <button
              key={p.playerId}
              type="button"
              role="radio"
              aria-checked={board.suspectId === p.characterId}
              className="eb-pick"
              disabled={!canWrite || !board.loaded}
              onClick={() => board.pickSuspect(p.characterId ?? null)}
            >
              {board.suspectId === p.characterId && <Icon name="check" size={16} />} {playerLabel(p)}
            </button>
          ))}
        </div>
        {board.suspectError && <Banner tone="error">{board.suspectError}</Banner>}
      </Card>

      <ShareSheet card={shareTarget} onClose={closeShare} onConfirm={(c) => void doShare(c)} />

      <PuzzleSheet
        code={code}
        token={token}
        state={state}
        puzzleRef={openPuzzle?.round === roundKey ? openPuzzle.ref : null}
        onClose={closePuzzle}
        onState={onState}
        refresh={refresh}
        onStale={onStale}
        onOpenBoard={showMine}
      />
    </section>
  )
}
