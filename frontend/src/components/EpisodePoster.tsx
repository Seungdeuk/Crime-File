import { useState } from 'react'
import { catalogFeature } from '../api/catalog.ts'
import { posterUrl } from '../api/scenarios.ts'
import type { ScenarioSummaryDTO } from '../api/types.ts'
import { Skeleton } from '../ui/index.tsx'
import './components.css'

/**
 * 공개 포스터(`hasPoster` 가 true 일 때만 지연 로딩, 카드·상세 3:4). 받는 동안에는 같은 크기의 자리 표시를 두고,
 * 없거나 실패하면 타이포 포스터로 대체한다. `bare` 는 제목이 화면에 따로 있을 때 쓴다.
 */
export function EpisodePoster({
  scenario,
  size = 'sm',
  bare = false,
}: {
  scenario: Pick<ScenarioSummaryDTO, 'id' | 'title' | 'episode' | 'hasPoster' | 'availability'>
  size?: 'sm' | 'lg' | 'card'
  bare?: boolean
}) {
  const src = scenario.hasPoster ? catalogFeature(scenario)?.poster ?? posterUrl(scenario.id) : null
  return <Poster key={src} src={src} title={scenario.title} size={size} bare={bare} />
}

function Poster({ src, title, size, bare }: { src: string | null; title: string; size: string; bare: boolean }) {
  const [failed, setFailed] = useState(false)
  const [loaded, setLoaded] = useState(false)
  return (
    <div className={`cf-poster cf-poster--${size}`}>
      {src && !failed ? (
        <>
          {!loaded && <Skeleton height="100%" />}
          <img src={src} alt={`${title} 포스터`} loading="lazy" decoding="async" onLoad={() => setLoaded(true)} onError={() => setFailed(true)} />
        </>
      ) : (
        <div className="cf-poster__type" role="img" aria-label={`${title} 표지`}>
          {!bare && <span className="cf-poster__title">{title}</span>}
          <span className="cf-poster__stamp" aria-hidden="true">사건 기록</span>
        </div>
      )}
    </div>
  )
}
