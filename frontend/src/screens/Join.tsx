import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, errorMessage, get, isTransient, post, postPlain } from '../api/client.ts'
import { saveSession } from '../api/session.ts'
import type { StoredSession } from '../api/session.ts'
import type { JoinResponse, PreviewDTO, RecoverResponse } from '../api/types.ts'
import { useAutoRetry } from '../hooks/useAutoRetry.ts'
import { isLobbyStatus, navigate } from '../nav.ts'
import { Banner, Button, Card, Input } from '../ui/index.tsx'
import { ErrorScreen } from './ErrorScreen.tsx'
import type { ErrorKind } from './ErrorScreen.tsx'
import './screens.css'

const JOIN_ERRORS: Record<string, string> = {
  room_full: '방이 가득 찼습니다.',
  room_started: '이미 게임이 시작된 방입니다. 이전에 참가했다면 아래에서 접속을 복구하세요.',
  room_closed: '닫힌 방이라 참가할 수 없습니다.',
  nickname_taken: '이미 사용 중인 닉네임입니다. 다른 닉네임을 입력해 주세요.',
}

/** 이 기기에 저장돼 있던 토큰이 401 이 된 뒤: 방은 남아 있다 → 토큰만 무효. */
const AUTH_LOST_NOTICE = '이 기기의 입장 정보가 더 이상 유효하지 않습니다. 다른 기기에서 복구 코드를 사용했을 수 있습니다.'
const AUTH_LOST_HOW =
  "새 복구 코드는 지금 그 좌석으로 접속해 있는 기기의 '내 역할' 탭에서 발급합니다. 좌석 번호를 모르면 그 기기의 닉네임 옆이나 다른 참가자의 '인물' 탭에서 확인하세요."
const FINISHED_NOTICE = '게임이 끝난 방이라 새로 참가할 수 없습니다. 이 게임에 참가했다면 복구 코드로 결과를 다시 볼 수 있습니다.'

function previewErrorKind(e: unknown, code: string, authLost: boolean): ErrorKind {
  if (isTransient(e)) return 'offline'
  if (e instanceof ApiError) {
    if (e.status === 404 && authLost) return 'room_gone'
    if (e.status === 404) return code.length === 6 ? 'room_not_found' : 'invalid_code'
    if (e.status === 410 || e.code === 'room_closed') return 'room_expired'
  }
  return 'generic'
}

export function Join({
  code,
  authLost = false,
  lostSeat = null,
  onSession,
}: {
  code: string
  /** 저장된 토큰이 401 로 거절되어 이 화면에 온 경우. 미리보기 한 번의 결과로 '방 삭제'와 '토큰 무효'를 구분한다. */
  authLost?: boolean
  /** 거절되기 전에 이 기기가 쓰던 좌석 번호 (복구 칸에 미리 채운다). */
  lostSeat?: number | null
  onSession: (s: StoredSession) => void
}) {
  const [preview, setPreview] = useState<PreviewDTO | null>(null)
  const [previewError, setPreviewError] = useState<ErrorKind | null>(null)
  const [reload, setReload] = useState(0)
  const [failures, setFailures] = useState(0)
  const [nickname, setNickname] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [seatNo, setSeatNo] = useState(() => (lostSeat ? String(lostSeat) : ''))
  const [recCode, setRecCode] = useState('')
  const [recBusy, setRecBusy] = useState(false)
  const [recError, setRecError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    get<PreviewDTO>(`/rooms/${encodeURIComponent(code)}/preview`)
      .then((p) => {
        if (!cancelled) {
          setPreviewError(null)
          setPreview(p)
        }
      })
      .catch((e: unknown) => {
        if (cancelled) return
        setPreviewError(previewErrorKind(e, code, authLost))
        setFailures((n) => n + 1)
      })
    return () => {
      cancelled = true
    }
  }, [code, reload, authLost])

  const retry = useCallback(() => {
    setPreviewError(null)
    setReload((n) => n + 1)
  }, [])

  useAutoRetry(previewError === 'offline', () => setReload((n) => n + 1), failures)

  const join = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    const nick = nickname.trim()
    if (!nick) {
      setError('닉네임을 입력해 주세요.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const r = await post<JoinResponse>(`/rooms/${encodeURIComponent(code)}/join`, { nickname: nick })
      const s = { token: r.token, playerId: r.playerId, seatNo: r.seatNo }
      saveSession(code, s)
      onSession(s)
    } catch (err) {
      setError(err instanceof ApiError && JOIN_ERRORS[err.code] ? JOIN_ERRORS[err.code] : errorMessage(err))
      setBusy(false)
    }
  }

  const recover = async (e: FormEvent) => {
    e.preventDefault()
    if (recBusy) return
    const n = Number(seatNo)
    if (!Number.isInteger(n) || n < 1 || !recCode.trim()) {
      setRecError('좌석 번호와 복구 코드를 입력해 주세요.')
      return
    }
    setRecBusy(true)
    setRecError(null)
    try {
      const r = await postPlain<RecoverResponse>(`/rooms/${encodeURIComponent(code)}/recover`, {
        seatNo: n,
        recoveryCode: recCode.trim(),
      })
      const s = { token: r.token, playerId: r.playerId, seatNo: n }
      saveSession(code, s)
      setRecCode('')
      onSession(s)
    } catch (err) {
      setRecError(
        err instanceof ApiError && err.code === 'invalid_recovery'
          ? '좌석 번호 또는 복구 코드가 올바르지 않거나 만료되었습니다.'
          : errorMessage(err),
      )
      setRecBusy(false)
    }
  }

  if (previewError) {
    const retryable = previewError === 'offline' || previewError === 'generic'
    return <ErrorScreen kind={previewError} onRetry={retryable ? retry : undefined} onHome={() => navigate('/')} />
  }

  const status = preview?.status.toUpperCase()
  // 중단된 방은 참가도 복구도 의미가 없다.
  if (status === 'ABORTED') return <ErrorScreen kind="aborted" onHome={() => navigate('/')} />

  const lobby = preview ? isLobbyStatus(preview.status) : true
  const full = preview ? preview.joined >= preview.targetPlayers : false

  return (
    <div className="page">
      <h1>방 <span className="cf-code">{code}</span></h1>
      {authLost && preview && (
        <Banner tone="warn">
          <p>{AUTH_LOST_NOTICE}</p>
          <p>{AUTH_LOST_HOW}</p>
          {lostSeat ? <p>이 기기가 쓰던 좌석은 {lostSeat}번입니다.</p> : null}
          {lobby && <p>아직 대기실이므로 아래에서 다시 참가할 수도 있습니다.</p>}
        </Banner>
      )}
      {preview && (
        <Card>
          <h2 className="cf-title">{preview.scenarioTitle}</h2>
          <p>
            참가 인원 {preview.joined} / {preview.targetPlayers}명
          </p>
          {!lobby && <Banner tone="warn">{status === 'FINISHED' ? FINISHED_NOTICE : JOIN_ERRORS.room_started}</Banner>}
          {lobby && full && <Banner tone="warn">{JOIN_ERRORS.room_full}</Banner>}
        </Card>
      )}

      {preview && lobby && (
        <Card aria-labelledby="join-h">
          <h2 id="join-h">참가하기</h2>
          <form onSubmit={(e) => void join(e)} noValidate>
            <Input label="내 닉네임" value={nickname} maxLength={12} onChange={(e) => setNickname(e.target.value)} autoComplete="off" error={error} />
            <Button tone="primary" block type="submit" disabled={busy}>
              {busy ? '참가 중...' : '참가'}
            </Button>
          </form>
        </Card>
      )}

      <Card aria-labelledby="recover-h">
        <details className="cf-recover" open={authLost || !lobby || full}>
          <summary><h2 id="recover-h">접속 복구</h2></summary>
          <p>기기를 바꾸었거나 접속이 끊겼다면, 이전에 발급한 개인 복구 코드로 같은 좌석에 다시 들어올 수 있습니다.</p>
          <form onSubmit={(e) => void recover(e)} noValidate>
            <Input label="좌석 번호" inputMode="numeric" value={seatNo} onChange={(e) => setSeatNo(e.target.value)} autoComplete="off" />
            <Input
              label="복구 코드 (XXXX-XXXX)"
              value={recCode}
              onChange={(e) => setRecCode(e.target.value)}
              autoCapitalize="characters"
              autoComplete="off"
              spellCheck={false}
              error={recError}
            />
            <Button block type="submit" disabled={recBusy}>
              {recBusy ? '확인 중...' : '복구하기'}
            </Button>
          </form>
        </details>
      </Card>

      <Button tone="ghost" onClick={() => navigate('/')}>
        처음 화면으로
      </Button>
    </div>
  )
}
