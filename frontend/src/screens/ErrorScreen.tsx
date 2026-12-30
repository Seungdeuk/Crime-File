import { Banner, Button, EmptyState, Spinner } from '../ui/index.tsx'

export type ErrorKind =
  | 'offline'
  | 'room_not_found'
  | 'room_expired'
  | 'invalid_code'
  | 'room_gone'
  | 'reconnecting'
  | 'polling'
  | 'aborted'
  | 'closed'
  | 'episode_not_found'
  | 'generic'

/** 스포일러·내부 정보(ID, 경로, 코드값)를 포함하지 않는 고정 문구만 쓴다. */
const ERROR_COPY: Record<ErrorKind, { title: string; body: string; icon: string }> = {
  offline: { title: '서버에 연결할 수 없습니다', body: '네트워크 상태를 확인해 주세요. 서버가 점검 중일 수도 있습니다. 연결되면 자동으로 다시 불러옵니다.', icon: 'wifi' },
  room_not_found: { title: '방을 찾을 수 없습니다', body: '방 코드를 다시 확인해 주세요. 방장에게 새 초대 링크를 받을 수도 있습니다.', icon: 'search' },
  room_expired: { title: '만료된 방입니다', body: '이 방은 이미 종료되었거나 오래되어 닫혔습니다. 새 방을 만들어 주세요.', icon: 'clock' },
  room_gone: { title: '방이 만료되었거나 삭제되었습니다', body: '오래되었거나 정리된 방입니다. 이 방에는 다시 들어갈 수 없으니 새 방을 만들어 주세요.', icon: 'clock' },
  invalid_code: { title: '올바르지 않은 방 코드입니다', body: '방 코드는 6자리입니다. 영문자(I, L, O 제외)와 숫자 2~9를 사용하세요. 초대 링크나 QR 코드로도 입장할 수 있습니다.', icon: 'lock' },
  reconnecting: { title: '다시 연결하는 중입니다', body: '연결이 끊겼습니다. 자동으로 다시 연결합니다. 잠시만 기다려 주세요.', icon: 'wifi' },
  polling: { title: '화면을 주기적으로 갱신하는 중입니다', body: '실시간 연결이 불안정해 몇 초마다 새로 불러옵니다. 게임은 계속할 수 있습니다.', icon: 'wifi' },
  aborted: { title: '게임이 중단되었습니다', body: '서버 점검 또는 시나리오 변경으로 이 방의 게임을 이어갈 수 없습니다.', icon: 'pause' },
  closed: { title: '방이 종료되었습니다', body: '이 방의 게임이 끝났습니다. 새 방을 만들어 다시 즐겨 보세요.', icon: 'file' },
  episode_not_found: { title: '에피소드를 찾을 수 없습니다', body: '목록에서 다른 에피소드를 선택해 주세요.', icon: 'file' },
  generic: { title: '문제가 발생했습니다', body: '잠시 후 다시 시도해 주세요.', icon: 'file' },
}

export function ErrorScreen({ kind, onRetry, onHome, retryLabel = '다시 시도', homeLabel = '처음 화면으로' }: { kind: ErrorKind; onRetry?: () => void; onHome?: () => void; retryLabel?: string; homeLabel?: string }) {
  const c = ERROR_COPY[kind]
  const transient = kind === 'reconnecting'
  return (
    <div className="page">
      <EmptyState
        icon={c.icon}
        title={c.title}
        action={
          <div className="stack cf-error__actions">
            {transient && <Spinner label="연결 중" />}
            {onRetry && <Button tone="primary" onClick={onRetry}>{retryLabel}</Button>}
            {onHome && <Button onClick={onHome}>{homeLabel}</Button>}
          </div>
        }
      >
        {c.body}
      </EmptyState>
    </div>
  )
}

/** 화면 일부에 쓰는 인라인 오류. */
export function InlineError({ kind, onRetry }: { kind: ErrorKind; onRetry?: () => void }) {
  const c = ERROR_COPY[kind]
  return (
    <Banner tone="error">
      <strong>{c.title}</strong>
      <p>{c.body}</p>
      {onRetry && <Button small onClick={onRetry}>다시 시도</Button>}
    </Banner>
  )
}
