import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, errorMessage, get, isTransient, post } from '../api/client.ts'
import { difficultyText, fetchScenarios, isComingSoon, minutesText, textList } from '../api/scenarios.ts'
import { saveSession } from '../api/session.ts'
import type { CreateRoomResponse, ScenarioSummaryDTO } from '../api/types.ts'
import { EpisodePoster } from '../components/EpisodePoster.tsx'
import { useAutoRetry } from '../hooks/useAutoRetry.ts'
import { backToList, navigate } from '../nav.ts'
import { Badge, Banner, Button, Card, Chip, Doc, Fieldset, Input, Skeleton } from '../ui/index.tsx'
import { SecondsGroup, Tm } from '../ui/TimeText.tsx'
import { ErrorScreen } from './ErrorScreen.tsx'
import './screens.css'

/** 목록에 없는 사건(개발용 등)은 id 로 상세를 조회한다. 없으면 null. */
async function fetchEpisode(id: string): Promise<ScenarioSummaryDTO | null> {
  const listed = (await fetchScenarios()).find((x) => x.id === id)
  if (listed) return listed
  try {
    const one = await get<ScenarioSummaryDTO | null>(`/scenarios/${encodeURIComponent(id)}`)
    return one?.id === id ? one : null
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null
    throw e
  }
}

const roomSizes = (s: ScenarioSummaryDTO) => s.supportedPlayers.filter((n) => n >= 4 && n <= 6)

function CreateRoom({ scenario }: { scenario: ScenarioSummaryDTO }) {
  const options = roomSizes(scenario)
  const [players, setPlayers] = useState(options[0] ?? 0)
  const [nickname, setNickname] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [nickError, setNickError] = useState<string | null>(null)

  const create = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    const nick = nickname.trim()
    if (!nick) {
      setNickError('닉네임을 입력해 주세요.')
      return
    }
    setNickError(null)
    setBusy(true)
    setError(null)
    try {
      const r = await post<CreateRoomResponse>('/rooms', { scenarioId: scenario.id, players, nickname: nick })
      saveSession(r.roomCode, { token: r.token, playerId: r.playerId, seatNo: r.seatNo })
      navigate(`/r/${r.roomCode}`)
    } catch (err) {
      setError(errorMessage(err))
      setBusy(false)
    }
  }

  return (
    <Card aria-labelledby="ep-create-h">
      <h2 id="ep-create-h">방 만들기</h2>
      <form onSubmit={(e) => void create(e)} noValidate>
        <Fieldset legend="인원">
          <div className="cf-chips">
            {options.map((n) => (
              <Chip key={n} name="players" value={String(n)} checked={n === players} onChange={() => setPlayers(n)}>
                {n}명
              </Chip>
            ))}
          </div>
        </Fieldset>
        <Input label="내 닉네임" value={nickname} maxLength={12} onChange={(e) => setNickname(e.target.value)} autoComplete="off" error={nickError} />
        {error && <Banner tone="error">{error}</Banner>}
        <Button tone="primary" block type="submit" disabled={busy || players === 0}>
          {busy ? '만드는 중...' : '방 만들기'}
        </Button>
      </form>
    </Card>
  )
}

/** 공개 소개와 방 만들기. 목록·상세 API 의 공개 필드만 사용한다. */
export function EpisodeDetail({ id }: { id: string }) {
  const [found, setFound] = useState<{ s: ScenarioSummaryDTO | null } | null>(null)
  const [err, setErr] = useState<'offline' | 'generic' | null>(null)
  const [reload, setReload] = useState(0)
  const [failures, setFailures] = useState(0)

  useEffect(() => {
    window.scrollTo?.(0, 0)
  }, [])

  useEffect(() => {
    let cancelled = false
    fetchEpisode(id)
      .then((s) => { if (!cancelled) { setErr(null); setFound({ s }) } })
      .catch((e: unknown) => { if (!cancelled) { setErr(isTransient(e) ? 'offline' : 'generic'); setFailures((n) => n + 1) } })
    return () => { cancelled = true }
  }, [id, reload])

  useAutoRetry(err === 'offline', () => setReload((n) => n + 1), failures)

  if (err) return <ErrorScreen kind={err} onRetry={() => { setErr(null); setReload((n) => n + 1) }} onHome={backToList} />
  if (!found) return <div className="page" aria-busy="true"><Skeleton height="14rem" /><Skeleton /><Skeleton /></div>
  const s = found.s
  if (!s) return <ErrorScreen kind="episode_not_found" onHome={backToList} homeLabel="에피소드 목록으로" />

  const soon = isComingSoon(s)
  const propsList = textList(s.props)
  const rulesList = textList(s.rules)
  const players = roomSizes(s).length ? roomSizes(s) : s.supportedPlayers
  return (
    <div className="page">
      <Button small tone="ghost" onClick={backToList}>← 사건 기록 목록</Button>
      <EpisodePoster scenario={s} size="lg" />
      <h1 className="center cf-title">{s.title}</h1>
      {s.genres.length > 0 && (
        <div className="cf-genres" aria-label="장르">
          {s.genres.map((g) => <Badge key={g}>{g}</Badge>)}
        </div>
      )}
      <SecondsGroup source={[s.publicSynopsis, rulesList, propsList]}>
        <Doc>
          <h2>시놉시스</h2>
          <p><Tm text={s.publicSynopsis} /></p>
        </Doc>
        <Card>
          <h2>정보</h2>
          <ul className="cf-checklist">
            <li>난이도 {difficultyText(s.difficulty)}</li>
            {minutesText(s.estimatedMinutes) && <li>예상 시간 {minutesText(s.estimatedMinutes)}</li>}
            {players.length > 0 && <li>인원 {players.join('/')}명</li>}
          </ul>
        </Card>
        {propsList.length > 0 && (
          <Card aria-label="준비물">
            <h2>준비물</h2>
            <ul className="cf-bullets">
              {propsList.map((t, i) => <li key={i}><Tm text={t} /></li>)}
            </ul>
          </Card>
        )}
        {rulesList.length > 0 && (
          <Card aria-label="진행 규칙">
            <h2>진행 규칙</h2>
            <ol className="cf-bullets">
              {rulesList.map((t, i) => <li key={i}><Tm text={t} /></li>)}
            </ol>
          </Card>
        )}
      </SecondsGroup>
      {soon ? <Banner>COMING SOON · 제작 예정 사건이라 아직 방을 만들 수 없습니다.</Banner> : <CreateRoom key={s.id} scenario={s} />}
    </div>
  )
}
