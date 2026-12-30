import { markTutorialSeen, tutorialSeen } from '../api/session.ts'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, errorMessage, post } from '../api/client.ts'
import type { DuplicateStateResponse, StateDTO } from '../api/types.ts'
import { ConfirmButton } from '../components/ConfirmButton.tsx'
import { CopyButton } from '../components/CopyButton.tsx'
import { QrCode } from '../components/QrCode.tsx'
import { Badge, Banner, Button, Card, Icon, Sheet } from '../ui/index.tsx'
import { TutorialSheet } from './game/Tutorial.tsx'
import './screens.css'
import './lobby.css'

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
  const [tutorial, setTutorial] = useState(() => !tutorialSeen())
  const [invite, setInvite] = useState(false)
  const closeTutorial = useCallback(() => {markTutorialSeen(); setTutorial(false)}, [])
  const closeInvite = useCallback(() => setInvite(false), [])
  const started = useRef<string | null>(null)
  const { room, you, players } = state
  const joinUrl = room.joinUrl ?? fallbackJoinUrl(code)
  const base = `/rooms/${encodeURIComponent(code)}`

  const act = useCallback(async (path: string, body: Record<string, unknown>): Promise<boolean> => {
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
  }, [base, busy, onState, token])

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
  const canStart = !!state.canStart && you.isHost
  // 준비 상태가 바뀌기 전까지 한 번만 시도한다. 실패하면 방장이 직접 재시도한다.
  useEffect(() => {
    if (!canStart) {
      started.current = null
      return
    }
    if (busy || started.current === code) return
    const timer = window.setTimeout(() => {
      started.current = code
      void act('/start', {})
    }, 0)
    return () => window.clearTimeout(timer)
  }, [act, busy, canStart, code])

  return (
    <div className="page cf-lobby">
      <h1 className="cf-title">{room.scenarioTitle}</h1>
      <div className="cf-lobby__toolbar">
        <strong className="cf-code" aria-label={`방 코드 ${room.code}`}>{room.code}</strong>
        <Button onClick={() => setInvite(true)}>초대 QR</Button>
        <Button onClick={() => setTutorial(true)}>진행 방법</Button>
      </div>
      <TutorialSheet open={tutorial} onClose={closeTutorial} />
      <Sheet open={invite} onClose={closeInvite} title="친구 초대">
        <div className="center">
          <QrCode value={joinUrl} label="방 참가 QR 코드" />
          <p className="cf-url">{joinUrl}</p>
          <CopyButton text={joinUrl} label="초대 링크 복사" />
        </div>
      </Sheet>

      <Card className="cf-lobby__rules" aria-labelledby="lobby-rules">
        <h2 id="lobby-rules">10초 핵심 룰</h2>
        <ol>
          <li><strong>범인만 거짓말할 수 있어요.</strong><br />비밀은 숨겨도 질문에는 사실대로 답하세요.</li>
          <li>화면의 ‘첫 대사’를 읽고 대화를 시작하세요.</li>
          <li>토론이 끝나면 투표로 범인을 찾아내세요!</li>
        </ol>
      </Card>

      <Card aria-labelledby="lobby-players-h">
        <h2 id="lobby-players-h">참가자 {players.length}/{room.targetPlayers}명 <span aria-live="polite">준비 {readyCount}/{room.targetPlayers}명</span></h2>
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

      <div className="cf-lobby__actions">
        {error && <Banner tone="error">{error}</Banner>}
        <p className="muted">전원이 준비하면 자동으로 역할을 배정합니다.</p>
        {canStart && error && (
          <Button tone="primary" block disabled={busy} onClick={() => void act('/start', {})}>게임 시작 다시 시도</Button>
        )}
        <div className="cf-lobby__buttons">
          <Button tone={you.ready ? 'default' : 'primary'} disabled={busy} aria-pressed={you.ready} onClick={() => void act('/ready', { ready: !you.ready })}>
            {you.ready ? '준비 취소' : '역할 배정 준비 완료'}
          </Button>
          <ConfirmButton danger label="나가기" confirmText="방에서 나갈까요?" confirmLabel="나가기" disabled={busy} onConfirm={() => void leave()} />
        </div>
      </div>
    </div>
  )
}
