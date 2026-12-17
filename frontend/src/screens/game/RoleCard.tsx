import { useEffect, useRef, useState } from 'react'
import { errorMessage, get, isTransient } from '../../api/client.ts'
import type { RoleCardDTO, StateDTO } from '../../api/types.ts'
import { useAutoRetry } from '../../hooks/useAutoRetry.ts'
import { Banner, Button, Card, Doc, Icon, SkeletonShape, Tabs } from '../../ui/index.tsx'
import { SecondsGroup } from '../../ui/TimeText.tsx'
import { RoleSections, type RoleSection } from './RoleSections.tsx'

const SECTIONS: { id: RoleSection; label: string }[] = [
  { id: 'core', label: '핵심' },
  { id: 'relations', label: '관계' },
  { id: 'movements', label: '행적' },
  { id: 'secrets', label: '비밀' },
  { id: 'script', label: '원문' },
]

/**
 * 내 역할 카드. 가림 상태가 기본이고 "역할 열기"/"가리기"로 여닫는다.
 * `active` 가 false(다른 탭으로 이동)가 되거나, 화면이 가려지거나(잠금·백그라운드), 라운드가 바뀌면 다시 가린다.
 */
export function RoleCard({ code, token, state, active = true }: { code: string; token: string; state: StateDTO; active?: boolean }) {
  const [role, setRole] = useState<RoleCardDTO | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [retryable, setRetryable] = useState(false)
  const [reload, setReload] = useState(0)
  const [failures, setFailures] = useState(0)
  const [open, setOpen] = useState(false)
  const [section, setSection] = useState<RoleSection>('core')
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
  const toTop = () => topRef.current?.scrollIntoView?.({ block: 'start' })
  const toggle = () => {
    if (open) {
      setOpen(false)
      toTop()
      return
    }
    // 열 때는 항상 "핵심"부터: 직전에 본 비밀 탭이 바로 드러나지 않고, 새 추가 정보도 여기에 있다.
    setSection('core')
    setNewUpdates(0)
    setOpen(true)
  }
  const label = SECTIONS.find((s) => s.id === section)?.label ?? ''

  return (
    <Card className="gm-role">
      <div ref={topRef} className="gm-role__top">
        <h2>내 역할 카드</h2>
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
              <Tabs tabs={SECTIONS} value={section} onChange={setSection} label="역할 정보 구분" />
              <SecondsGroup source={role}>
                <Doc stamp="극비" className="gm-script" role="tabpanel" aria-label={`${label} 정보`}>
                  <RoleSections section={section} role={role} state={state} token={token} />
                </Doc>
              </SecondsGroup>
            </>
          )}
          <div className={`gm-role__bar${open ? ' gm-role__bar--open' : ''}`}>
            {open && <Button small onClick={toTop}>맨 위로</Button>}
            <Button tone="primary" className="gm-role__toggle" onClick={toggle}>
              <Icon name={open ? 'lock' : 'eye'} size={18} /> {open ? '가리기' : '역할 열기'}
            </Button>
          </div>
        </>
      )}
    </Card>
  )
}
