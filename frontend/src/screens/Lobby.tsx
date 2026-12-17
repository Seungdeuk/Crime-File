import { useCallback, useState } from 'react'
import { ApiError, errorMessage, post } from '../api/client.ts'
import { markTutorialSeen, tutorialSeen } from '../api/session.ts'
import type { DuplicateStateResponse, StateDTO } from '../api/types.ts'
import { ConfirmButton } from '../components/ConfirmButton.tsx'
import { CopyButton } from '../components/CopyButton.tsx'
import { QrCode } from '../components/QrCode.tsx'
import { Badge, Banner, Button, Card, Icon, ProgressBar } from '../ui/index.tsx'
import { TutorialSheet } from './game/Tutorial.tsx'
import './screens.css'

function fallbackJoinUrl(code: string): string {
  return `${window.location.origin}/r/${code}`
}

export function Lobby({
  code,
  token,
  state,
  onState,
  onLeft,
}: {
  code: string
  token: string
  state: StateDTO
  onState: (s: StateDTO) => void
  onLeft: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // 이 기기에서 처음 대기실에 들어오면 한 번 자동으로 연다.
  const [tutorial, setTutorial] = useState(() => !tutorialSeen())
  const closeTutorial = useCallback(() => {
    markTutorialSeen()
    setTutorial(false)
  }, [])
  const { room, you, players } = state
  const joinUrl = room.joinUrl ?? fallbackJoinUrl(code)
  const base = `/rooms/${encodeURIComponent(code)}`

  const act = async (path: string, body: Record<string, unknown>): Promise<boolean> => {
    if (busy) return false
    setBusy(true)
    setError(null)
    try {
      const r = await post<DuplicateStateResponse | { state?: StateDTO }>(`${base}${path}`, body, token)
      if ('state' in r && r.state) onState(r.state)
      return true
    } catch (e) {
      setError(errorMessage(e))
      return false
    } finally {
      setBusy(false)
    }
  }

  const leave = async () => {
    try {
      setBusy(true)
      await post(`${base}/leave`, {}, token)
      onLeft()
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onLeft()
      else setError(errorMessage(e))
      setBusy(false)
    }
  }

  const sorted = [...players].sort((a, b) => a.seatNo - b.seatNo)
  const readyCount = players.filter((p) => p.ready).length
  const full = players.length >= room.targetPlayers
  const allReady = players.length > 0 && readyCount === players.length
  const canStart = !!state.canStart

  return (
    <div className="page">
      <h1 className="cf-title">{room.scenarioTitle}</h1>
      <p className="lead">
        방 코드 <strong className="cf-code">{room.code}</strong> · {players.length}/{room.targetPlayers}명
      </p>

      <Button block onClick={() => setTutorial(true)}>
        <Icon name="file" /> 진행 방법
      </Button>
      <TutorialSheet open={tutorial} onClose={closeTutorial} />

      <Card className="center" aria-labelledby="lobby-qr-h">
        <h2 id="lobby-qr-h">초대 QR</h2>
        <QrCode value={joinUrl} label="방 참가 QR 코드" />
        <p className="cf-url">{joinUrl}</p>
        <CopyButton text={joinUrl} label="초대 링크 복사" />
      </Card>

      <Card aria-labelledby="lobby-players-h">
        <h2 id="lobby-players-h">참가자</h2>
        <ProgressBar value={players.length ? readyCount / players.length : 0} label={`준비 ${readyCount}/${players.length}명`} />
        <ul className="cf-players">
          {sorted.map((p) => (
            <li key={p.playerId} className="cf-player">
              <Icon name={p.connected ? 'wifi' : 'pause'} label={p.connected ? '접속 중' : '접속 끊김'} />
              <span className="cf-player__name">
                {p.seatNo}. {p.nickname}
                {p.playerId === you.playerId && ' (나)'}
              </span>
              {p.isHost && <Badge tone="host">방장</Badge>}
              <Badge tone={p.ready ? 'ok' : 'default'}>{p.ready ? '준비 완료' : '대기'}</Badge>
              {you.isHost && p.playerId !== you.playerId && (
                <ConfirmButton
                  small
                  label="방장 넘기기"
                  confirmText={`${p.nickname}님에게 방장을 넘길까요?`}
                  confirmLabel="넘기기"
                  disabled={busy}
                  onConfirm={() => void act('/transfer-host', { toPlayerId: p.playerId })}
                />
              )}
            </li>
          ))}
        </ul>
      </Card>

      <Card aria-labelledby="lobby-cond-h">
        <h2 id="lobby-cond-h">시작 조건</h2>
        <ul className="cf-checklist">
          <li className={full ? 'is-done' : ''}><Icon name={full ? 'check' : 'clock'} /> 정원 {players.length}/{room.targetPlayers}명 {full ? '(완료)' : '(대기)'}</li>
          <li className={allReady ? 'is-done' : ''}><Icon name={allReady ? 'check' : 'clock'} /> 전원 준비 {readyCount}/{players.length}명 {allReady ? '(완료)' : '(대기)'}</li>
        </ul>
        {!canStart && <p className="muted">{you.isHost ? '정원이 모두 모이고 전원이 준비하면 시작할 수 있습니다.' : '정원이 모이고 전원이 준비하면 방장이 게임을 시작합니다.'}</p>}
        {canStart && !you.isHost && <p className="muted">모두 준비되었습니다. 방장이 시작하기를 기다리는 중입니다.</p>}
      </Card>

      {error && <Banner tone="error">{error}</Banner>}

      <div className="cf-actions">
        <Button tone={you.ready ? 'default' : 'primary'} block disabled={busy} aria-pressed={you.ready} onClick={() => void act('/ready', { ready: !you.ready })}>
          {you.ready ? '준비 취소' : '준비 완료'}
        </Button>
        {you.isHost && (
          <Button tone="primary" block disabled={busy || !canStart} onClick={() => void act('/start', {})}>
            게임 시작
          </Button>
        )}
        <ConfirmButton danger label="나가기" confirmText="방에서 나갈까요?" confirmLabel="나가기" disabled={busy} onConfirm={() => void leave()} />
      </div>
    </div>
  )
}
