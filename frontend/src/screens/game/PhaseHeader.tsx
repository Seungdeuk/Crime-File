import { useEffect } from 'react'
import type { StateDTO } from '../../api/types.ts'
import type { ConnStatus } from '../../hooks/useRoomState.ts'
import { formatSeconds } from '../../hooks/useCountdown.ts'
import { useRoundClock } from '../../hooks/useRoundClock.ts'
import { useGameAction } from '../../hooks/useGameAction.ts'
import { phaseLabel } from '../../game/names.ts'
import { Badge, Banner, Button, Card, Icon } from '../../ui/index.tsx'
import { SecondsGroup, Tm } from '../../ui/TimeText.tsx'
import { StepProgress } from './StepProgress.tsx'
import { READY_PANEL_ID } from './ReadyPanel.tsx'
import { jumpToStep } from './jumpToStep.ts'
import './progress.css'

const CONN_TEXT: Record<ConnStatus, string> = {
  connecting: '연결 확인 중…',
  connected: '연결됨',
  reconnecting: '재연결 중',
  polling: '주기적 갱신 중',
}

/** 남은 시간의 원형 표시. 1초마다 다시 그리는 범위는 상태 바 안이다. */
function TimeRing({ value, low }: { value: number; low: boolean }) {
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)))
  return (
    <svg className={`gm-ring${low ? ' gm-ring--low' : ''}`} viewBox="0 0 36 36" role="progressbar" aria-label="라운드 남은 시간" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
      <circle className="gm-ring__track" cx="18" cy="18" r="15" />
      <circle className="gm-ring__left" cx="18" cy="18" r="15" pathLength={100} strokeDasharray="100" strokeDashoffset={100 - pct} />
    </svg>
  )
}

/** 상단 고정 상태 바: 라운드 이름, 남은 시간 + 진행 막대, 전원 동의 인원, 남은 조사 기회, 연결 상태. 새 서버 상태 없이 state 만 읽는다. */
export function StatusBar({
  state,
  clockOffset,
  connStatus,
  refresh,
  onOpenSiteMap,
  onOpenCaseFile,
  onOpenHelp,
  playActive = false,
}: {
  state: StateDTO
  clockOffset: number
  connStatus?: ConnStatus
  refresh: () => void
  onOpenSiteMap?: () => void
  onOpenCaseFile?: () => void
  onOpenHelp?: () => void
  playActive?: boolean
}) {
  const phase = state.phase ?? null
  const status = state.room.status
  const { ended, paused, left, shown, low, label } = useRoundClock(state, clockOffset)

  // 카운트다운이 0 인데 새 상태가 오지 않으면(푸시 유실) 서버에 다시 묻는다.
  useEffect(() => {
    if (left !== 0 || paused) return
    const id = window.setInterval(refresh, 2500)
    return () => window.clearInterval(id)
  }, [left, paused, refresh])

  const name = ended ? (status === 'FINISHED' ? '사건 종결' : '결과 발표') : (phase?.title ?? '게임 시작')
  const kind = ended ? '' : phaseLabel(state)
  const rr = state.roundReady
  const showReady = !ended && phase?.advanceMode === 'all_ready' && phase.stage === 'main' && rr
  const charges = state.investigation?.chargesLeft
  const showCharges = !ended && phase?.type === 'investigation' && charges != null
  const frac = phase && shown != null && phase.durationSec > 0 ? shown / phase.durationSec : 0
  const conn = connStatus ?? 'connected'

  return (
    <section className="gm-status" aria-label="진행 상태">
      <div className="gm-status__top">
        <div className="gm-status__name">
          {kind && <span className="gm-status__kind">{kind}</span>}
          <h2>{name}</h2>
        </div>
        <div className="gm-status__tools">
          {onOpenHelp && (
            <Button small tone="ghost" onClick={onOpenHelp} aria-label="도움말 열기">
              도움말
            </Button>
          )}
          {onOpenCaseFile && (
            <Button small tone="ghost" onClick={onOpenCaseFile} aria-label="사건 기록 열기">
              <Icon name="file" size={16} /> 사건 기록
            </Button>
          )}
          {onOpenSiteMap && (
            <Button small tone="ghost" onClick={onOpenSiteMap} aria-label="현장 배치도 열기">
              <Icon name="map" size={16} /> 현장 배치도
            </Button>
          )}
          {shown != null && (
            <div className="gm-status__time">
              <TimeRing value={frac} low={low} />
              <div>
              <span className={`cf-timer${low ? ' cf-timer--low' : ''}`} aria-label={`남은 시간 ${formatSeconds(shown)}`}>
                {formatSeconds(shown)}
              </span>
              <span className="gm-status__timetext">{label}</span>
              </div>
            </div>
          )}
        </div>
      </div>
      <StepProgress state={state} />
      <div className="gm-status__chips">
        {paused && (
          <Badge tone="host">
            <Icon name="pause" size={14} /> 일시정지
          </Badge>
        )}
        {showReady && (playActive ? (
          <Button small onClick={() => jumpToStep('#' + READY_PANEL_ID)}>
            동의 {rr.count}/{rr.total}명 · {rr.you ? '취소' : '진행'} 위치로
          </Button>
        ) : (
          <span key={rr.count} className="cf-pop">
            <Badge tone={rr.count >= rr.total ? 'ok' : 'default'}>
              <Icon name="check" size={14} /> 동의 {rr.count}/{rr.total}명
            </Badge>
          </span>
        ))}
        {showCharges && (
          <Badge tone="case">
            <Icon name="search" size={14} /> {state.investigation?.mode === 'hotspot' ? `남은 장소 ${charges}곳` : `조사 기회 ${charges}회`}
          </Badge>
        )}
        <Badge tone={conn === 'connected' ? 'ok' : conn === 'connecting' ? 'default' : 'case'}>
          <Icon name="wifi" size={14} /> {CONN_TEXT[conn]}
        </Badge>
      </div>
    </section>
  )
}

function HostControls({
  code,
  token,
  state,
  onState,
  refresh,
}: {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  refresh: () => void
}) {
  const act = useGameAction(code, token, onState, refresh)
  const paused = state.phase?.paused ?? false
  return (
    <div className="gm-host">
      {paused ? (
        <Button tone="primary" small disabled={act.busy} onClick={() => void act.run('/resume')}>
          게임 재개
        </Button>
      ) : (
        <Button small disabled={act.busy} onClick={() => void act.run('/pause')}>
          일시정지 (방장)
        </Button>
      )}
      {act.error && <p className="error">{act.error}</p>}
    </div>
  )
}

/** 일시정지 안내 (상태 바 아래). 연결 끊김 안내는 Room 의 ConnBanner 가 맡고, 상태 바에는 연결 칩만 둔다. */
export function Notices({ state }: { state: StateDTO }) {
  const paused = state.phase?.paused ?? false
  return (
    <>
      {state.room.status === 'FINISHED' && state.result?.truth && (
        <p className="gm-step__goal">투표 결과 아래에서 사건의 진상과 인물별 결말을 확인하세요.</p>
      )}
      {paused && (
        <Banner tone="warn" role="alert">
          <strong>일시정지 중</strong>
          <p>방장이 재개할 때까지 모든 진행이 멈춥니다. 동의·조사 같은 버튼도 잠시 쓸 수 없습니다.</p>
        </Banner>
      )}
    </>
  )
}

/** 현재 라운드의 MC 안내. 방장에게는 일시정지/재개 버튼. */
export function McCard({
  code,
  token,
  state,
  onState,
  refresh,
}: {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  refresh: () => void
}) {
  const phase = state.phase
  if (!phase) {
    return (
      <Card>
        <p>진행자 안내를 기다리는 중입니다.</p>
      </Card>
    )
  }
  return (
    <Card className="gm-mc" aria-label="진행자 안내">
      <p className="gm-mc__label">MC 안내</p>
      <SecondsGroup source={phase.mcText}>
        <p className="gm-mc__text"><Tm text={phase.mcText} /></p>
      </SecondsGroup>
      {state.you.isHost && state.room.status === 'RUNNING' && (
        <HostControls code={code} token={token} state={state} onState={onState} refresh={refresh} />
      )}
    </Card>
  )
}
