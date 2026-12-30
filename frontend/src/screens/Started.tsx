import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import {usePersonal} from './game/usePersonal.ts'
import { Identity, PersonalCards, Secret, TableEffects } from './game/Table.tsx'
import { Sheet } from '../ui/index.tsx'
import type { RoleCardDTO, StateDTO } from '../api/types.ts'
import { BoardProvider } from '../components/BoardContext.tsx'
import EvidenceBoard from '../components/EvidenceBoard.tsx'
import { boardAvailable, playerLabel, screenKind, untimedOpening } from '../game/names.ts'
import type { ConnStatus } from '../hooks/useRoomState.ts'
import { Button, Card, SkeletonShape, Tabs, type TabDef } from '../ui/index.tsx'
import { NameHighlights } from '../ui/NameHighlight.tsx'
import '../game.css'
import { CaseFileSheet } from './game/CaseFileSheet.tsx'
import { Discussion } from './game/Discussion.tsx'
import { FinalDefense } from './game/FinalDefense.tsx'
import { InvestigationPanel } from './game/InvestigationPanel.tsx'
import { MiniTimer } from './game/MiniTimer.tsx'
import { CaseImages, PeoplePanel, type SkipImages } from './game/PeoplePanel.tsx'
import { useHeaderTooTall, useLargeText } from '../hooks/useLargeText.ts'
import { McCard, Notices, StatusBar } from './game/PhaseHeader.tsx'
import { Recovery } from './game/Recovery.tsx'
import { ResultPanel } from './game/ResultPanel.tsx'
import { RoleCard } from './game/RoleCard.tsx'
import { Opening } from './game/Opening.tsx'
import { ReadyPanel } from './game/ReadyPanel.tsx'
import { RoundIntro } from './game/RoundIntro.tsx'
import { StageFooter } from './game/StageAction.tsx'
import { StaleNotice } from './game/StaleNotice.tsx'
import { ScenePanel } from './game/ScenePanel.tsx'
import { STEP_BODY_ID, StepGuide } from './game/StepGuide.tsx'
import { HelpSheet } from './game/Tutorial.tsx'
import { TruthPanel } from './game/TruthPanel.tsx'
import { VotePanel } from './game/VotePanel.tsx'
import { useGameNotices } from './game/useGameNotices.ts'
import { jumpToStep } from './game/jumpToStep.ts'
import { useNavHeight } from './game/useNavHeight.ts'

type Tab = 'play' | 'board' | 'role' | 'people'

interface Common {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  refresh: () => void
}

function PlayTab({ personal, code, token, state, onState, refresh, goBoard, active, onStale }: Common & { personal?: RoleCardDTO; goBoard: () => void; active: boolean; onStale: (stale: boolean) => void }) {
  const reveal = useRef<() => void>(null)
  const [read, setRead] = useState<{ code: string; player: string; token: string; round: number } | null>(null)
  const round = state.phase?.roundIndex ?? -1
  const player = state.you.playerId
  const seen = read?.code === code && read.player === player && read.token === token && read.round === round
  const status = state.room.status
  if (status === 'RESULT' || status === 'FINISHED') {
    const result = state.result
    return (
      <>
        {result ? (
          <ResultPanel state={state} result={result} />
        ) : (
          <Card>
            <p>결과를 불러오는 중...</p>
            <SkeletonShape kind="list" label="결과를 불러오는 중" />
          </Card>
        )}
        {result?.truth && <TruthPanel token={token} state={state} truth={result.truth} />}
      </>
    )
  }
  const kind = screenKind(state)
  const freeTalk = kind === 'introduction' && state.phase?.nextType === 'investigation'
  if (kind === 'role_read' && untimedOpening(state)) return <>
    {personal && <PersonalCards key={String(state.roundReady?.you)} role={personal} ready={()=>setRead({code,player,token,round})}/>}
    <ReadyPanel {...{code,token,state,onState,refresh}} allowStart={seen}/>
  </>
  if ((kind === 'briefing' && untimedOpening(state)) || freeTalk) {
    return (
      <>
         {freeTalk && personal ? <section className="desk-card desk-line"><small>나의 첫 대사</small><h2>{personal.firstLine || ('안녕하세요. 저는 '+personal.character.name+'입니다.')}</h2><p>{state.phase?.mcText}</p></section> : <Opening key={round} state={state} token={token} talk={freeTalk} />}
        <ReadyPanel code={code} token={token} state={state} onState={onState} refresh={refresh} />
      </>
    )
  }
  const body = () => {
    switch (kind) {
      case 'role_read':
        return <RoleCard code={code} token={token} state={state} active={active}
          revealRef={reveal} onRead={() => setRead({ code, player, token, round })} />
      case 'briefing':
        return <CaseImages token={token} state={state} />
      case 'introduction':
        return <PeoplePanel state={state} token={token} introduction />
      case 'investigation':
        return (
          <>
            <CaseImages token={token} state={state} onlyCurrentRound />
            <InvestigationPanel
              code={code}
              token={token}
              state={state}
              onState={onState}
              refresh={refresh}
              onOpenBoard={goBoard}
              onStale={onStale}
            />
          </>
        )
      case 'discussion':
      case 'midgame':
        return <Discussion state={state} token={token} midgame={kind === 'midgame'} onOpenBoard={goBoard} />
      case 'final_defense':
        return <FinalDefense state={state} token={token} onOpenBoard={goBoard} />
      case 'vote':
        return <VotePanel onOpenBoard={goBoard} code={code} token={token} state={state} onState={onState} refresh={refresh} />
      default:
        return null
    }
  }
  // 순서: 지금 할 일(안내 카드) → 진행자 안내 → 이 단계의 본문.
  // 사건 현장만은 그림이 먼저다: 폰 첫 화면에 그림이 보여야 한다.
  return (
    <>
      {kind === 'scene' && <ScenePanel token={token} state={state} />}
      <StepGuide openUnreadRole={kind === 'role_read' && !seen ? () => reveal.current?.() : undefined} code={code} token={token} state={state} onState={onState} refresh={refresh} />
      <McCard code={code} token={token} state={state} onState={onState} refresh={refresh} />
      <div id={STEP_BODY_ID}>{body()}</div>
    </>
  )
}

export function Started({
  code,
  token,
  state,
  clockOffset,
  connStatus,
  onState,
  refresh,
}: Common & { clockOffset: number; connStatus?: ConnStatus }) {
  const [tab, setTab] = useState<Tab>('play')
  // 한 번 열어 본 탭은 계속 마운트해 두고 hidden 으로만 가린다 (역할 카드 가림 상태·메모·필터 유지).
  const [visited, setVisited] = useState<Set<Tab>>(() => new Set<Tab>(['play']))
  const [caseFileOpen, setCaseFileOpen] = useState(false)
  const [staleRound, setStaleRound] = useState(false)
  const closeCaseFile = useCallback(() => setCaseFileOpen(false), [])
  const [helpOpen, setHelpOpen] = useState(false)
  const closeHelp = useCallback(() => setHelpOpen(false), [])
  const [compact, setCompact] = useState(false)
  const reviewNote = useRef(false)
  const scrolls = useRef<Partial<Record<Tab, number>>>({})
  const tabsRef = useRef<HTMLDivElement>(null)
  const [headEl, setHeadEl] = useState<HTMLElement | null>(null)
  const large = useLargeText()
  // 큰 글자·낮은 화면에서는 고정 헤더가 화면을 덮으므로 sticky 를 풀고 탭은 줄 바꿈으로 보인다.
  const unstick = useHeaderTooTall(headEl, large)
  const hasBoard = boardAvailable(state)
  const beforeRoles = state.room.status === 'RUNNING' && state.phase?.roundIndex === 0 &&
    state.phase.type === 'briefing' && (untimedOpening(state) || !state.you.characterId)
  const playing = state.room.status === 'RUNNING' && (untimedOpening(state) || state.players.some(p=>p.publicAlibi))
  const cards = playing && untimedOpening(state)
  const table = playing && !cards && !beforeRoles
  const {role:personal,retry} = usePersonal(code,token,playing && !beforeRoles && !!state.you.characterId)
  const closeSheet=useCallback(()=>setTab('play'),[])
  const active: Tab = cards || beforeRoles || (tab === 'board' && !hasBoard) ? 'play' : tab

  const select = useCallback(
    (t: Tab) => {
      scrolls.current[active] = window.scrollY
      setVisited((v) => (v.has(t) ? v : new Set(v).add(t)))
      setTab(t)
    },
    [active],
  )

  // 탭 전환 후 그 탭에서 보던 스크롤 위치로 돌아간다.
  useLayoutEffect(() => {
    if (active === 'board' && reviewNote.current) {
      reviewNote.current = false
      jumpToStep('#personal-note-heading')
      return
    }
    if (typeof window.scrollTo === 'function') {
      try {
        window.scrollTo(0, scrolls.current[active] ?? 0)
      } catch {
        // jsdom 등 스크롤 미지원 환경
      }
    }
  }, [active])

  // 메모 같은 글자를 입력하는 동안(모바일 키보드가 화면을 가림) 고정 헤더를 줄인다.
  useEffect(() => {
    const isTyping = (el: EventTarget | null) => el instanceof HTMLElement && (el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && (el as HTMLInputElement).type !== 'checkbox' && (el as HTMLInputElement).type !== 'radio'))
    const on = (e: FocusEvent) => { if (isTyping(e.target)) setCompact(true) }
    const off = () => setCompact(false)
    document.addEventListener('focusin', on)
    document.addEventListener('focusout', off)
    return () => {
      document.removeEventListener('focusin', on)
      document.removeEventListener('focusout', off)
    }
  }, [])

  useGameNotices(state, connStatus)
  useNavHeight(tabsRef, '--cf-tabs-h')

  // 다른 참가자가 새로 공개한 증거: 증거함을 볼 때까지 탭에 점을 단다. 접속할 때 이미 있던 것은 새것이 아니다.
  const sharedRefs = (state.evidence?.shared ?? []).map((c) => c.ref)
  const [seenShared, setSeenShared] = useState<ReadonlySet<string>>(() => new Set(sharedRefs))
  const myRefs = new Set((state.evidence?.mine ?? []).map((c) => c.ref))
  const unseen = sharedRefs.filter((r) => !seenShared.has(r) && !myRefs.has(r))
  if (active === 'board' && unseen.length > 0) setSeenShared(new Set(sharedRefs))
  const dot = unseen.length > 0 && active !== 'board' && (
    <span className="cf-tab__badge">
      <span className="sr-only">, 새로 공개된 증거 {unseen.length}건</span>
    </span>
  )

  const tabs: TabDef<Tab>[] = [
    { id: 'play', label: '진행', icon: 'clock' },
    ...(hasBoard ? [{ id: 'board' as const, label: '증거함', icon: 'file', badge: dot }] : []),
  ]
  if (!beforeRoles) tabs.push(
    { id: 'role', label: '내 역할', icon: 'lock' },
    { id: 'people', label: '인물', icon: 'people' },
  )

  const onTabKeys = (e: KeyboardEvent) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return
    const i = tabs.findIndex((t) => t.id === active)
    let n = i
    if (e.key === 'ArrowRight') n = (i + 1) % tabs.length
    if (e.key === 'ArrowLeft') n = (i - 1 + tabs.length) % tabs.length
    if (e.key === 'Home') n = 0
    if (e.key === 'End') n = tabs.length - 1
    e.preventDefault()
    select(tabs[n].id)
    window.setTimeout(() => tabsRef.current?.querySelectorAll<HTMLElement>('[role="tab"]')[n]?.focus(), 0)
  }

  // 같은 역할 카드·인물 패널·이미지를 진행 탭과 별도 탭에 두 번 마운트하지 않는다 (이미지·역할 조회 중복 방지).
  const running = state.room.status === 'RUNNING'
  const kind = screenKind(state)
  const shortcut = !table && active !== 'play' && (!running || kind === 'vote' || kind === 'role_read')
  const roleInPlay = running && kind === 'role_read'
  const peopleInPlay = running && kind === 'introduction' && state.phase?.nextType !== 'investigation'
  const skipImages: SkipImages | undefined = !running ? undefined : kind === 'briefing' ? 'all' : kind === 'scene' || kind === 'investigation' || kind === 'discussion' || kind === 'midgame' || kind === 'final_defense' ? 'currentRound' : undefined
  const caseFile = state.caseFile ?? null
  const panel = (t: Tab, label: string) => ({ role: 'tabpanel' as const, className: 'gm-panel', 'aria-label': label, hidden: active !== t })
  const elsewhere = (label: string) => (
    <Card>
      <p>{label}은(는) 지금 &apos;진행&apos; 탭에서 확인하고 있습니다.</p>
      <Button block onClick={() => select('play')}>진행 탭으로 이동</Button>
    </Card>
  )

  return (
    <BoardProvider code={code} token={token} state={state}>
    <NameHighlights state={state}>
    <div className={'page gm-shell'+(playing?' desk':'')+(cards?' opening-mode':'')}>
      <TableEffects state={state} offset={clockOffset}/>
      <h1 className="gm-title cf-title">{state.room.scenarioTitle}</h1>
      <p className="muted gm-me">
        {beforeRoles ? state.you.nickname : playerLabel(state.players.find(p => p.playerId === state.you.playerId) ?? state.you)} · 좌석 {state.you.seatNo}
      </p>
      <header ref={setHeadEl} className={`gm-head${compact ? ' gm-head--compact' : ''}${unstick ? ' gm-head--static' : ''}`}>
        {table && personal && <Identity key={state.phase?.roundIndex} role={personal}/>}
        <StatusBar
          state={state}
          clockOffset={clockOffset}
          connStatus={connStatus}
          refresh={refresh}
          onOpenCaseFile={caseFile ? () => setCaseFileOpen(true) : undefined}
          onOpenHelp={() => setHelpOpen(true)}
        />
        <div ref={tabsRef} className={`gm-nav${compact ? ' gm-nav--typing' : ''}`} onKeyDown={onTabKeys}>
          {table ? <nav className="desk-nav" aria-label="게임 도구">
           <button onClick={()=>select('role')}>내 비밀</button>
           <button onClick={()=>select('board')}>현장 단서 {dot}</button>
           <button onClick={()=>select('people')}>용의자 수첩</button>
          </nav> : !cards && !beforeRoles && <Tabs tabs={tabs} value={active} onChange={select} label="게임 화면 전환" slide />}
        </div>
      </header>
      {unstick && <MiniTimer state={state} clockOffset={clockOffset} head={headEl} reconnecting={connStatus === 'reconnecting'} />}
      <Notices state={state} />
      {staleRound && running && <StaleNotice onClose={() => setStaleRound(false)} />}
      <RoundIntro state={state} />
      {playing && !beforeRoles && !personal && <button className="desk-btn" onClick={retry}>역할 다시 불러오기</button>}
      {table && <Sheet open={tab!=='play'} onClose={closeSheet} title={tab==='role'?'내 비밀':tab==='people'?'용의자 수첩':'현장 단서'}>
       {tab==='role' && <>{personal && <Secret role={personal}/>}<details><summary>역할 전체 보기 · 주변을 확인하세요</summary><RoleCard code={code} token={token} state={state} active/></details><Recovery code={code} token={token}/></>}
       {tab==='people' && <>{state.players.filter(p=>p.playerId!==state.you.playerId).map(p=><p key={p.playerId}><b>{p.publicName} · {p.job}</b><br/>{p.publicAlibi || p.publicBio}</p>)}<PeoplePanel state={state} token={token} skipImages={skipImages}/></>}
       {tab==='board' && (hasBoard?<EvidenceBoard code={code} token={token} state={state} onState={onState} refresh={refresh} onStale={setStaleRound}/>:<p>아직 공개된 단서가 없습니다.</p>)}
      </Sheet>}

      <StageFooter visible={!compact} shortcut={shortcut ? (
        <Button block tone="primary" onClick={() => select('play')}>
          {!running ? '결과와 해설 보기' : kind === 'vote' ? '투표 화면으로' : '역할 숙지 화면으로'}
        </Button>
      ) : null}>
        <div {...panel('play', '진행')} hidden={!table && active !== 'play'}>
          <PlayTab personal={personal}
            code={code}
            token={token}
            state={state}
            onState={onState}
            refresh={refresh}
            goBoard={() => {
              reviewNote.current = kind === 'vote'
              select('board')
            }}
            active={active === 'play'}
            onStale={setStaleRound}
          />
        </div>
      </StageFooter>
      {!playing && visited.has('role') && (
        <div {...panel('role', '내 역할')}>
          {roleInPlay ? elsewhere('내 역할 카드') : <RoleCard code={code} token={token} state={state} active={active === 'role'} />}
          <Recovery code={code} token={token} />
        </div>
      )}
      {!playing && visited.has('people') && (
        <div {...panel('people', '인물')}>
          {peopleInPlay ? elsewhere('등장인물') : <PeoplePanel state={state} token={token} skipImages={skipImages} />}
        </div>
      )}
      {!playing && hasBoard && visited.has('board') && (
        <div {...panel('board', '증거함')}>
          <EvidenceBoard code={code} token={token} state={state} onState={onState} refresh={refresh} onStale={setStaleRound} />
        </div>
      )}
      <HelpSheet open={helpOpen} onClose={closeHelp} rules={caseFile?.rules ?? []} />
      {caseFile && (
        <CaseFileSheet
          open={caseFileOpen}
          onClose={closeCaseFile}
          caseFile={caseFile}
          currentRoundIndex={running ? (state.phase?.roundIndex ?? null) : null}
          sceneImage={state.images?.scene ?? null}
          token={token}
        />
      )}
    </div>
    </NameHighlights>
    </BoardProvider>
  )
}
