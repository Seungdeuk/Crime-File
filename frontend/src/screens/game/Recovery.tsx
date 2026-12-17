import { useState } from 'react'
import { errorMessage, post } from '../../api/client.ts'
import type { RecoveryCodeResponse } from '../../api/types.ts'
import { CopyButton } from '../../components/CopyButton.tsx'
import { Banner, Button, Card } from '../../ui/index.tsx'

export function Recovery({ code, token }: { code: string; token: string }) {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<RecoveryCodeResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)

  const issue = async () => {
    if (busy) return
    setConfirming(false)
    setBusy(true)
    setError(null)
    try {
      const path = `/rooms/${encodeURIComponent(code)}/me/recovery-code`
      let r = await post<RecoveryCodeResponse>(path, {}, token)
      // 응답이 유실돼 같은 요청이 재전송되면 서버는 코드 없이 중복 응답만 돌려준다. 새 요청으로 다시 발급한다.
      if (!r.recoveryCode) r = await post<RecoveryCodeResponse>(path, {}, token)
      if (!r.recoveryCode) throw new Error('복구 코드를 받지 못했습니다. 다시 시도해 주세요.')
      setResult(r)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  const onIssueClick = () => {
    if (result) setConfirming(true)
    else void issue()
  }

  return (
    <Card aria-label="접속 복구 코드">
      <h2>접속 복구 코드</h2>
      <p>기기를 바꾸거나 접속이 끊길 때를 대비해 개인 복구 코드를 발급해 두세요.</p>
      {result && (
        <div className="gm-recovery">
          <p className="gm-recovery__code" aria-label="복구 코드">{result.recoveryCode}</p>
          <CopyButton text={result.recoveryCode} label="코드 복사" />
          <Banner tone="warn">
            이 코드는 지금 한 번만 표시됩니다. 다른 사람에게 알려주지 마세요. 1회용이며{' '}
            <span className="cf-time">{new Date(result.expiresAt).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' })}</span>까지 유효합니다. 복구 시 좌석 번호가 함께 필요합니다.
          </Banner>
          <Button small tone="ghost" onClick={() => setResult(null)}>
            코드 숨기기
          </Button>
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {busy && <p className="muted" role="status">발급 중입니다. 응답이 늦어도 같은 요청이 중복 발급되지 않도록 자동으로 처리합니다.</p>}
      {confirming ? (
        <Banner tone="warn" role="alert">
          <p>새 코드를 발급하면 이전 복구 코드는 사용할 수 없습니다. 계속할까요?</p>
          <div className="row">
            <Button tone="primary" small onClick={() => void issue()}>
              새 코드 발급
            </Button>
            <Button small onClick={() => setConfirming(false)}>
              취소
            </Button>
          </div>
        </Banner>
      ) : (
        <Button disabled={busy} onClick={onIssueClick}>
          {busy ? '발급 중...' : result ? '새 코드 발급' : '복구 코드 발급'}
        </Button>
      )}
    </Card>
  )
}
