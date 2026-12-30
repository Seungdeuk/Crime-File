import { useCallback, useEffect, useId, useLayoutEffect, useState } from 'react'
import type { FormEvent, MouseEvent } from 'react'
import { isTransient } from '../api/client.ts'
import { fetchConfig, fetchScenarios, isComingSoon } from '../api/scenarios.ts'
import { recentRoomCode } from '../api/session.ts'
import type { ScenarioSummaryDTO } from '../api/types.ts'
import { CopyButton } from '../components/CopyButton.tsx'
import { CatalogInfo } from '../components/CatalogInfo.tsx'
import { EpisodePoster } from '../components/EpisodePoster.tsx'
import { QrCode } from '../components/QrCode.tsx'
import { useAutoRetry } from '../hooks/useAutoRetry.ts'
import { episodePath, navigate, openEpisode, savedListScroll } from '../nav.ts'
import { Button, Card, Icon, Input, Sheet, Skeleton } from '../ui/index.tsx'
import { InlineError } from './ErrorScreen.tsx'
import desk from '../brand/case-desk.webp'
import './screens.css'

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
      <CatalogInfo scenario={s} labelId={id} />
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
    <a className="cf-case" href={episodePath(s.id)} onClick={open} aria-labelledby={id} aria-describedby={id + '-info'}>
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
  const [how, setHow] = useState(false)
  const [logoFailed, setLogoFailed] = useState(false)
  const [party, setParty] = useState(0)
  const sizes = [4, 5, 6].filter(n => scenarios?.some(s => !isComingSoon(s) && s.supportedPlayers.includes(n)))
  const active = sizes.includes(party) ? party : 0
  const cases = scenarios?.filter(s => !active || (!isComingSoon(s) && s.supportedPlayers.includes(active)))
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
    const c = joinCode.trim().toUpperCase()
    if (!/^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$/.test(c)) {
      setJoinError('방 코드는 6자리입니다. 영문자(I, L, O 제외)와 숫자 2~9를 사용하세요.')
      return
    }
    setJoinError(null)
    navigate(`/r/${c}`)
  }

  return (
    <div className="page cf-home">
      <header className="cf-desk">
        <h1>
          {logoFailed ? 'CRIME FILE' : (
            <img width="1774" height="887" src={desk} alt="CRIME FILE" fetchPriority="high" onError={() => setLogoFailed(true)} />
          )}
        </h1>
        <div className="cf-desk__bar">
          <span><Icon name="people" size={18} /> 대면 추리 게임</span>
          <Button small tone="ghost" onClick={() => setHow(true)}>게임 방법</Button>
        </div>
      </header>
      <Sheet open={how} onClose={() => setHow(false)} title="게임 방법">
        <ol className="cf-bullets">
          <li>한 사람이 사건을 골라 방을 만들고, 함께할 사람에게 방 코드나 QR을 보여 주세요.</li>
          <li>각자 휴대전화에서 역할을 읽고 자기소개를 합니다. 비밀은 먼저 말하지 않아도 됩니다. 직접 질문을 받으면 범인만 거짓말할 수 있어요.</li>
          <li>장소와 사물을 살펴보세요. 조사 기회는 제한됩니다. 얻은 단서를 공유할지는 직접 정합니다.</li>
          <li>진술과 증거를 비교하고 한 명을 지목하거나 기권하세요. 투표가 끝나면 결과와 해설을 확인할 수 있습니다.</li>
        </ol>
      </Sheet>
      {resume && (
        <Button block tone="primary" className="cf-resume" onClick={() => navigate('/r/' + resume)}>
          <span>진행 중인 게임 이어하기</span>{' '}<strong>{resume}</strong>
        </Button>
      )}
      {loadError && (
        <InlineError kind={loadError === 'offline' ? 'offline' : 'generic'} onRetry={retry} />
      )}

      <Card className="cf-join-code" aria-labelledby="home-join-h">
        <h2 id="home-join-h">코드로 참가</h2>
        <form onSubmit={goJoin} noValidate>
          <Input
            label="방 코드 (6자리)" placeholder="방 코드 입력"
            value={joinCode}
            maxLength={8}
            onChange={(e) => setJoinCode(e.target.value)}
            autoCapitalize="characters"
            autoComplete="off"
            error={joinError}
          />
          <Button tone="primary" type="submit">참가하기</Button>
        </form>
      </Card>

      <section className="cf-catalog" aria-labelledby="home-ep-h">
        <h2 id="home-ep-h">사건 선택</h2>
        {!scenarios && !loadError && (
          <div className="cf-grid" aria-busy="true">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="cf-case"><div className="cf-poster cf-poster--card"><Skeleton height="100%" /></div></div>
            ))}
          </div>
        )}
        {scenarios && scenarios.length === 0 && <p className="muted">이용 가능한 사건이 없습니다.</p>}
        {scenarios && scenarios.length > 0 && (
          <>
            <p className="cf-create-guide">방을 만들려면 아래에서 사건을 선택하세요.</p>
            {sizes.length > 1 && <div className="cf-party" role="group" aria-label="참가 인원">
              {[0, ...sizes].map(n => <button key={n} type="button" aria-pressed={active === n} onClick={() => setParty(n)}>
                {n ? n + '인' : '전체'}
              </button>)}
              <span role="status">{cases?.filter(s => !isComingSoon(s)).length}개 사건</span>
            </div>}
            <ul className="cf-grid" aria-label="사건 기록 목록">
              {cases?.map((s) => (
              <li key={s.id}><CaseCard scenario={s} /></li>
            ))}
            </ul>
          </>
        )}
      </section>

      {baseUrl && (
        <details className="center cf-home-qr">
          <summary>서비스 접속 QR</summary>
          <p className="muted">친구가 이 QR을 스캔하면 서비스 첫 화면으로 들어옵니다.</p>
          <QrCode value={baseUrl} label="서비스 접속 QR 코드" />
          <p className="cf-url">{baseUrl}</p>
          <CopyButton text={baseUrl} label="주소 복사" />
        </details>
      )}
    </div>
  )
}
