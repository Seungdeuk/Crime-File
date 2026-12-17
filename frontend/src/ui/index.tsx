import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type CSSProperties, type HTMLAttributes, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useLayer } from './layers.ts'
import { trimSeconds } from './time.ts'
import { useSheetDrag } from './useSheetDrag.ts'
import './ui.css'

/** CRIME FILE 공통 컴포넌트. 화면 코드는 raw 색·간격을 쓰지 않고 이 컴포넌트와 styles/tokens.css 변수만 쓴다. */

type Tone = 'default' | 'primary' | 'danger' | 'case' | 'ghost'

export function Button({
  tone = 'default', block, small, className = '', type = 'button', ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone; block?: boolean; small?: boolean }) {
  const cls = ['cf-btn', tone !== 'default' && `cf-btn--${tone}`, block && 'cf-btn--block', small && 'cf-btn--sm', className].filter(Boolean).join(' ')
  return <button type={type} className={cls} {...rest} />
}

export function Card({ className = '', ...rest }: HTMLAttributes<HTMLElement>) {
  return <section className={`cf-card ${className}`.trim()} {...rest} />
}

/** 수사 문서(종이). stamp 가 있으면 우상단에 붉은 도장 (예: "극비"). */
export function Doc({ stamp, className = '', children, ...rest }: HTMLAttributes<HTMLElement> & { stamp?: string }) {
  return (
    <article className={`cf-doc ${stamp ? 'cf-doc--stamp' : ''} ${className}`.trim()} data-stamp={stamp} {...rest}>
      {children}
    </article>
  )
}

/** 노란 증거 마커. 번호나 짧은 글자만. 증거의 중요도를 뜻하지 않는다 (모든 카드가 같은 모양). */
export function Marker({ children }: { children: ReactNode }) {
  return <span className="cf-marker" aria-hidden="true">{children}</span>
}

export function Badge({ tone = 'default', children }: { tone?: 'default' | 'host' | 'ok' | 'case'; children: ReactNode }) {
  return <span className={`cf-badge ${tone === 'default' ? '' : `cf-badge--${tone}`}`.trim()}>{children}</span>
}

export function Banner({ tone = 'default', children, role }: { tone?: 'default' | 'warn' | 'error' | 'ok'; children: ReactNode; role?: 'status' | 'alert' }) {
  return <div className={`cf-banner ${tone === 'default' ? '' : `cf-banner--${tone}`}`.trim()} role={role ?? (tone === 'error' ? 'alert' : 'status')}>{children}</div>
}

export interface TabDef<T extends string> { id: T; label: string; badge?: ReactNode; icon?: string }
/** `slide` 이면 같은 너비 칸에 선택 표시 막대가 미끄러진다. 아이콘은 하단 탭에서만 보인다(CSS). */
export function Tabs<T extends string>({ tabs, value, onChange, label, slide }: { tabs: TabDef<T>[]; value: T; onChange: (id: T) => void; label: string; slide?: boolean }) {
  const at = Math.max(0, tabs.findIndex((t) => t.id === value))
  return (
    <div className={`cf-tabs${slide ? ' cf-tabs--slide' : ''}`} role="tablist" aria-label={label} style={slide ? ({ '--cf-tab-n': tabs.length, '--cf-tab-i': at } as CSSProperties) : undefined}>
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" className="cf-tab" aria-selected={t.id === value} onClick={() => onChange(t.id)}>
          {t.icon && <span className="cf-tab__icon"><Icon name={t.icon} size={22} /></span>}
          <span className="cf-tab__label">{t.label}</span>{t.badge}
        </button>
      ))}
      {slide && <span className="cf-tabs__ind" aria-hidden="true" />}
    </div>
  )
}

const FOCUSABLE = 'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])'

/** 모바일 바텀시트 / 데스크톱 모달. Esc·바깥 터치로 닫힘, 열릴 때 포커스 이동, Tab 은 시트 안에서만 순환, 닫히면 원래 위치로 복귀. */
export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const titleId = useId()
  const closeRef = useRef(onClose)
  const isTop = useLayer(open, onClose)
  useEffect(() => { closeRef.current = onClose }, [onClose])
  const drag = useSheetDrag(onClose)
  const [wasOpen, setWasOpen] = useState(open)
  if (wasOpen !== open) {
    setWasOpen(open)
    if (!open) drag.reset()
  }
  useEffect(() => {
    if (!open) return
    const prev = document.activeElement as HTMLElement | null
    ref.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (!isTop()) return // 이미지 뷰어 등 더 위에 열린 층이 키를 처리한다
      if (e.key === 'Escape') { closeRef.current(); return }
      if (e.key !== 'Tab' || !ref.current) return
      const items = Array.from(ref.current.querySelectorAll<HTMLElement>(FOCUSABLE))
      if (items.length === 0) { e.preventDefault(); ref.current.focus(); return }
      const first = items[0]
      const last = items[items.length - 1]
      const active = document.activeElement
      if (e.shiftKey && (active === first || active === ref.current || !ref.current.contains(active))) { e.preventDefault(); last.focus() }
      else if (!e.shiftKey && (active === last || !ref.current.contains(active))) { e.preventDefault(); first.focus() }
    }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); prev?.focus?.() }
  }, [open, isTop])
  if (!open) return null
  // body 로 꺼내 그려, 진입 애니메이션이 걸린 카드 안에서 열려도 화면 기준으로 놓이게 한다.
  return createPortal(
    <div className="cf-sheet-backdrop" onClick={onClose}>
      <div ref={ref} className={`cf-sheet${drag.full ? ' cf-sheet--full' : ''}`} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} onClick={(e) => e.stopPropagation()}>
        <div className="cf-sheet__drag" {...drag.handlers}>
          <span className="cf-sheet__grip" aria-hidden="true" />
          <div className="cf-sheet__head">
            <h3 id={titleId} style={{ margin: 0 }}>{trimSeconds(title)}</h3>
            <Button small tone="ghost" onClick={onClose} aria-label="닫기">닫기</Button>
          </div>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  )
}

export function Skeleton({ height = '1.2em', width = '100%' }: { height?: string; width?: string }) {
  return <div className="cf-skeleton" style={{ height, width }} aria-hidden="true" />
}

/** 실제 콘텐츠 모양의 자리 표시. doc: 초상화+문서 줄, list: 번호표+두 줄 목록. */
export function SkeletonShape({ kind, label }: { kind: 'doc' | 'list'; label: string }) {
  return (
    <div className={`cf-shape cf-shape--${kind}`} aria-busy="true" aria-label={label}>
      {kind === 'doc' ? (
        <>
          <div className="cf-shape__row">
            <Skeleton height="5rem" width="4rem" />
            <div className="cf-shape__lines"><Skeleton width="60%" /><Skeleton width="40%" /></div>
          </div>
          <Skeleton /><Skeleton width="92%" /><Skeleton width="78%" />
        </>
      ) : (
        [0, 1, 2].map((i) => (
          <div key={i} className="cf-shape__row">
            <Skeleton height="2rem" width="2rem" />
            <div className="cf-shape__lines"><Skeleton width="70%" /><Skeleton width="45%" /></div>
          </div>
        ))
      )}
    </div>
  )
}

export function ProgressBar({ value, label }: { value: number; label: string }) {
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)))
  return <div className="cf-progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}><span style={{ width: `${pct}%` }} /></div>
}

/** 인라인 SVG 아이콘 (이미지 요청 없음). stroke 는 currentColor. */
const PATHS: Record<string, string> = {
  star: 'M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z',
  search: 'M11 4a7 7 0 105 12l4 4M11 4a7 7 0 010 14',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 100 6 3 3 0 000-6',
  lock: 'M6 11h12v9H6zM8 11V8a4 4 0 018 0v3',
  unlock: 'M6 11h12v9H6zM8 11V8a4 4 0 017.8-1.3',
  map: 'M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2zM9 4v14M15 6v14',
  pin: 'M12 21s6-6 6-11a6 6 0 10-12 0c0 5 6 11 6 11zM12 8a2 2 0 100 4 2 2 0 000-4',
  file: 'M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6',
  user: 'M12 12a4 4 0 100-8 4 4 0 000 8zM4 21a8 8 0 0116 0',
  clock: 'M12 3a9 9 0 100 18 9 9 0 000-18zM12 7v5l3 2',
  check: 'M5 12l5 5 9-10',
  close: 'M6 6l12 12M18 6L6 18',
  zoomin: 'M11 4a7 7 0 105 12l4 4M8 11h6M11 8v6',
  zoomout: 'M11 4a7 7 0 105 12l4 4M8 11h6',
  fullscreen: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5',
  wifi: 'M2 9a15 15 0 0120 0M5 13a10 10 0 0114 0M8.5 16.5a5 5 0 017 0M12 20h.01',
  pause: 'M8 5v14M16 5v14',
  people: 'M9 11a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM2.5 20a6.5 6.5 0 0113 0M16 4.5a3.5 3.5 0 010 6.4M18 14.2a6.5 6.5 0 013.5 5.8',
}
export function Icon({ name, size = 20, label }: { name: keyof typeof PATHS | string; size?: number; label?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <path d={PATHS[name] ?? PATHS.file} />
    </svg>
  )
}

export { Chip, Field, Fieldset, Input, RadioCard, Textarea, type FieldProps } from './forms.tsx'
export { ConnectionPill, EmptyState, Spinner, ToastProvider, type ConnectionState } from './feedback.tsx'
export type { ToastTone } from './toast.ts'
