import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Icon } from './index.tsx'
import { ToastCtx, type ToastTone } from './toast.ts'
import './feedback.css'

export function Spinner({ label = '불러오는 중' }: { label?: string }) {
  return (
    <span className="cf-spinner" role="status">
      <span className="cf-spinner__ring" aria-hidden="true" />
      <span className="cf-spinner__label">{label}</span>
    </span>
  )
}

export function EmptyState({ title, children, action, icon = 'file' }: { title: string; children?: ReactNode; action?: ReactNode; icon?: string }) {
  return (
    <div className="cf-empty">
      <Icon name={icon} size={32} />
      <h3>{title}</h3>
      {children && <p className="muted">{children}</p>}
      {action}
    </div>
  )
}

export type ConnectionState = 'connecting' | 'connected' | 'reconnecting' | 'polling' | 'offline'
const CONN_TEXT: Record<ConnectionState, string> = { connecting: '연결 확인 중…', connected: '연결됨', reconnecting: '재연결 중', polling: '주기적 갱신 중', offline: '오프라인' }
/** 색만이 아니라 아이콘+글자로 연결 상태를 표시하는 알약. */
export function ConnectionPill({ status, live = true }: { status: ConnectionState; live?: boolean }) {
  return (
    <span className={`cf-pill cf-pill--${status}`} role={live ? 'status' : undefined}>
      <Icon name={status === 'connected' ? 'check' : 'wifi'} size={16} />
      {CONN_TEXT[status]}
    </span>
  )
}

interface ToastItem { id: number; text: string; tone: ToastTone }

/** 앱 루트에 한 번 감싼다. 알림 영역은 aria-live 로 읽히고, 닫기 버튼이 있다. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const seq = useRef(0)
  const timers = useRef(new Map<number, number>())
  const dismiss = useCallback((id: number) => {
    setItems((l) => l.filter((t) => t.id !== id))
    const h = timers.current.get(id)
    if (h) { window.clearTimeout(h); timers.current.delete(id) }
  }, [])
  const show = useCallback((text: string, tone: ToastTone = 'default', ms = 4000) => {
    const id = ++seq.current
    setItems((l) => [...l.slice(-2), { id, text, tone }])
    timers.current.set(id, window.setTimeout(() => dismiss(id), ms))
  }, [dismiss])
  useEffect(() => { const t = timers.current; return () => { t.forEach((h) => window.clearTimeout(h)) } }, [])
  const api = useMemo(() => ({ show }), [show])
  return (
    <ToastCtx.Provider value={api}>
      {children}
      <div className="cf-toasts" aria-live="polite" aria-relevant="additions">
        {items.map((t) => (
          <div key={t.id} className={`cf-toast cf-toast--${t.tone}`}>
            <span>{t.text}</span>
            <button type="button" className="cf-toast__x" aria-label="알림 닫기" onClick={() => dismiss(t.id)}>
              <Icon name="close" size={18} />
            </button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}
