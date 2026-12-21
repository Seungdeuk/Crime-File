import { useCallback, useEffect, useId, useLayoutEffect, useState } from 'react'
import type { FormEvent, MouseEvent } from 'react'
import { isTransient } from '../api/client.ts'
import { difficultyText, fetchConfig, fetchScenarios, isComingSoon, minutesText } from '../api/scenarios.ts'
import { recentRoomCode } from '../api/session.ts'
import type { ScenarioSummaryDTO } from '../api/types.ts'
import { CopyButton } from '../components/CopyButton.tsx'
import { EpisodePoster } from '../components/EpisodePoster.tsx'
import { QrCode } from '../components/QrCode.tsx'
import { useAutoRetry } from '../hooks/useAutoRetry.ts'
import { episodePath, navigate, openEpisode, savedListScroll } from '../nav.ts'
import { Button, Card, Doc, Icon, Input, Marker, Skeleton } from '../ui/index.tsx'
import { InlineError } from './ErrorScreen.tsx'
import './screens.css'

/** 목록 카드: 포스터·번호·제목·인원·시간·난이도만. 소개와 방 만들기는 고른 뒤의 화면에 있다. */
function CaseCard({ scenario: s }: { scenario: ScenarioSummaryDTO }) {
  const id = useId()
  const soon = isComingSoon(s)
  const body = (
    <>
      <span className="cf-case__poster">
        <EpisodePoster scenario={s} size="card" bare />
        {soon && (
          <span className="cf-case__lock">
            <Icon name="lock" size={28} />
            <span>COMING SOON</span>
          </span>
        )}
      </span>
      <span className="cf-case__ep" id={`${id}-ep`}>EP.{String(s.episode).padStart(2, '0')}</span>
      <span className="cf-case__title" id={`${id}-t`}>{s.title}</span>
      <span className="cf-case__meta" id={`${id}-m`}>
        <span>{s.supportedPlayers.length ? `${s.supportedPlayers.join('/')}인` : '인원 미정'}</span>
        <span>{minutesText(s.estimatedMinutes) || '시간 미정'}</span>
        <span>난이도 {difficultyText(s.difficulty)}</span>
      </span>
    </>
  )
  if (soon) {
    return (
      <div className="cf-case cf-case--soon">
        {body}
        <span className="sr-only">제작 예정이라 아직 선택할 수 없습니다.</span>
      </div>
    )
  }
  const open = (e: MouseEvent) => {
    // 새 탭 열기 같은 조합 클릭은 브라우저에 맡긴다.
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    openEpisode(s.id)
  }
  return (
    <a className="cf-case" href={episodePath(s.id)} onClick={open} aria-labelledby={`${id}-ep ${id}-t`} aria-describedby={`${id}-m`}>
      {body}
    </a>
  )
}

export function Home() {
  const [baseUrl, setBaseUrl] = useState<string | null>(null)
  const [scenarios, setScenarios] = useState<ScenarioSummaryDTO[] | null>(null)
  const [loadError, setLoadError] = useState<'offline' | 'generic' | null>(null)
  const [joinCode, setJoinCode] = useState('')
  const [joinError, setJoinError] = useState<string | null>(null)
  const [reload, setReload] = useState(0)
  const [failures, setFailures] = useState(0)
  const [resume, setResume] = useState(recentRoomCode)

  useEffect(() => {
    // 뒤로가기로 캐시된 홈이 복원되면 방 입장 전의 상태가 남아 있을 수 있다.
    const refreshResume = () => setResume(recentRoomCode())
    window.addEventListener('pageshow', refreshResume)
    return () => window.removeEventListener('pageshow', refreshResume)
  }, [])

  useEffect(() => {
    let cancelled = false
    Promise.all([fetchConfig(), fetchScenarios()])
      .then(([cfg, list]) => {
        if (cancelled) return
        setLoadError(null)
        setBaseUrl(cfg.publicBaseUrl)
        setScenarios(list)
      })
      .catch((e: unknown) => {
        if (cancelled) return
        setLoadError(isTransient(e) ? 'offline' : 'generic')
        setFailures((n) => n + 1)
      })
    return () => {
      cancelled = true
    }
  }, [reload])

  // 소개 화면에서 돌아오면 목록을 다 그린 뒤 보던 위치로 간다.
  const listed = scenarios !== null
  useLayoutEffect(() => {
    if (listed && savedListScroll() > 0) window.scrollTo(0, savedListScroll())
  }, [listed])

  const retry = useCallback(() => {
    setLoadError(null)
    setReload((n) => n + 1)
  }, [])

  useAutoRetry(loadError === 'offline', () => setReload((n) => n + 1), failures)

  const goJoin = (e: FormEvent) => {
    e.preventDefault()
    const c = joinCode.trim().toUpperCase().replace(/[^A-Z0-9]/g, '')
    if (c.length < 4) {
      setJoinError('방 코드는 영문·숫자 4자 이상입니다.')
      return
    }
    setJoinError(null)
    navigate(`/r/${c}`)
  }

  return (
    <div className="page cf-home">
      <Doc stamp="극비" className="cf-hero">
        <span className="cf-hero__tab" aria-hidden="true">CASE FILE</span>
        <h1 className="cf-hero__title">CRIME FILE</h1>
        <p className="cf-hero__tag">당신들 중 범인이 있다</p>
        <span className="cf-hero__marker"><Marker>1</Marker> 4~6명이 함께 푸는 협동 추리</span>
      </Doc>

      {resume && (
        <Card aria-labelledby="home-resume-h">
          <h2 id="home-resume-h">이어하기</h2>
          <p>
            참가 중이던 방 <strong className="cf-code">{resume}</strong>
          </p>
          <Button tone="primary" block onClick={() => navigate(`/r/${resume}`)}>
            이 방으로 돌아가기
          </Button>
        </Card>
      )}

      {loadError && (
        <InlineError kind={loadError === 'offline' ? 'offline' : 'generic'} onRetry={retry} />
      )}

      <section className="cf-catalog" aria-labelledby="home-ep-h">
        <h2 id="home-ep-h">사건 기록</h2>
        {!scenarios && !loadError && (
          <div className="cf-grid" aria-busy="true">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="cf-case"><div className="cf-poster cf-poster--card"><Skeleton height="100%" /></div></div>
            ))}
          </div>
        )}
        {scenarios && scenarios.length === 0 && <p className="muted">이용 가능한 에피소드가 없습니다.</p>}
        {scenarios && scenarios.length > 0 && (
          <ul className="cf-grid" aria-label="사건 기록 목록">
            {scenarios.map((s) => (
              <li key={s.id}><CaseCard scenario={s} /></li>
            ))}
          </ul>
        )}
      </section>

      <Card aria-labelledby="home-join-h">
        <h2 id="home-join-h">코드로 참가</h2>
        <form onSubmit={goJoin} noValidate>
          <Input
            label="방 코드 (6자리)"
            value={joinCode}
            maxLength={8}
            onChange={(e) => setJoinCode(e.target.value)}
            autoCapitalize="characters"
            autoComplete="off"
            error={joinError}
          />
          <Button tone="primary" block type="submit">참가하기</Button>
        </form>
      </Card>

      {baseUrl && (
        <Card className="center" aria-labelledby="home-qr-h">
          <h2 id="home-qr-h">서비스 접속 QR</h2>
          <p className="muted">친구가 이 QR 을 스캔하면 서비스 첫 화면으로 들어옵니다.</p>
          <QrCode value={baseUrl} label="서비스 접속 QR 코드" />
          <p className="cf-url">{baseUrl}</p>
          <CopyButton text={baseUrl} label="주소 복사" />
        </Card>
      )}
    </div>
  )
}
