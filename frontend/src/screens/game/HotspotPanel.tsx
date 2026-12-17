import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../../api/client.ts'
import { loadTextInvestigate, saveTextInvestigate } from '../../api/session.ts'
import type { EvidenceCardDTO, HotspotObjectDTO, InvestigationDTO, InvestigationLocationDTO, StateDTO } from '../../api/types.ts'
import { GameImage, ZoomMap } from '../../components/GameImage.tsx'
import { ShareSheet } from '../../components/ShareSheet.tsx'
import { consentLabel } from '../../game/names.ts'
import { useGameAction } from '../../hooks/useGameAction.ts'
import { Badge, Banner, Button, Card, Icon, Sheet } from '../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../ui/TimeText.tsx'
import { EvidenceClaim } from './EvidenceClaim.tsx'
import { rectStyle } from './hotspot.ts'
import { LockBadge, PuzzleList } from './PuzzleList.tsx'
import { PuzzleSheet } from './PuzzleSheet.tsx'
import { READY_PANEL_ID } from './ReadyPanel.tsx'
import './investigation.css'

type Pending = { kind: 'location'; locId: string } | { kind: 'object'; locId: string; ref: string }

/**
 * 평면도 → 장소 → 오브젝트 → 결과. 부르는 쪽이 라운드마다 key 를 바꿔 새로 마운트하므로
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
  const [resultRef, setResultRef] = useState<string | null>(null)
  // '내 잠긴 것' 목록에서 연 퍼즐. 오브젝트에서 연 퍼즐은 resultRef 로 찾는다.
  const [listPuzzle, setListPuzzle] = useState<string | null>(null)
  const [shareTarget, setShareTarget] = useState<EvidenceCardDTO | null>(null)
  const [justShared, setJustShared] = useState<ReadonlySet<string>>(new Set())
  // 사용자가 화면을 옮길 때마다 늘린다. 늦게 온 응답이 그 사이 옮긴 화면을 바꾸지 않게 한다.
  const nav = useRef(0)
  const headRef = useRef<HTMLHeadingElement>(null)
  const moved = useRef(false)
  const [textMode, setTextMode] = useState(loadTextInvestigate)
  // 그림을 불러오지 못한 장소는 목록을 자동으로 보인다.
  const [brokenImage, setBrokenImage] = useState(false)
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
  const noObjects = (detail?.objectsLeft ?? 0) <= 0
  const consent = phase?.advanceMode === 'all_ready' && phase.stage === 'main'

  useEffect(() => {
    if (!moved.current) return
    headRef.current?.focus({ preventScroll: true })
    headRef.current?.scrollIntoView?.({ block: 'nearest' })
  }, [openId])

  const goTo = (id: string | null) => {
    nav.current += 1
    moved.current = true
    setResultRef(null)
    setRefused(null)
    setBrokenImage(false)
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
      setResultRef(o.ref)
    } else ask({ kind: 'object', locId: location.id, ref: o.ref })
  }
  const showList = textMode || brokenImage || !detail?.image
  const toggleText = () => {
    saveTextInvestigate(!textMode)
    setTextMode(!textMode)
  }
  // 투명 영역은 비활성 표시가 없으므로, 살펴볼 수 없으면 누를 때 알려 준다.
  const hit = (o: HotspotObjectDTO) => {
    if (objectDisabled(o)) {
      setRefused(paused ? '게임이 일시정지 중이라 지금은 살펴볼 수 없습니다.' : '이 장소의 남은 조사 횟수가 없습니다.')
      return
    }
    setRefused(null)
    chooseObject(o)
  }
  const locationDisabled = (l: InvestigationLocationDTO) => !l.visited && (noPlaces || paused)
  const objectDisabled = (o: HotspotObjectDTO) => !o.checked && !puzzleOf(o) && (noObjects || paused)

  const pendingLoc = pending ? (inv.locations.find((l) => l.id === pending.locId) ?? null) : null
  const pendingObj = pending?.kind === 'object' ? (pendingLoc?.detail?.objects.find((o) => o.ref === pending.ref) ?? null) : null
  const pendingLeft = pending?.kind === 'object' ? (pendingLoc?.detail?.objectsLeft ?? 0) : inv.chargesLeft
  // 그 사이 다른 기기에서 이미 처리했으면 확인창은 필요 없다.
  const asking = pending?.kind === 'location' ? !!pendingLoc && !pendingLoc.visited : !!pendingObj && !pendingObj.checked && !puzzleOf(pendingObj)

  const confirm = async () => {
    const p = pending
    if (!p || act.busy) return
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
    else setResultRef(p.ref)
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

  const goReady = () => document.getElementById(READY_PANEL_ID)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })

  const siteMap = inv.siteMap
  const mapped = inv.locations.filter((l) => l.mapArea)

  return (
    <section aria-label="현장 조사">
      <Card>
        <div className="inv-head">
          {location && detail ? (
            <>
              <h2 ref={headRef} tabIndex={-1}>{location.name}</h2>
              <p className="hs-round">{phase?.title}</p>
              <p className="hs-left" aria-live="polite">이 장소에서 남은 오브젝트 {Math.max(0, detail.objectsLeft)}개</p>
              <Button onClick={() => goTo(null)}>
                <Icon name="map" /> 평면도로
              </Button>
            </>
          ) : (
            <>
              <h2 ref={headRef} tabIndex={-1}>현장 조사</h2>
              <p className="hs-left" aria-live="polite">
                {round}차 수사 · 남은 장소 {Math.max(0, inv.chargesLeft)}곳
              </p>
              <p className="inv-sub">
                장소에 들어가면 장소 조사 1회를 쓰고, 그 안에서 {inv.objectsPerLocation ?? 3}곳까지 살펴볼 수 있습니다. 남은 기회는 다음 라운드로 이월되지 않습니다.
              </p>
            </>
          )}
        </div>
        {paused && <Banner tone="warn">게임이 일시정지 중입니다. 재개된 뒤 조사할 수 있습니다. 이미 확인한 것은 다시 볼 수 있습니다.</Banner>}
        {!location && noPlaces && <Banner tone="warn">남은 장소 조사 기회가 없습니다. 다녀온 장소는 다시 들어갈 수 있습니다.</Banner>}
        {location && noObjects && <Banner tone="warn">이 장소의 조사 횟수를 다 써서 남은 곳은 살펴볼 수 없습니다. 확인한 곳은 다시 볼 수 있습니다.</Banner>}
        {act.busy && <p className="inv-why" role="status">조사하는 중...</p>}
        {act.error && <Banner tone="error">{act.error}</Banner>}
        {share.error && !resultObj && <Banner tone="error">{share.error}</Banner>}
      </Card>

      {location && detail ? (
        <Card key={location.id} className="cf-enter">
          <Button small className="hs-textmode" aria-pressed={textMode} onClick={toggleText}>
            글로 조사하기
          </Button>
          {detail.image && !textMode && (
            <p className="inv-sub">그림에서 살펴보고 싶은 곳을 누르세요. 키보드나 화면 읽기를 쓰면 &apos;글로 조사하기&apos;를 켜세요.</p>
          )}
          {detail.image && (
            <ZoomMap image={detail.image} token={token} name={`${location.name} 그림`} onFail={setBrokenImage}>
              {/* 아무 표시도 그리지 않는다. 뒤에 그린 것이 위이므로 큰 것부터 놓는다. */}
              {[...detail.objects]
                .sort((a, b) => b.w * b.h - a.w * a.h)
                .map((o) => (
                  <span key={o.ref} className="hs-hit" data-hit="" aria-hidden="true" style={rectStyle(o)} onClick={() => hit(o)} />
                ))}
            </ZoomMap>
          )}
          {refused && <Banner tone="warn">{refused}</Banner>}
          {showList && (
            <>
              <h3 className="hs-list-title">살펴볼 곳 목록</h3>
              <ul className="hs-list" aria-label="오브젝트 목록">
                {detail.objects.map((o) => {
                  const puzzle = puzzleOf(o)
                  return (
                    <li key={o.ref}>
                      <Button block className="hs-item" disabled={objectDisabled(o)} onClick={() => chooseObject(o)}>
                        <span><Tm text={o.label} /></span>
                        {puzzle ? (
                          <LockBadge solved={puzzle.solved} />
                        ) : (
                          o.checked && (
                            <Badge tone="ok">
                              <Icon name="check" size={14} /> 확인함
                            </Badge>
                          )
                        )}
                      </Button>
                      {!puzzle && !o.checked && o.checkedBefore && <p className="inv-why">지난 수사에서 확인한 적이 있습니다.</p>}
                    </li>
                  )
                })}
              </ul>
            </>
          )}
        </Card>
      ) : (
        <Card key="map" className="cf-enter">
          {siteMap && mapped.length > 0 && (
            <ZoomMap image={siteMap} token={token} name="평면도">
              {mapped.map((l) => (
                <button
                  key={l.id}
                  type="button"
                  className="hs-spot"
                  style={rectStyle(l.mapArea!)}
                  disabled={locationDisabled(l)}
                  aria-label={l.visited ? `${l.name}, 다녀옴` : l.name}
                  onClick={() => chooseLocation(l)}
                >
                  <span className="hs-spot-name">{l.name}</span>
                  {l.visited && <span className="hs-spot-mark">✓ 다녀옴</span>}
                </button>
              ))}
            </ZoomMap>
          )}
          <h3 className="hs-list-title">장소 목록</h3>
          <ul className="hs-list" aria-label="장소 목록">
            {inv.locations.map((l) => (
              <li key={l.id}>
                {l.image && <GameImage image={l.image} token={token} fallbackAlt={`${l.name} 미리보기`} />}
                <Button block className="hs-item" disabled={locationDisabled(l)} onClick={() => chooseLocation(l)}>
                  <span>{l.name}</span>
                  {l.visited && (
                    <Badge tone="ok">
                      <Icon name="check" size={14} /> 다녀옴
                    </Badge>
                  )}
                </Button>
                {l.description && <p className="inv-why"><Tm text={l.description} /></p>}
              </li>
            ))}
          </ul>
        </Card>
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
        <p className="inv-sub">얻은 증거는 증거함에서 다시 읽고 메모할 수 있습니다.</p>
        <div className="inv-actions">
          <Button onClick={onOpenBoard}>
            <Icon name="file" /> 증거함 열기
          </Button>
          {consent && <Button onClick={goReady}>&apos;{consentLabel(state)}&apos; 버튼으로 이동</Button>}
        </div>
      </Card>

      <Sheet open={asking} onClose={closePending} title={pending?.kind === 'object' ? '이곳을 살펴볼까요?' : '이 장소에 들어갈까요?'}>
        {pending && (
          <div className="inv-confirm">
            <p className="inv-confirm-name">{pending.kind === 'object' ? pendingObj?.label : pendingLoc?.name}</p>
            <p>
              {pending.kind === 'object'
                ? '조사 1회를 씁니다. 되돌릴 수 없고, 같은 라운드에 결과를 다시 보는 것은 무료입니다.'
                : '장소 조사 1회를 씁니다. 되돌릴 수 없고, 같은 라운드에 다시 들어가는 것은 무료입니다.'}
            </p>
            {pendingObj?.checkedBefore && <p>지난 수사에서 확인한 곳입니다. 이번 라운드에 다시 살펴보면 조사 1회를 씁니다.</p>}
            <p className="inv-after">
              남은 기회 {pendingLeft}회 → {Math.max(0, pendingLeft - 1)}회
            </p>
            <div className="inv-actions">
              <Button tone="primary" disabled={act.busy || paused || pendingLeft <= 0} onClick={() => void confirm()}>
                조사 확정
              </Button>
              <Button onClick={closePending}>취소</Button>
            </div>
          </div>
        )}
      </Sheet>

      <Sheet open={resultObj !== null} onClose={closeResult} title={resultObj ? `조사 결과: ${resultObj.label}` : '조사 결과'}>
        {resultObj?.result && (
          <HotspotResult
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
  object,
  token,
  cards,
  justShared,
  onShare,
  sharing,
  error,
  onOpenBoard,
}: {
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
  const empty = !note && !zoomImage && evidenceRefs.length === 0
  return (
    <div className="hs-result">
      <SecondsGroup source={[note, cards.filter((c) => evidenceRefs.includes(c.ref)).map((c) => c.content)]}>
      {empty && <p>특별한 단서를 찾지 못했습니다.</p>}
      {note && <p className="hs-note"><Tm text={note} /></p>}
      {zoomImage && <GameImage image={zoomImage} token={token} fallbackAlt={`${object.label} 확대 그림`} eager />}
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
