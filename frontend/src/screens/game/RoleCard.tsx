import { useEffect, useImperativeHandle, type Ref, useLayoutEffect, useRef, useState, type KeyboardEvent, type TouchEvent } from 'react'
import { errorMessage, get, isTransient } from '../../api/client.ts'
import type { RoleCardDTO, StateDTO } from '../../api/types.ts'
import { useAutoRetry } from '../../hooks/useAutoRetry.ts'
import { Banner, Button, Card, Doc, Icon, SkeletonShape, Tabs } from '../../ui/index.tsx'
import { SecondsGroup } from '../../ui/TimeText.tsx'
import { RoleSections, type RoleSection } from './RoleSections.tsx'
import { loadRolePage, saveRolePage } from '../../api/session.ts'
import './roleDeck.css'

const SECTIONS: { id: RoleSection; label: string }[] = [
  { id: 'core', label: '핵심' },
  { id: 'relations', label: '관계' },
  { id: 'secrets', label: '비밀' },
  { id: 'movements', label: '행적' },
  { id: 'acting', label: '연기' },
]

interface Props {
  code: string
  token: string
  state: StateDTO
  active?: boolean
  revealRef?: Ref<() => void>
  onRead?: () => void
}

/**
 * 내 역할 카드. 가림 상태가 기본이고 "역할 열기"/"가리기"로 여닫는다.
 * `active` 가 false(다른 탭으로 이동)가 되거나, 화면이 가려지거나(잠금·백그라운드), 라운드가 바뀌면 다시 가린다.
 */
export function RoleCard(props: Props) {
  // 복구·재입장 후 이전 세션의 카드나 열림 상태를 재사용하지 않는다.
  const [session, setSession] = useState({ token: props.token, revision: 0 })
  if (session.token !== props.token) setSession({ token: props.token, revision: session.revision + 1 })
  return <PrivateDeck key={`${props.code}:${props.state.you.playerId}:${session.revision}`} {...props} />
}

function PrivateDeck({ code, token, state, active = true, revealRef, onRead }: Props) {
  const [role, setRole] = useState<RoleCardDTO | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [retryable, setRetryable] = useState(false)
  const [reload, setReload] = useState(0)
  const [failures, setFailures] = useState(0)
  const [open, setOpen] = useState(false)
  const bookmark = `crimefile:role-page:${code}:${state.you.playerId}`
  const [resume, setResume] = useState(() => loadRolePage(bookmark, SECTIONS.length))
  const [page, setPage] = useState(0)
  const [backwards, setBackwards] = useState(false)
  const { id: section, label } = SECTIONS[page]
  const [newUpdates, setNewUpdates] = useState(0)
  const knownUpdates = useRef<Set<string> | null>(null)
  const roundIndex = state.phase?.roundIndex ?? -1

  // 탭을 떠나거나 라운드가 바뀌면 다시 가린다 (렌더 중 파생: 이전 값과 비교).
  const [prevActive, setPrevActive] = useState(active)
  const [prevRound, setPrevRound] = useState(roundIndex)
  if (prevActive !== active || prevRound !== roundIndex) {
    setPrevActive(active)
    setPrevRound(roundIndex)
    if (!active || prevRound !== roundIndex) setOpen(false)
  }

  // 화면 잠금·앱 전환(백그라운드)에서 즉시 가린다.
  useEffect(() => {
    const hide = () => {
      if (document.visibilityState === 'hidden') setOpen(false)
    }
    const hideNow = () => setOpen(false)
    document.addEventListener('visibilitychange', hide)
    window.addEventListener('pagehide', hideNow)
    return () => {
      document.removeEventListener('visibilitychange', hide)
      window.removeEventListener('pagehide', hideNow)
    }
  }, [])

  // Re-fetched every round so privateUpdates released later show up.
  useEffect(() => {
    let cancelled = false
    get<RoleCardDTO>(`/rooms/${encodeURIComponent(code)}/me/role`, token)
      .then((r) => {
        if (cancelled) return
        setRole(r)
        setError(null)
        const ids = r.privateUpdates.map((u) => u.id)
        const known = knownUpdates.current
        if (known) {
          const fresh = ids.filter((id) => !known.has(id)).length
          if (fresh > 0) setNewUpdates((n) => n + fresh)
        }
        knownUpdates.current = new Set(ids)
      })
      .catch((e: unknown) => {
        if (cancelled) return
        setError(errorMessage(e))
        setRetryable(isTransient(e))
        setFailures((n) => n + 1)
      })
    return () => {
      cancelled = true
    }
  }, [code, token, roundIndex, reload])
  useAutoRetry(error !== null && retryable, () => setReload((n) => n + 1), failures)

  const topRef = useRef<HTMLDivElement>(null)
  const toTop = () => {
    const top = topRef.current
    if (!top) return
    const head = top.closest('.gm-shell')?.querySelector<HTMLElement>('.gm-head:not(.gm-head--static)')
    top.style.scrollMarginTop = head ? `${head.offsetHeight + (parseFloat(getComputedStyle(head).top) || 0)}px` : ''
    top.scrollIntoView?.({ block: 'start' })
  }
  useLayoutEffect(() => {
    if (open) toTop()
  }, [open, page])
  const move = (next: number) => {
    if (next < 0 || next >= SECTIONS.length) return
    setBackwards(next < page)
    setPage(next)
    setResume(next)
    saveRolePage(bookmark, next)
  }
  const onKeys = (event: KeyboardEvent<HTMLDivElement>) => {
    const next = { ArrowLeft: page - 1, ArrowRight: page + 1, Home: 0, End: SECTIONS.length - 1 }[event.key]
    if (next == null) return
    event.preventDefault()
    move(next)
    event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus({ preventScroll: true })
  }
  const touch = useRef<{ x: number; y: number } | null>(null)
  const begin = (event: TouchEvent<HTMLElement>) => {
    const t = event.touches[0]
    touch.current = event.touches.length === 1 && !(event.target as Element).closest('button, a, summary, input, [role="dialog"]')
      ? { x: t.clientX, y: t.clientY }
      : null
  }
  const turn = (event: TouchEvent<HTMLElement>) => {
    const start = touch.current
    touch.current = null
    if (!start || event.touches.length || event.changedTouches.length !== 1 || window.getSelection()?.toString()) return
    const { clientX, clientY } = event.changedTouches[0]
    const dx = clientX - start.x
    if (Math.abs(dx) >= 48 && Math.abs(dx) > 2 * Math.abs(clientY - start.y)) move(page + (dx < 0 ? 1 : -1))
  }
  const toggle = () => {
    if (open) {
      setOpen(false)
      toTop()
      return
    }
    // 일반 열기는 첫 장부터다. 직전 장은 별도의 '이어 읽기'를 누를 때만 복원한다.
    move(0)
    setNewUpdates(0)
    setOpen(true)
    onRead?.()
  }
  // 로딩 중의 클릭은 본문으로만 이동한다. 응답이 늦게 와도 비공개 정보를 자동으로 열지 않는다.
  useImperativeHandle(revealRef, () => () => {
    if (!active || document.hidden) return
    if (!role || open) toTop()
    else toggle()
  })

  return (
    <Card className="gm-role">
      <div ref={topRef} className="gm-role__top">
        <h2>내 역할 카드</h2>
        {open && <span className="role-page" aria-live="polite">{label} · {page + 1} / {SECTIONS.length}</span>}
      </div>
      {error && (
        <>
          <p className="error" role="alert">{error}</p>
          <Button small onClick={() => setReload((n) => n + 1)}>다시 불러오기</Button>
        </>
      )}
      {!role && !error && <SkeletonShape kind="doc" label="역할 카드를 불러오는 중" />}
      {role && (
        <>
          {newUpdates > 0 && (
            <Banner tone="warn" role="status">
              새 개인 정보 {newUpdates}건이 도착했습니다. 역할 카드를 열어 &apos;추가 정보&apos;를 확인하세요.
            </Banner>
          )}
          {!open ? (
            <div className="gm-cover" aria-live="polite">
              <Icon name="lock" size={28} />
              <p>
                <strong>역할 정보가 가려져 있습니다.</strong>
              </p>
              <p className="muted">주변에 다른 사람이 보지 않는지 확인한 뒤 열어 보세요.</p>
            </div>
          ) : (
            <>
              <div onKeyDown={onKeys}>
                <Tabs tabs={SECTIONS} value={section} onChange={(id) => move(SECTIONS.findIndex((s) => s.id === id))} label="역할 정보 구분" slide />
              </div>
              <SecondsGroup source={role}>
                <Doc key={section} stamp="극비" className={`gm-script role-page-turn${backwards ? ' role-page-turn--back' : ''}`}
                  role="tabpanel" aria-label={`${label} 정보`}
                  onTouchStart={begin} onTouchEnd={turn} onTouchCancel={() => { touch.current = null }}>
                  <RoleSections section={section} role={role} state={state} token={token} />
                </Doc>
              </SecondsGroup>
            </>
          )}
          <div className={`gm-role__bar${open ? ' gm-role__bar--open' : ''}`}>
            {open && <>
              <Button small onClick={() => move(page - 1)} disabled={page === 0}>이전 카드</Button>
              <Button small onClick={toTop} aria-label="맨 위로">↑</Button>
              <Button small onClick={() => move(page + 1)} disabled={page === SECTIONS.length - 1}>다음 카드</Button>
            </>}
            {!open && resume > 0 && !newUpdates && (
              <Button onClick={() => { move(resume); setOpen(true); onRead?.() }}>이어 읽기</Button>
            )}
            <Button tone="primary" className="gm-role__toggle" onClick={toggle}>
              <Icon name={open ? 'lock' : 'eye'} size={18} /> {open ? '가리기' : '역할 열기'}
            </Button>
          </div>
        </>
      )}
    </Card>
  )
}
