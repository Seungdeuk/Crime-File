import { useCallback, useState } from 'react'
import { ApiError } from '../../api/client.ts'
import type { EvidenceCardDTO, InvestigationLocationDTO, SealedCardDTO, StateDTO } from '../../api/types.ts'
import { GameImage } from '../../components/GameImage.tsx'
import { ShareSheet } from '../../components/ShareSheet.tsx'
import { consentLabel } from '../../game/names.ts'
import { useGameAction } from '../../hooks/useGameAction.ts'
import { Badge, Banner, Button, Card, Icon, Sheet, SkeletonShape } from '../../ui/index.tsx'
import { Tm } from '../../ui/TimeText.tsx'
import { NameText } from '../../ui/NameHighlight.tsx'
import { FoundEvidence } from './FoundEvidence.tsx'
import { HotspotPanel } from './HotspotPanel.tsx'
import { READY_PANEL_ID } from './ReadyPanel.tsx'
import './investigation.css'

/** `roundIndex` 는 조사 버튼을 누른 시점의 라운드. 그 사이 라운드가 넘어가면 서버가 stale_round 로 거절한다. */
type Pending = { roundIndex: number } & ({ kind: 'location'; loc: InvestigationLocationDTO } | { kind: 'card'; card: SealedCardDTO; place: string })

function Pips({ left, total }: { left: number; total: number }) {
  return (
    <span className="inv-pips" aria-hidden="true">
      {Array.from({ length: Math.max(0, total) }, (_, i) => (
        <span key={i} className={i < left ? 'inv-pip inv-pip--on' : 'inv-pip'} />
      ))}
    </span>
  )
}

export function InvestigationPanel({
  code,
  token,
  state,
  onState,
  refresh,
  onOpenBoard,
  onStale,
}: {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  refresh: () => void
  onOpenBoard: () => void
  /** 지난 라운드의 조사 요청이 거절됐는지 알린다. 이 패널은 라운드가 바뀌면 사라지므로 안내는 바깥에서 보여 준다. */
  onStale?: (stale: boolean) => void
}) {
  const act = useGameAction(code, token, onState, refresh)
  const [done, setDone] = useState(false)
  const [pending, setPending] = useState<Pending | null>(null)
  const share = useGameAction(code, token, onState, refresh)
  const [shareTarget, setShareTarget] = useState<EvidenceCardDTO | null>(null)
  const [justShared, setJustShared] = useState<ReadonlySet<string>>(new Set())
  const closeShare = useCallback(() => setShareTarget(null), [])
  const inv = state.investigation
  const phase = state.phase
  const closeSheet = useCallback(() => setPending(null), [])

  if (!inv) {
    return (
      <Card>
        <p>조사 정보를 불러오는 중...</p>
        <SkeletonShape kind="list" label="조사 정보를 불러오는 중" />
      </Card>
    )
  }

  // 라운드마다 새로 마운트해 열려 있던 확인창·결과 시트가 지난 라운드의 요청을 보내지 않게 한다.
  if (inv.mode === 'hotspot') {
    return (
      <HotspotPanel
        key={phase?.roundIndex ?? 0}
        code={code}
        token={token}
        state={state}
        inv={inv}
        onState={onState}
        refresh={refresh}
        onOpenBoard={onOpenBoard}
        onStale={onStale}
      />
    )
  }

  const isLocation = inv.mode === 'location'
  const paused = phase?.paused ?? false
  const noCharges = inv.chargesLeft <= 0
  const blocked = act.busy || paused
  const roundTitle = phase?.title ?? null
  const roundIndex = phase?.roundIndex ?? 0
  const mine: EvidenceCardDTO[] = (state.evidence?.mine ?? []).map((c) => (justShared.has(c.ref) ? { ...c, shared: true } : c))
  const places = state.evidence?.places ?? []
  const siteMap = state.images?.siteMap
  // 증거는 한 곳에만 보여 준다: 아래 장소 목록에 나오지 않는 이번 라운드 증거만 위에 따로 모은다.
  const listed = new Set(
    inv.locations.flatMap((loc) =>
      isLocation ? mine.filter((c) => c.locationId === loc.id).map((c) => c.ref) : (loc.cards ?? []).filter((c) => c.opened).map((c) => c.ref),
    ),
  )
  const unlisted = roundTitle ? mine.filter((c) => c.acquiredRound === roundTitle && !listed.has(c.ref)) : []
  const consent = phase?.advanceMode === 'all_ready' && phase.stage === 'main'
  const shareProps = { onShare: state.room.status === 'RUNNING' && !paused ? setShareTarget : undefined }
  const doShare = async (card: EvidenceCardDTO) => {
    setShareTarget(null)
    if (await share.run('/evidence/share', { evidenceRef: card.ref })) setJustShared((prev) => new Set(prev).add(card.ref))
  }
  const whyDisabled = paused ? '게임이 일시정지 중입니다. 재개된 뒤 조사할 수 있습니다.' : noCharges ? '남은 조사 기회가 없습니다.' : null

  const confirm = async () => {
    const p = pending
    if (!p) return
    setDone(false)
    setPending(null)
    onStale?.(false)
    const target = p.kind === 'location' ? { locationId: p.loc.id } : { evidenceRef: p.card.ref }
    const stale = (e: unknown) => {
      if (!onStale || !(e instanceof ApiError) || e.code !== 'stale_round') return false
      onStale(true)
      return true
    }
    // 본문은 여기서 한 번 만들고, 네트워크 재시도는 같은 requestId·본문을 다시 보낸다 (api/client.ts post).
    if (await act.run('/investigate', { roundIndex: p.roundIndex, ...target }, stale)) setDone(true)
  }

  const goReady = () => {
    const el = document.getElementById(READY_PANEL_ID)
    if (el && typeof el.scrollIntoView === 'function') el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    else window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' })
  }

  return (
    <section aria-label={isLocation ? '현장 조사' : '증거 조사'}>
      <Card>
        <div className="inv-head">
          <h2>{isLocation ? '현장 조사' : '증거 조사'}</h2>
          <div className="inv-charges" aria-live="polite">
            <span>내 남은 조사 기회</span>
            <span className="inv-charges-num">
              {inv.chargesLeft} / {inv.chargesTotal}
            </span>
            <Pips left={inv.chargesLeft} total={inv.chargesTotal} />
          </div>
          <p className="inv-sub">조사 기회는 참가자마다 따로 있고, 라운드가 끝나면 다음 라운드로 이월되지 않습니다.</p>
          <p className="inv-sub">
            {isLocation
              ? '장소를 고르면 그곳에서 얻을 수 있는 증거가 내 증거함에 들어옵니다. 고르기 전에는 그 장소에 무엇이 있는지 알 수 없습니다.'
              : '봉인된 증거를 열면 내 증거함에 들어옵니다. 열기 전에는 제목과 힌트만 볼 수 있습니다.'}
          </p>
        </div>
        {noCharges && <Banner tone="warn">조사 기회를 모두 사용했습니다. 이미 얻은 증거는 아래와 증거함에서 계속 볼 수 있습니다.</Banner>}
        {done && (
          <Banner tone="ok" role="status">
            조사 결과가 내 증거함에 반영되었습니다.{' '}
            <Button small tone="ghost" onClick={onOpenBoard}>증거함 열기</Button>
          </Banner>
        )}
        {act.error && <Banner tone="error">{act.error}</Banner>}
        {share.error && <Banner tone="error">{share.error}</Banner>}
      </Card>

      {isLocation && siteMap && (
        <Card>
          <h3 className="inv-map-title">
            <Icon name="map" /> 전체 현장 배치도
          </h3>
          <p className="inv-sub">그림을 누르면 크게 보고 확대할 수 있습니다.</p>
          <GameImage image={siteMap} token={token} fallbackAlt="전체 현장 배치도" />
        </Card>
      )}

      {unlisted.length > 0 && (
        <Card className="inv-new">
          <h3>이번 라운드에 새로 얻은 증거</h3>
          <FoundEvidence cards={unlisted} token={token} currentRound={roundTitle} label="이번 라운드 새 증거" {...shareProps} />
        </Card>
      )}

      <ul className="inv-list">
        {inv.locations.map((loc) => {
          const place = places.find((p) => p.id === loc.id)
          const found = mine.filter((c) => c.locationId === loc.id)
          return (
            <li key={loc.id}>
              <Card className="inv-loc">
                <div className="inv-loc-head">
                  <h3><NameText text={loc.name} /></h3>
                  {isLocation && (
                    <Badge tone={loc.visited ? 'ok' : 'default'}>
                      <span className="inv-state">
                        <Icon name={loc.visited ? 'check' : 'pin'} size={14} /> {loc.visited ? '조사함' : '조사 가능'}
                      </span>
                    </Badge>
                  )}
                </div>
                {loc.image && <GameImage image={loc.image} token={token} fallbackAlt={`${loc.name} 미리보기`} />}
                <p className="inv-loc-desc"><Tm text={loc.description} /></p>

                {isLocation && (
                  <>
                    {!loc.visited && (
                      <>
                        <Button tone="primary" block disabled={blocked || noCharges} onClick={() => setPending({ kind: 'location', loc, roundIndex })}>
                          이 장소 조사하기
                        </Button>
                        {whyDisabled && <p className="inv-why">{whyDisabled}</p>}
                      </>
                    )}
                    {(place?.detailImage || found.length > 0) && (
                      <div className="inv-detail">
                        {place?.detailImage && (
                          <>
                            <h4>조사한 현장 모습</h4>
                            <GameImage image={place.detailImage} token={token} fallbackAlt={`${loc.name} 상세`} />
                          </>
                        )}
                        {found.length > 0 && (
                          <>
                            <h4>이 장소에서 얻은 증거</h4>
                            <FoundEvidence cards={found} token={token} currentRound={roundTitle} label={`${loc.name}에서 얻은 증거`} {...shareProps} />
                          </>
                        )}
                        {loc.visited && (
                          <p className="inv-why">이번 라운드에 조사한 장소입니다. 다시 보는 것은 조사 기회를 쓰지 않습니다.</p>
                        )}
                      </div>
                    )}
                  </>
                )}

                {!isLocation && (
                  <ul className="inv-sealed-list">
                    {(loc.cards ?? []).map((c) => {
                      const opened = mine.find((m) => m.ref === c.ref)
                      return (
                        <li key={c.ref} className="inv-sealed">
                          <div className="inv-sealed-head">
                            <Icon name={c.opened ? 'file' : 'lock'} />
                            <span className="inv-sealed-title"><NameText text={c.title} /></span>
                            {c.opened && <Badge tone="ok">열람함</Badge>}
                          </div>
                          {!c.opened && <p className="inv-sealed-teaser"><Tm text={c.teaser} /></p>}
                          {c.opened ? (
                            opened ? (
                              <FoundEvidence cards={[opened]} token={token} currentRound={roundTitle} label={`${c.title} 다시 보기`} {...shareProps} />
                            ) : (
                              <Button small onClick={onOpenBoard}>증거함에서 보기</Button>
                            )
                          ) : (
                            <>
                              <Button small tone="primary" disabled={blocked || noCharges} onClick={() => setPending({ kind: 'card', card: c, place: loc.name, roundIndex })}>
                                봉인 열기
                              </Button>
                              {whyDisabled && <p className="inv-why">{whyDisabled}</p>}
                            </>
                          )}
                        </li>
                      )
                    })}
                  </ul>
                )}
              </Card>
            </li>
          )
        })}
      </ul>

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

      <ShareSheet card={shareTarget} onClose={closeShare} onConfirm={(c) => void doShare(c)} />

      <Sheet open={pending !== null} onClose={closeSheet} title={pending?.kind === 'card' ? '이 증거를 열까요?' : '이 장소를 조사할까요?'}>
        {pending && (
          <div className="inv-confirm">
            <p className="inv-confirm-name"><NameText text={pending.kind === 'location' ? pending.loc.name : `${pending.card.title} (${pending.place})`} /></p>
            <p>
              {pending.kind === 'location'
                ? '확정 후 변경할 수 없고 조사 기회 1회가 사용됩니다. 같은 라운드에 같은 장소를 다시 보는 것은 무료입니다.'
                : '여는 것은 확정이며 되돌릴 수 없고 조사 기회 1회가 사용됩니다.'}
            </p>
            <p className="inv-after">
              내 남은 기회 {inv.chargesLeft}회 → {Math.max(0, inv.chargesLeft - 1)}회
            </p>
            <div className="inv-actions">
              <Button tone="primary" disabled={blocked || noCharges} onClick={() => void confirm()}>
                {pending.kind === 'location' ? '조사 확정' : '열기 확정'}
              </Button>
              <Button onClick={closeSheet}>취소</Button>
            </div>
          </div>
        )}
      </Sheet>
    </section>
  )
}
