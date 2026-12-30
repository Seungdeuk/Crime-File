import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { ApiError } from '../../api/client.ts'
import { loadTextInvestigate, saveTextInvestigate } from '../../api/session.ts'
import type { EvidenceCardDTO, HotspotObjectDTO, InvestigationDTO, InvestigationLocationDTO, StateDTO } from '../../api/types.ts'
import { GameImage, ZoomMap } from '../../components/GameImage.tsx'
import { ShareSheet } from '../../components/ShareSheet.tsx'
import { useGameAction } from '../../hooks/useGameAction.ts'
import { Badge, Banner, Button, Card, Icon, Sheet } from '../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../ui/TimeText.tsx'
import { EvidenceClaim } from './EvidenceClaim.tsx'
import { rectStyle } from './hotspot.ts'
import { LockBadge, PuzzleList } from './PuzzleList.tsx'
import { PuzzleSheet } from './PuzzleSheet.tsx'
import { jumpToStep } from './jumpToStep.ts'
import './investigation.css'

type Pending = { kind: 'location'; locId: string } | { kind: 'object'; locId: string; ref: string }

// 서버에서 이번 라운드에 공개한 정보만 사용한다. 퍼즐은 발견 후 다시 열어도 기회를 쓰지 않는다.
function placeStatus(place: InvestigationLocationDTO, disabled: boolean) {
  if (!place.visited) return disabled ? '입장 불가' : '조사 가능'
  const detail = place.detail
  if (!detail) return '다녀옴'
  return detail.objectsLeft > 0 && detail.objects.some((o) => !o.checked && !o.puzzleRef)
    ? `조사 중 · ${detail.objectsLeft}회 남음` : '조사 완료'
}

function PlaceCard({ place, token, disabled, selected, choose }: {
  place: InvestigationLocationDTO
  token: string
  disabled: boolean
  selected: boolean
  choose: (place: InvestigationLocationDTO) => void
}) {
  const statusId = useId()
  return (
    <li className="hs-place" data-visited={place.visited} data-selected={selected}>
      {/* 재시도 버튼과 선택 버튼을 중첩하지 않는다. 선택 영역은 미리보기까지 덮는다. */}
      {place.image ? (
        <GameImage image={place.image} token={token} fallbackAlt={`${place.name} 미리보기`} zoomable={false} />
      ) : (
        <div className="gi-ph hs-place-empty" aria-hidden="true"><Icon name="pin" size={28} /></div>
      )}
      <button type="button" className="hs-place-button" disabled={disabled} aria-label={place.name}
        aria-describedby={statusId} onClick={() => choose(place)}>
        <strong>{place.name}</strong>
        <span id={statusId}>{selected ? '선택됨' : placeStatus(place, disabled)}</span>
      </button>
    </li>
  )
}

/**
 * 장소 카드 → 장소 → 오브젝트 → 결과. 부르는 쪽이 라운드마다 key 를 바꿔 새로 마운트하므로
 * 여기의 상태(열린 장소·확인창·결과 시트)는 라운드를 넘어가지 않는다.
 * 조사 전 오브젝트는 모두 같은 모양으로 그린다.
 */
export function HotspotPanel({
  code,
  token,
  state,
  inv,
  onState,
  refresh,
  onOpenBoard,
  onStale,
}: {
  code: string
  token: string
  state: StateDTO
  inv: InvestigationDTO
  onState: (s: StateDTO) => void
  refresh: () => void
  onOpenBoard: () => void
  onStale?: (stale: boolean) => void
}) {
  const act = useGameAction(code, token, onState, refresh)
  const share = useGameAction(code, token, onState, refresh)
  const [locId, setLocId] = useState<string | null>(null)
  const [pending, setPending] = useState<Pending | null>(null)
  const [review, setReview] = useState(false)
  const [resultRef, setResultRef] = useState<string | null>(null)
  // '발견한 잠금 장치' 목록에서 연 퍼즐. 오브젝트에서 연 퍼즐은 resultRef 로 찾는다.
  const [listPuzzle, setListPuzzle] = useState<string | null>(null)
  const [shareTarget, setShareTarget] = useState<EvidenceCardDTO | null>(null)
  const [justShared, setJustShared] = useState<ReadonlySet<string>>(new Set())
  // 사용자가 화면을 옮길 때마다 늘린다. 늦게 온 응답이 그 사이 옮긴 화면을 바꾸지 않게 한다.
  const nav = useRef(0)
  const headRef = useRef<HTMLHeadingElement>(null)
  const moved = useRef(false)
  const [textMode, setTextMode] = useState(loadTextInvestigate)
  const [showGuide, setShowGuide] = useState(false)
  // 투명 영역을 눌렀는데 살펴볼 수 없을 때의 안내 (어느 장소에서 눌렀는지).
  const [refused, setRefused] = useState<string | null>(null)

  const closePending = useCallback(() => setPending(null), [])
  const closeResult = useCallback(() => {
    nav.current += 1
    setResultRef(null)
  }, [])
  const closeShare = useCallback(() => setShareTarget(null), [])
  const closePuzzle = useCallback(() => {
    nav.current += 1
    setListPuzzle(null)
    setResultRef(null)
  }, [])

  const phase = state.phase
  const roundIndex = phase?.roundIndex ?? 0
  const paused = phase?.paused ?? false
  const location = inv.locations.find((l) => l.id === locId && l.visited && l.detail) ?? null
  const detail = location?.detail ?? null
  const openId = location?.id ?? null
  const round = inv.roundNo ?? (state.investigationLog ?? []).filter((r) => r.roundIndex < roundIndex).length + 1
  const noPlaces = inv.chargesLeft <= 0
  const timed = phase?.advanceMode === 'timer'
  const nextHint = timed ? '시간이 끝나면 자동으로 넘어갑니다.' : '전원이 스킵에 동의하거나 시간이 끝나면 다음 단계로 넘어갑니다.'
  const noObjects = (detail?.objectsLeft ?? 0) <= 0

  useEffect(() => {
    // 다른 탭에서 조사 단계로 넘어왔을 때도 처음 진행 탭을 여는 순간에만 이동한다.
    const panel = headRef.current?.closest<HTMLElement>('.gm-panel')
    if (!moved.current && panel?.hidden) {
      let frame = 0
      const observer = new MutationObserver(() => {
        if (panel.hidden) return
        observer.disconnect()
        frame = requestAnimationFrame(() => {
          if (!panel.hidden) jumpToStep('.gm-panel:not([hidden]) .hs-panel')
        })
      })
      observer.observe(panel, { attributes: true, attributeFilter: ['hidden'] })
      return () => {
        observer.disconnect()
        cancelAnimationFrame(frame)
      }
    }
    // 확인창이 닫히며 복원하는 스크롤보다 뒤에서 새 조사 영역으로 이동한다.
    const frame = requestAnimationFrame(() => {
      if (!headRef.current?.getClientRects().length) return
      if (moved.current) headRef.current.focus({ preventScroll: true })
      jumpToStep('.gm-panel:not([hidden]) .hs-panel')
    })
    return () => cancelAnimationFrame(frame)
  }, [openId])

  const goTo = (id: string | null) => {
    nav.current += 1
    moved.current = true
    setResultRef(null)
    setRefused(null)
    setLocId(id)
  }
  const ask = (p: Pending) => {
    nav.current += 1
    setPending(p)
  }
  const chooseLocation = (l: InvestigationLocationDTO) => {
    if (l.visited) goTo(l.id)
    else ask({ kind: 'location', locId: l.id })
  }
  const puzzleOf = (o: HotspotObjectDTO | null) => (o?.puzzleRef ? (state.puzzles?.find((p) => p.ref === o.puzzleRef) ?? null) : null)
  const chooseObject = (o: HotspotObjectDTO) => {
    if (!location) return
    // 발견한 퍼즐과 확인한 것은 다시 열어도 횟수를 쓰지 않으므로 확인창이 없다.
    if (o.checked || puzzleOf(o)) {
      nav.current += 1
      setReview(true)
      setResultRef(o.ref)
    } else ask({ kind: 'object', locId: location.id, ref: o.ref })
  }
  const toggleText = () => {
    saveTextInvestigate(!textMode)
    setTextMode(!textMode)
  }
  // 투명 영역은 비활성 표시가 없으므로, 살펴볼 수 없으면 누를 때 알려 준다.
  const hit = (o: HotspotObjectDTO) => {
    if (act.busy) return
    if (objectDisabled(o)) {
      setRefused(paused ? '게임이 일시정지 중이라 지금은 살펴볼 수 없습니다.' : '이 장소의 남은 조사 횟수가 없습니다.')
      return
    }
    setRefused(null)
    chooseObject(o)
  }
  const locationDisabled = (l: InvestigationLocationDTO) => act.busy || (!l.visited && (noPlaces || paused))
  const objectDisabled = (o: HotspotObjectDTO) => act.busy || (!o.checked && !puzzleOf(o) && (noObjects || paused))

  const pendingLoc = pending ? (inv.locations.find((l) => l.id === pending.locId) ?? null) : null
  const pendingObj = pending?.kind === 'object' ? (pendingLoc?.detail?.objects.find((o) => o.ref === pending.ref) ?? null) : null
  const pendingLeft = pending?.kind === 'object' ? (pendingLoc?.detail?.objectsLeft ?? 0) : inv.chargesLeft
  // 그 사이 다른 기기에서 이미 처리했으면 확인창은 필요 없다.
  const asking = pending?.kind === 'location' ? !!pendingLoc && !pendingLoc.visited : !!pendingObj && !pendingObj.checked && !puzzleOf(pendingObj)

  const confirm = async () => {
    const p = pending
    if (!p || act.busy || !asking || paused || pendingLeft <= 0) return
    setPending(null)
    onStale?.(false)
    const at = ++nav.current
    const target = p.kind === 'location' ? { locationId: p.locId } : { hotspotRef: p.ref }
    const stale = (e: unknown) => {
      if (!onStale || !(e instanceof ApiError) || e.code !== 'stale_round') return false
      onStale(true)
      return true
    }
    if (!(await act.run('/investigate', { roundIndex, ...target }, stale))) return
    if (nav.current !== at) return
    if (p.kind === 'location') goTo(p.locId)
    else {
      setReview(false)
      setResultRef(p.ref)
    }
  }

  const picked = detail?.objects.find((o) => o.ref === resultRef) ?? null
  const pickedPuzzle = puzzleOf(picked)
  // 퍼즐이 걸린 오브젝트는 결과 시트 대신 퍼즐 시트를 연다.
  const resultObj = !pickedPuzzle && picked?.checked && picked.result ? picked : null
  const doShare = async (card: EvidenceCardDTO) => {
    setShareTarget(null)
    if (await share.run('/evidence/share', { evidenceRef: card.ref })) setJustShared((prev) => new Set(prev).add(card.ref))
  }
  const canShare = state.room.status === 'RUNNING' && !paused

  const selectedLocation = asking && pending?.kind === 'location' ? pending.locId : null
  const objects = detail && (
    <ul className="hs-list" aria-label="오브젝트 목록">
      {detail.objects.map((o) => {
        const puzzle = puzzleOf(o)
        const selected = (asking && pending?.kind === 'object' && pending.ref === o.ref) || resultRef === o.ref
        return (
          <li key={o.ref}>
            <Button block className="hs-item" data-selected={selected} disabled={objectDisabled(o)} onClick={() => hit(o)}>
              <span><Tm text={o.label} /></span>
              {puzzle ? <LockBadge solved={puzzle.solved} /> : o.checked ? (
                <Badge tone="ok"><Icon name="check" size={14} /> 확인함</Badge>
              ) : (
                <span className="inv-sub" aria-hidden="true">{selected ? '선택됨' : '미조사'}</span>
              )}
            </Button>
            {!puzzle && !o.checked && o.checkedBefore && <p className="inv-why">지난 수사에서 확인한 적이 있습니다.</p>}
          </li>
        )
      })}
    </ul>
  )

  return (
    <section className="hs-panel" aria-label="현장 조사">
      <header>
        <ol className="hs-route" aria-label="조사 순서">
          <li aria-current={!location ? 'step' : undefined}>1 · 장소 선택</li>
          <li aria-current={location ? 'step' : undefined}>2 · 물건 조사</li>
        </ol>
        <div className="hs-head">
          {location && detail ? (
            <>
              <div>
                <h2 ref={headRef} tabIndex={-1}>{location.name}</h2>
                <p className="hs-left" aria-live="polite">더 조사할 수 있는 물건 {Math.max(0, detail.objectsLeft)}개</p>
                <p className="inv-sub">새로 갈 수 있는 장소 {Math.max(0, inv.chargesLeft)}곳</p>
              </div>
              <Button small onClick={() => goTo(null)}>
                ← 다른 장소 보기
              </Button>
            </>
          ) : (
            <div>
              <h2 ref={headRef} tabIndex={-1} className="hs-left" aria-live="polite">
                {round}차 수사 · 남은 장소 {Math.max(0, inv.chargesLeft)}곳
              </h2>
              <p className="inv-sub">한 장소에서 물건을 최대 {inv.objectsPerLocation ?? 3}개까지 조사할 수 있어요.</p>
            </div>
          )}
        </div>
        {paused && <Banner tone="warn">게임이 일시정지 중입니다. 재개된 뒤 조사할 수 있습니다. 이미 확인한 것은 다시 볼 수 있습니다.</Banner>}
        {!location && noPlaces && <Banner tone="warn">남은 장소 조사 기회가 없습니다. 다녀온 장소는 다시 들어갈 수 있습니다.</Banner>}
        {location && noObjects && <Banner tone="warn">이 장소의 조사 횟수를 다 써서 남은 곳은 살펴볼 수 없습니다. 확인한 곳은 다시 볼 수 있습니다.</Banner>}
        {act.busy && <p className="inv-why" role="status">조사하는 중...</p>}
        {act.error && <Banner tone="error">{act.error}</Banner>}
        {share.error && !resultObj && <Banner tone="error">{share.error}</Banner>}
      </header>

      {location && detail ? (
        <div key={location.id} className="cf-enter">
          {detail.image && (
            <div className="hs-mode">
              <p className="inv-sub">{textMode ? '물건 이름을 눌러 조사하세요.' : '사진 속 물건이나 아래 목록을 누르세요.'}</p>
              <Button small className="hs-textmode" aria-pressed={textMode} onClick={toggleText}>
                {textMode ? '사진으로 고르기' : '이름으로 고르기'}
              </Button>
            </div>
          )}
          {textMode && objects}
          {detail.image && (
            <ZoomMap image={detail.image} token={token} name={`${location.name} 그림`}>
              {/* 아무 표시도 그리지 않는다. 뒤에 그린 것이 위이므로 큰 것부터 놓는다. */}
              {[...detail.objects]
                .sort((a, b) => b.w * b.h - a.w * a.h)
                .map((o) => (
                  <span key={o.ref} className="hs-hit" data-hit="" aria-hidden="true" style={rectStyle(o)} onClick={() => hit(o)} />
                ))}
            </ZoomMap>
          )}
          {refused && <Banner tone="warn">{refused}</Banner>}
          {!textMode && objects}
        </div>
      ) : (
        <div key="places" className="cf-enter">
          <ul className="hs-places" aria-label="장소 목록">
            {inv.locations.map((l) => (
              <PlaceCard key={l.id} place={l} token={token} disabled={locationDisabled(l)}
                selected={selectedLocation === l.id} choose={chooseLocation} />
            ))}
          </ul>
          <details className="hs-guide" open={showGuide} onToggle={(event) => setShowGuide(event.currentTarget.open)}>
            <summary>장소 설명과 조사 규칙</summary>
            <p>처음 입장할 때 장소 조사 1회를 씁니다. 남은 기회는 다음 라운드로 이월되지 않습니다.</p>
            {showGuide && inv.locations.filter((l) => l.description || l.image).map((l) => (
              <div key={l.id}>
                <strong>{l.name}</strong>
                {l.description && <p><Tm text={l.description} /></p>}
              </div>
            ))}
          </details>
        </div>
      )}

      <PuzzleList
        puzzles={state.puzzles}
        onOpen={(ref) => {
          nav.current += 1
          setResultRef(null)
          setListPuzzle(ref)
        }}
      />

      <Card>
        <h3>조사를 마쳤다면</h3>
        <p className="inv-sub">{nextHint} 증거함에서 단서를 비교하고 메모해 보세요.</p>
        <div className="inv-actions">
          <Button onClick={onOpenBoard}>
            <Icon name="file" /> 증거함 열기
          </Button>
        </div>
      </Card>

      <Sheet open={asking} onClose={closePending} title={pending?.kind === 'object' ? '이 물건을 조사할까요?' : '이 장소에 들어갈까요?'}>
        {pending && (
          <div className="inv-confirm">
            <p className="inv-confirm-name">{pending.kind === 'object' ? pendingObj?.label : pendingLoc?.name}</p>
            {pending.kind === 'location' && pendingLoc?.description && <p><Tm text={pendingLoc.description} /></p>}
            <p>
              {pending.kind === 'object'
                ? '조사 1회를 씁니다. 되돌릴 수 없고, 같은 라운드에 결과를 다시 보는 것은 무료입니다.'
                : '장소 조사 1회를 씁니다. 들어간 뒤 물건을 조사해야 단서를 얻습니다. 같은 라운드에 다시 들어갈 때는 차감되지 않습니다.'}
            </p>
            {pendingObj?.checkedBefore && <p>지난 수사에서 확인한 곳입니다. 라운드에 따라 조사 결과가 달라질 수 있습니다.</p>}
            <p className="inv-after">
              남은 기회 {pendingLeft}회 → {Math.max(0, pendingLeft - 1)}회
            </p>
            <div className="inv-actions">
              <Button tone="primary" disabled={act.busy || paused || pendingLeft <= 0} onClick={() => void confirm()}>
                {pending.kind === 'location' ? '장소 입장' : '조사 확정'}
              </Button>
              <Button onClick={closePending}>취소</Button>
            </div>
          </div>
        )}
      </Sheet>

      <Sheet open={resultObj !== null} onClose={closeResult} title={resultObj ? `조사 결과: ${resultObj.label}` : '조사 결과'}>
        {resultObj?.result && (
          <>
            <div className="hs-next">
              <strong>남은 물건 조사 {Math.max(0, detail?.objectsLeft ?? 0)}회 · 새 장소 {Math.max(0, inv.chargesLeft)}곳</strong>
              <span>{nextHint}</span>
            </div>
            <HotspotResult
              review={review}
              object={resultObj}
              token={token}
              cards={[...(state.evidence?.mine ?? []), ...(state.evidence?.shared ?? [])]}
              justShared={justShared}
              onShare={canShare ? setShareTarget : undefined}
              sharing={share.busy}
              error={share.error}
              onOpenBoard={() => {
                closeResult()
                onOpenBoard()
              }}
            />
          </>
        )}
      </Sheet>

      <ShareSheet card={shareTarget} onClose={closeShare} onConfirm={(c) => void doShare(c)} />

      <PuzzleSheet
        code={code}
        token={token}
        state={state}
        puzzleRef={listPuzzle ?? pickedPuzzle?.ref ?? null}
        found={listPuzzle ? undefined : picked?.result}
        onClose={closePuzzle}
        onState={onState}
        refresh={refresh}
        onStale={onStale}
        onOpenBoard={() => {
          closePuzzle()
          onOpenBoard()
        }}
      />
    </section>
  )
}

function HotspotResult({
  review,
  object,
  token,
  cards,
  justShared,
  onShare,
  sharing,
  error,
  onOpenBoard,
}: {
  review: boolean
  object: HotspotObjectDTO
  token: string
  cards: EvidenceCardDTO[]
  justShared: ReadonlySet<string>
  onShare?: (card: EvidenceCardDTO) => void
  sharing: boolean
  error: string | null
  onOpenBoard: () => void
}) {
  const { note, zoomImage, evidenceRefs } = object.result!
  const empty = !note && evidenceRefs.length === 0
  return (
    <div className="hs-result">
      {review ? <Badge>다시 보기 · 추가 차감 없음</Badge> : (
        <p className="hs-receipt" role="status">
          <Icon name="check" /> {cards.some(card => evidenceRefs.includes(card.ref)) ? '조사 완료 · 증거함에서 확인 가능' : '조사 완료'}
        </p>
      )}
      <SecondsGroup source={[note, cards.filter((c) => evidenceRefs.includes(c.ref)).map((c) => c.content)]}>
      {note && <p className="hs-note"><Tm text={note} /></p>}
      {zoomImage && <GameImage image={zoomImage} token={token} fallbackAlt={`${object.label} 확대 그림`} eager />}
      {empty && <p className="hs-note">이번 조사에서는 별다른 단서를 찾지 못했습니다.</p>}
      {evidenceRefs.map((ref) => {
        const card = cards.find((c) => c.ref === ref)
        if (!card) {
          return (
            <Button key={ref} block onClick={onOpenBoard}>증거함에서 보기</Button>
          )
        }
        return <EvidenceClaim key={ref} card={card} token={token} shared={card.shared || justShared.has(ref)} onShare={onShare} sharing={sharing} />
      })}
      {error && <Banner tone="error">{error}</Banner>}
      </SecondsGroup>
    </div>
  )
}
