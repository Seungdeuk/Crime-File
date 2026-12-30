import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from 'react'
import { ApiError } from '../../api/client.ts'
import type { EvidenceCardDTO, HotspotObjectDTO, PuzzleDTO, StateDTO } from '../../api/types.ts'
import { ConfirmButton } from '../../components/ConfirmButton.tsx'
import { GameImage } from '../../components/GameImage.tsx'
import { ShareSheet } from '../../components/ShareSheet.tsx'
import { useGameAction, type GameAction } from '../../hooks/useGameAction.ts'
import { feedback } from '../../ui/haptics.ts'
import { Banner, Button, Icon, Input, Sheet } from '../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../ui/TimeText.tsx'
import { useToast } from '../../ui/toast.ts'
import { EvidenceClaim } from './EvidenceClaim.tsx'
import './investigation.css'
import './puzzle.css'
import './passcode.css'

const ANSWER_MAX = 64
const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '전체 삭제', '0', '한 칸 삭제']

/** 상태에 담겨 온 제한 시간은 그 상태를 처음 본 때부터 센다 (다시 열어도 처음부터 세지 않는다). */
const seenLimits = new WeakMap<PuzzleDTO, number>()
function serverLimit(puzzle: PuzzleDTO): number {
  if (!puzzle.retryAfterSec) return 0
  let until = seenLimits.get(puzzle)
  if (until === undefined) {
    until = Date.now() + puzzle.retryAfterSec * 1000
    seenLimits.set(puzzle, until)
  }
  return until
}

/** 초 단위로 바뀔 때만 다시 그리도록 시계를 구독한다. */
function watchClock(changed: () => void) {
  const id = window.setInterval(changed, 250)
  return () => window.clearInterval(id)
}

/** `until` 까지 남은 초. */
function useSecondsLeft(until: number): number {
  return useSyncExternalStore(watchClock, () => Math.max(0, Math.ceil((until - Date.now()) / 1000)))
}

/**
 * 퍼즐 시트. `puzzleRef` 가 `state.puzzles` 에 있을 때만 열린다. 문제·힌트·보상은 서버가 보낸 것만 그린다.
 * 요청 상태는 시트를 닫아도 남아 같은 요청이 겹치지 않고, 입력 중인 답은 시트를 닫으면 버린다.
 */
export function PuzzleSheet({
  code,
  token,
  state,
  puzzleRef,
  found,
  onClose,
  onState,
  refresh,
  onStale,
  onOpenBoard,
}: {
  code: string
  token: string
  state: StateDTO
  puzzleRef: string | null
  /** 오브젝트에서 열었을 때, 그 물건의 설명·확대 그림 (퍼즐과 함께 보인다). */
  found?: HotspotObjectDTO['result']
  onClose: () => void
  onState: (s: StateDTO) => void
  refresh: () => void
  onStale?: (stale: boolean) => void
  onOpenBoard: () => void
}) {
  const act = useGameAction(code, token, onState, refresh)
  const share = useGameAction(code, token, onState, refresh)
  const [limits, setLimits] = useState<Record<string, number>>({})
  const [shareTarget, setShareTarget] = useState<EvidenceCardDTO | null>(null)
  const [justShared, setJustShared] = useState<ReadonlySet<string>>(new Set())
  const closeShare = useCallback(() => setShareTarget(null), [])
  const puzzle = puzzleRef ? (state.puzzles?.find((p) => p.ref === puzzleRef) ?? null) : null

  // 다시 열었을 때 지난번의 오류 문구가 남지 않게 한다.
  const openRef = puzzle?.ref ?? null
  const clearError = act.clearError
  const clearShareError = share.clearError
  useEffect(() => {
    clearError()
    clearShareError()
  }, [openRef, clearError, clearShareError])

  const paused = state.phase?.paused ?? false
  const canShare = state.room.status === 'RUNNING' && !paused
  const doShare = async (card: EvidenceCardDTO) => {
    setShareTarget(null)
    if (await share.run('/evidence/share', { evidenceRef: card.ref })) setJustShared((prev) => new Set(prev).add(card.ref))
  }

  return (
    <>
      <Sheet open={puzzle !== null} onClose={onClose} title={puzzle?.solved ? '열렸습니다' : '잠겨 있습니다'}>
        {puzzle && (
          <PuzzleBody
            key={puzzle.ref}
            puzzle={puzzle}
            found={found}
            token={token}
            roundIndex={state.phase?.roundIndex ?? 0}
            paused={paused}
            act={act}
            limitUntil={Math.max(limits[puzzle.ref] ?? 0, serverLimit(puzzle))}
            onLimit={(sec) => setLimits((l) => ({ ...l, [puzzle.ref]: Date.now() + sec * 1000 }))}
            onStale={onStale}
            refresh={refresh}
            cards={[...(state.evidence?.mine ?? []), ...(state.evidence?.shared ?? [])]}
            justShared={justShared}
            onShare={canShare ? setShareTarget : undefined}
            sharing={share.busy}
            shareError={share.error}
            onOpenBoard={onOpenBoard}
          />
        )}
      </Sheet>
      <ShareSheet card={puzzle ? shareTarget : null} onClose={closeShare} onConfirm={(c) => void doShare(c)} />
    </>
  )
}

function PuzzleBody({
  puzzle,
  found,
  token,
  roundIndex,
  paused,
  act,
  limitUntil,
  onLimit,
  onStale,
  refresh,
  cards,
  justShared,
  onShare,
  sharing,
  shareError,
  onOpenBoard,
}: {
  puzzle: PuzzleDTO
  found?: HotspotObjectDTO['result']
  token: string
  roundIndex: number
  paused: boolean
  act: GameAction
  limitUntil: number
  onLimit: (sec: number) => void
  onStale?: (stale: boolean) => void
  refresh: () => void
  cards: EvidenceCardDTO[]
  justShared: ReadonlySet<string>
  onShare?: (card: EvidenceCardDTO) => void
  sharing: boolean
  shareError: string | null
  onOpenBoard: () => void
}) {
  const { show } = useToast()
  const [answer, setAnswer] = useState('')
  const [wrong, setWrong] = useState({ count: 0, shown: false })
  const [unlocked, setUnlocked] = useState(false)
  const doneRef = useRef<HTMLParagraphElement>(null)
  const wait = useSecondsLeft(limitUntil)
  const path = `/puzzles/${encodeURIComponent(puzzle.ref)}`
  const digits = puzzle.input?.type === 'digits'
  const length = puzzle.input?.length ?? null
  const max = digits && length ? Math.min(ANSWER_MAX, length) : ANSWER_MAX
  const edit = (value: string) => {
    setAnswer(digits ? value.normalize('NFKC').replace(/\D/g, '').slice(0, max) : value)
    setWrong((w) => w.shown ? { ...w, shown: false } : w)
  }
  const open = !puzzle.solved && puzzle.viewable
  const canSolve = open && puzzle.canSolve && !paused
  const hints = puzzle.hints ?? []
  const justOpened = unlocked && puzzle.solved

  useEffect(() => {
    if (justOpened) doneRef.current?.focus({ preventScroll: true })
  }, [justOpened])

  const failed = (e: unknown): boolean => {
    if (!(e instanceof ApiError)) return false
    if (e.code === 'stale_round' && onStale) {
      onStale(true)
      return true
    }
    if (e.status === 429 && e.retryAfter) {
      onLimit(e.retryAfter)
      return true
    }
    if (e.status === 404) refresh()
    return false
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!canSolve || act.busy || wait > 0 || !answer.trim()) return
    onStale?.(false)
    setWrong((w) => ({ ...w, shown: false }))
    void act.run(`${path}/answer`, { roundIndex, answer }, failed, (data) => {
      const correct = (data as { correct?: boolean } | null)?.correct
      if (correct === true) {
        // 진동·효과음은 새 증거가 들어온 것을 보고 useGameNotices 가 낸다.
        setUnlocked(true)
        show('잠금을 해제했습니다.', 'ok', 3000)
      } else if (correct === false) {
        setWrong((w) => ({ count: w.count + 1, shown: true }))
        feedback('error')
      }
    })
  }

  const openHint = () => {
    onStale?.(false)
    void act.run(`${path}/hint`, { roundIndex }, failed)
  }

  return (
    <div className="pz">
      <SecondsGroup source={[puzzle.prompt, puzzle.hints, found?.note]}>
      <div className={`pz-head${justOpened ? ' pz-head--unlock' : ''}`}>
        <span className="pz-icon">
          <Icon name={puzzle.solved ? 'unlock' : 'lock'} size={32} />
        </span>
        <div className="pz-item">
          <h4>{puzzle.title}</h4>
          <span className="pz-where">
            {puzzle.locationName} · {puzzle.objectName}
          </span>
        </div>
      </div>

      {found?.note && <p className="pz-text"><Tm text={found.note} /></p>}
      {found?.zoomImage && <GameImage image={found.zoomImage} token={token} fallbackAlt={`${puzzle.objectName} 확대 그림`} eager />}
      {!puzzle.viewable && <p>지금은 열 수 없습니다.</p>}
      {puzzle.viewable && (
        <>
          {(puzzle.prompt ?? []).map((p, i) => (
            <p key={i} className="pz-text"><Tm text={p} /></p>
          ))}
          {puzzle.image && <GameImage image={puzzle.image} token={token} fallbackAlt="문제 그림" eager />}
          {hints.length > 0 && (
            <ol className="pz-hints" aria-label="연 힌트">
              {hints.map((h, i) => (
                <li key={i}><Tm text={h} /></li>
              ))}
            </ol>
          )}
        </>
      )}

      {open && !canSolve && <Banner>{paused ? '게임이 일시정지 중입니다. 재개된 뒤 정답을 낼 수 있습니다.' : '지금은 정답을 낼 수 없습니다.'}</Banner>}

      {canSolve && (
        <>
          {/* 클래스 이름을 번갈아 바꿔 오답마다 흔들림을 다시 시작한다 (입력칸은 다시 만들지 않는다). */}
          <form className={`pz-form${digits ? ' pz-device' : ''}${wrong.count > 0 ? ` pz-shake-${wrong.count % 2}` : ''}`} onSubmit={submit} noValidate>
            <Input
              label="정답"
              hint={length ? (digits ? `숫자 ${length}자리` : `${length}글자`) : undefined}
              type="text"
              inputMode={digits ? 'numeric' : 'text'}
              maxLength={max}
              readOnly={act.busy}
              value={answer}
              onChange={(e) => edit(e.target.value)}
              autoComplete="off"
              autoCorrect="off"
              autoCapitalize="off"
              spellCheck={false}
              enterKeyHint="done"
            />
            {digits && (
              <div className="pz-keypad" role="group" aria-label="잠금 해제 숫자판">
                <span role="status" className="sr-only">{answer.length}자리 입력</span>
                {KEYS.map((key) => (
                  <button
                    key={key}
                    type="button"
                    disabled={act.busy || (key.length === 1 ? answer.length >= max : !answer)}
                    onClick={() => edit(key === '전체 삭제' ? '' : key === '한 칸 삭제' ? answer.slice(0, -1) : answer + key)}
                  >
                    {key}
                  </button>
                ))}
              </div>
            )}
            <Button type="submit" tone="primary" block disabled={act.busy || wait > 0 || !answer.trim()}>
              {act.busy ? '확인하는 중...' : '정답 제출'}
            </Button>
          </form>
          {wrong.shown && <Banner tone="error">정답이 아닙니다. 다시 확인해 보세요.</Banner>}
          {wait > 0 && (
            <>
              {/* 초가 바뀔 때마다 읽지 않도록, 읽어 주는 문구는 고정한다. */}
              <p className="sr-only" role="status">정답 제출이 잠시 제한되었습니다.</p>
              <p className="pz-wait">시도가 너무 많습니다. {wait}초 후 다시 시도해 주세요.</p>
            </>
          )}
          {puzzle.hintsLeft > 0 ? (
            <div className="pz-hint">
              <ConfirmButton
                label={`힌트 보기 (남은 ${puzzle.hintsLeft}개)`}
                confirmText="힌트를 하나 열까요? 한 번 연 힌트는 계속 보입니다."
                confirmLabel="힌트 열기"
                disabled={act.busy}
                onConfirm={openHint}
              />
            </div>
          ) : (
            hints.length > 0 && <p className="inv-why">남은 힌트가 없습니다.</p>
          )}
        </>
      )}

      {act.error && <Banner tone="error">{act.error}</Banner>}

      {puzzle.solved && (
        <>
          <p ref={doneRef} tabIndex={-1} className="pz-done">
            <Icon name="check" size={18} /> 해결했습니다. 얻은 증거는 내 증거함에 들어갔습니다.
          </p>
          {puzzle.rewardRefs.map((ref) => {
            const card = cards.find((c) => c.ref === ref)
            return card ? (
              <EvidenceClaim key={ref} card={card} token={token} shared={card.shared || justShared.has(ref)} onShare={onShare} sharing={sharing} />
            ) : null
          })}
          {shareError && <Banner tone="error">{shareError}</Banner>}
          <Button block className="pz-board" onClick={onOpenBoard}>
            <Icon name="file" /> 증거함에서 보기
          </Button>
        </>
      )}
      </SecondsGroup>
    </div>
  )
}
