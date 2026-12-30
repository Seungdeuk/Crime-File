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
import { EvidenceTimeline } from './EvidenceTimeline.tsx'
import { evidenceTitle, mentionsPerson, searchText } from './evidenceUtils.ts'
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

type Filter = 'mine' | 'all' | 'starred' | 'shared'

const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: '전체' },
  { id: 'mine', label: '개인' },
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

// 상세를 열어 둔 동안 새 카드가 목록 앞에 들어와도 같은 버튼의 화면 위치로 돌아간다.
function useReturnToButton(open: boolean) {
  const anchor = useRef<{ button: HTMLButtonElement; top: number } | null>(null)
  const remember = (button: HTMLButtonElement) => {
    anchor.current = { button, top: button.getBoundingClientRect().top }
  }
  // 시트가 사라지고 기본 포커스 복귀가 끝난 뒤 실제 위치 차이만 보정한다.
  useEffect(() => {
    if (open) return
    const target = anchor.current
    anchor.current = null
    if (!target?.button.isConnected || target.button.closest('[hidden]')) return
    target.button.focus({ preventScroll: true })
    const shift = target.button.getBoundingClientRect().top - target.top
    if (shift) window.scrollBy({ top: shift, behavior: 'instant' })
  }, [open])
  return remember
}

type DetailProps = {
  card: EvidenceCardDTO
  token: string
  canShare: boolean
  sharing: boolean
  onAskShare: () => void
  memos: EvidenceMemos
  memoReadOnly: boolean
  memoDisabled: boolean
}

function CardDetail({ card, token, canShare, sharing, onAskShare, memos, memoReadOnly, memoDisabled }: DetailProps) {
  return (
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
}

function EvidenceItem({ index, starred, canStar, isNew, onStar, ...detail }: DetailProps & {
  index: number
  starred: boolean
  canStar: boolean
  isNew: boolean
  onStar: () => void
}) {
  const { card, memos } = detail
  const [open, setOpen] = useState(false)
  const remember = useReturnToButton(open)
  const panelId = useId()
  const phone = useIsPhone()
  const close = useCallback(() => setOpen(false), [])
  const title = evidenceTitle(card)
  const body = open && <CardDetail {...detail} />
  return (
    <li className={`eb-item${isNew ? ' eb-item--new' : ''}`}>
      <div className="eb-item-head">
        <button type="button" className="eb-item-toggle" aria-expanded={open} aria-controls={panelId} onClick={e => {
          if (open) return close()
          remember(e.currentTarget)
          setOpen(true)
        }}>
          <Marker>{index + 1}</Marker>
          <span className="eb-item-text">
            <span className="eb-item-title"><Tm text={title} /></span>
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
          aria-label={starred ? `${title} 내 별표 해제` : `${title} 내 별표 표시`}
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
          <Button small block tone="ghost" onClick={close} aria-label={`${title} 접기`}>접기</Button>
        )}
      </div>
      {phone && (
        <Sheet open={open} onClose={close} title={title}>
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
  const [person, setPerson] = useState('')
  const [order, setOrder] = useState('acquired')
  const [filtersOpen, setFiltersOpen] = useState(() => !window.matchMedia?.('(max-width: 640px)').matches)
  const [quickRef, setQuickRef] = useState<string | null>(null)
  const closeQuick = useCallback(() => setQuickRef(null), [])
  const [timeline, setTimeline] = useState(false)
  const activeFilters = [person, place, round, query.trim(), !timeline && order !== 'acquired'].filter(Boolean).length
  const [shareError, setShareError] = useState<string | null>(null)
  const [sharingRef, setSharingRef] = useState<string | null>(null)
  const [shareTarget, setShareTarget] = useState<string | null>(null)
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
  // 서버의 획득순과 공개순을 따로 사용한다. 새 카드가 와도 열어 둔 자료를 바꾸지 않는다.
  const latestMine = mineList.at(-1)
  const latestShared = sharedList.at(-1)
  const quick = mineList.find(c => c.ref === quickRef) ?? sharedList.find(c => c.ref === quickRef)
  const remember = useReturnToButton(!!quick && active)
  if (quickRef && (!quick || !active)) setQuickRef(null)
  const shortcuts = [
    { key: 'mine', label: latestMine?.ref === latestShared?.ref ? '최근 획득·공개' : '최근 획득', card: latestMine },
    { key: 'shared', label: '최근 공개', card: latestMine?.ref === latestShared?.ref ? undefined : latestShared },
  ]

  // 개인함은 획득 순서, 공용함은 공개 순서다. 양쪽에 있는 같은 단서는 전체·중요 보기에서 한 번만 센다.
  const visible = useMemo(() =>
    [...new Map([...(mine ?? []), ...(shared ?? [])].map(c => [c.ref, c])).values()], [mine, shared])
  const texts = useMemo(() => new Map(visible.map(c => [c.ref, searchText(c)])), [visible])
  const people = useMemo(() => {
    const names = [...state.players.map(p => p.publicName), state.victim?.name]
    return [...new Set(names.filter((name): name is string =>
      !!name && visible.some(c => mentionsPerson(texts.get(c.ref) ?? '', name))))]
  }, [state.players, state.victim?.name, visible, texts])
  const places = [...new Set(visible.map(c => c.locationName))]
  const roundOrder = new Map(state.caseFile?.rounds.map(r => [r.title, r.roundIndex]))
  const byRound = (a: string, b: string) =>
    (roundOrder.get(a) ?? Infinity) - (roundOrder.get(b) ?? Infinity) ||
    a.localeCompare(b, 'ko', { numeric: true })
  const rounds = [...new Set(visible.map(c => c.acquiredRound))].sort(byRound)
  const selectCards = (cards: EvidenceCardDTO[]) => {
    const filtered = cards.filter(c =>
      (filter !== 'starred' || board.starred.has(c.ref)) &&
      (!place || c.locationName === place) &&
      (!round || c.acquiredRound === round) &&
      (!person || mentionsPerson(texts.get(c.ref) ?? '', person)) &&
      (!q || texts.get(c.ref)?.includes(q) || evidenceTitle(c).toLowerCase().includes(q) || board.memos.textOf(c.ref).toLowerCase().includes(q)))
    if (order === 'recent') return filtered.reverse()
    if (order === 'round') return filtered.sort((a, b) => byRound(a.acquiredRound, b.acquiredRound))
    return filtered
  }
  const memoProps = { memos: board.memos, memoReadOnly: !canWrite, memoDisabled: !board.loaded }
  const mineShown = filter === 'shared' ? [] : selectCards(mineList)
  const ownRefs = new Set(mineList.map(c => c.ref))
  const sharedShown = filter === 'mine' ? [] : selectCards(sharedList.filter(c => filter === 'shared' || !ownRefs.has(c.ref)))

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
    setPerson('')
    setTimeline(false)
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
        <div className="eb-heading">
          <h2>수사 기록</h2>
          <Button small aria-pressed={timeline} onClick={() => setTimeline(v => !v)}>
            {timeline ? '단서 목록 보기' : '타임라인 보기'}
          </Button>
        </div>
        <p className="eb-note-hint">별표·메모·임시 지목은 나만 보는 내 표시입니다.</p>
      </header>

      {!timeline && (latestMine || latestShared) && (
        <div className="eb-recent" role="group" aria-label="최근 증거 바로가기">
          {shortcuts.map(({ key, label, card }) => card && (
            <Button key={key} aria-haspopup="dialog" onClick={e => {
              remember(e.currentTarget)
              setQuickRef(card.ref)
            }}>
              <span>{label} 단서 열기</span>
            </Button>
          ))}
        </div>
      )}

      <PuzzleList puzzles={state.puzzles} onOpen={(ref) => setOpenPuzzle({ ref, round: roundKey })} />

      <Tabs tabs={FILTERS} value={filter} onChange={setFilter} label="증거 필터" />
      <Button small tone="ghost" aria-expanded={filtersOpen} onClick={() => setFiltersOpen(!filtersOpen)}>
        검색·상세 필터{activeFilters > 0 && ` · ${activeFilters}개 적용`} {filtersOpen ? '접기' : '펼치기'}
      </Button>
      <div className="eb-advanced" hidden={!filtersOpen}>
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
          <select value={person} onChange={e => setPerson(e.target.value)} aria-label="관련 인물별 보기">
            <option value="">모든 인물</option>
            {people.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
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
          {!timeline && (
            <select value={order} onChange={e => setOrder(e.target.value)} aria-label="단서 정렬">
              <option value="acquired">획득·공개순</option>
              <option value="recent">최신순</option>
              <option value="round">조사 라운드순</option>
            </select>
          )}
        </div>
      </div>
      {activeFilters > 0 && (
        <Button small tone="ghost" onClick={() => {
          setPerson('')
          setPlace('')
          setRound('')
          setQuery('')
          setOrder('acquired')
        }}>검색과 필터 초기화</Button>
      )}
      {board.starError && <Banner tone="error">{board.starError}</Banner>}
      {shareError && <Banner tone="error">{shareError}</Banner>}
      {board.loadError && (
        <Banner tone="error">
          <p>{board.loadError}</p>
          <Button small onClick={board.reload}>다시 불러오기</Button>
        </Banner>
      )}

      {timeline && <EvidenceTimeline cards={[...mineShown, ...sharedShown]} person={person} token={token} />}

      {!timeline && filter !== 'shared' && (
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
                  onAskShare={() => setShareTarget(c.ref)}
                  {...memoProps}
                />
              ))}
            </ul>
          )}
        </Card>
      )}

      {!timeline && filter !== 'mine' && (filter === 'shared' || sharedShown.length > 0 || sharedList.length === 0) && (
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
      )}

      <InvestigationLog log={state.investigationLog} />

      <Card className="eb-zone">
        <h3 id="personal-note-heading" className="eb-zone-title">전체 메모</h3>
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

      {quick && (
        <Sheet open onClose={closeQuick} title={evidenceTitle(quick)}>
          <CardDetail card={quick} token={token} canShare={sharedCanWrite && ownRefs.has(quick.ref)}
            sharing={sharingRef === quick.ref} onAskShare={() => setShareTarget(quick.ref)} {...memoProps} />
        </Sheet>
      )}

      <ShareSheet
        card={sharedCanWrite ? mineList.find(c => c.ref === shareTarget && !c.shared) ?? null : null}
        onClose={closeShare}
        onConfirm={(c) => void doShare(c)}
      />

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
