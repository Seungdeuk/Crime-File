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
      e.currentTarget.querySelector<HTMLInputElement>('input[autocomplete=off]')?.focus()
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
        <div className="cf-create-dock">
          <Button tone="primary" block type="submit" onPointerDown={(event) => event.preventDefault()} disabled={busy || players === 0}>
          {busy ? '만드는 중...' : '방 만들기'}
          </Button>
        </div>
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
  // 공개 개요의 별도 단락만 옮긴다. 역할 배정 후의 인물 정보는 조회하지 않는다.
  const cast = s.publicSynopsis.match(/(?:^|\n\s*\n)(?:#{1,3}\s*)?\[?등장인물(?: 소개)?\]?\s*[:：]?[ \t]*\r?\n([\s\S]*?)(?=\n\s*\n|$)/)
  const synopsis = cast ? s.publicSynopsis.replace(cast[0], '').trim() : s.publicSynopsis
  const propsList = textList(s.props)
  const rulesList = textList(s.rules)
  const players = roomSizes(s).length ? roomSizes(s) : s.supportedPlayers
  return (
    <div className="page cf-episode">
      <Button small tone="ghost" onClick={backToList}>← 사건 기록 목록</Button>
      <header className="cf-episode__head">
        <EpisodePoster scenario={s} size="lg" />
        <div>
          <span className="cf-case__ep">EP.{String(s.episode).padStart(2, '0')}</span>
          <h1 className="cf-title">{s.title}</h1>
          {s.genres.length > 0 && (
            <div className="cf-genres" aria-label="장르">
              {s.genres.map((g) => <Badge key={g}>{g}</Badge>)}
            </div>
          )}
        </div>
      </header>
      <SecondsGroup source={[s.publicSynopsis, rulesList, propsList]}>
        {synopsis && <Doc>
          <h2>시놉시스</h2>
          <p><Tm text={synopsis} /></p>
        </Doc>}
        <Card>
          <h2>플레이 조건</h2>
          <ul className="cf-checklist">
            <li>난이도 {difficultyText(s.difficulty)}</li>
            {minutesText(s.estimatedMinutes) && <li>예상 시간 {minutesText(s.estimatedMinutes)}</li>}
            {players.length > 0 && <li>인원 {players.join('/')}명</li>}
          </ul>
        </Card>
        {!soon && (
          <Card aria-label="등장인물">
            <h2>등장인물</h2>
            {cast && <p style={{ whiteSpace: 'pre-line' }}><Tm text={cast[1]} /></p>}
            <p>참가자 {players.join('/')}명이 각각 용의자 한 명을 맡습니다. 그중 한 명이 범인입니다.</p>
            <p className="muted">인물별 소개와 공개 관계는 역할 배정 후 인물 탭에서 확인하세요.</p>
          </Card>
        )}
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
