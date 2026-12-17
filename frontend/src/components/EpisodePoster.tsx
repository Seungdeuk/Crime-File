import { useState } from 'react'
import { posterUrl } from '../api/scenarios.ts'
import type { ScenarioSummaryDTO } from '../api/types.ts'
import { Skeleton } from '../ui/index.tsx'
import './components.css'

/**
 * 공개 포스터(`hasPoster` 가 true 일 때만 지연 로딩, 2:3). 받는 동안에는 같은 크기의 자리 표시를 두고,
 * 없거나 실패하면 타이포 포스터로 대체한다. `bare` 는 제목이 포스터 아래에 따로 있을 때 쓴다.
 */
export function EpisodePoster({
  scenario,
  size = 'sm',
  bare = false,
}: {
  scenario: Pick<ScenarioSummaryDTO, 'id' | 'title' | 'episode' | 'hasPoster'>
  size?: 'sm' | 'lg' | 'card'
  bare?: boolean
}) {
  const [failed, setFailed] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const showImg = scenario.hasPoster === true && !failed
  return (
    <div className={`cf-poster cf-poster--${size}`}>
      {showImg ? (
        <>
          {!loaded && <Skeleton height="100%" />}
          <img src={posterUrl(scenario.id)} alt={`${scenario.title} 포스터`} loading="lazy" decoding="async" onLoad={() => setLoaded(true)} onError={() => setFailed(true)} />
        </>
      ) : (
        <div className="cf-poster__type" role="img" aria-label={`${scenario.title} 표지`}>
          <span className="cf-poster__ep">EP.{String(scenario.episode)}</span>
          {!bare && <span className="cf-poster__title">{scenario.title}</span>}
          <span className="cf-poster__stamp">CASE FILE</span>
        </div>
      )}
    </div>
  )
}
