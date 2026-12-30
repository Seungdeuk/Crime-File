import { difficultyGrade, minutesText, textList } from '../api/scenarios.ts'
import type { ScenarioSummaryDTO } from '../api/types.ts'
import { catalogFeature } from '../api/catalog.ts'

export function Difficulty({ value, starsOnly }: { starsOnly?: boolean; value: ScenarioSummaryDTO['difficulty'] }) {
  const grade = difficultyGrade(value)
  if (!grade) return null
  return (
    <span className="cf-grade" role="img" aria-label={'난이도 ' + grade.label}>
      {grade.stars > 0 && <span aria-hidden="true">{'★'.repeat(grade.stars)}{'☆'.repeat(5 - grade.stars)}</span>}
      {!starsOnly && grade.label !== '고급' && grade.label}
    </span>
  )
}

/** 같은 공개 정보로 목록과 상세의 제목·조건을 구성한다. 전체 소개는 상세에서만 보여 준다. */
export function CatalogInfo({ scenario: s, labelId }: { scenario: ScenarioSummaryDTO; labelId?: string }) {
  const feature = catalogFeature(s)
  const genres = textList(s.genres)
  const genre = feature?.genre && genres.includes(feature.genre) ? feature.genre : genres.join(' · ')
  const tags = [feature?.setting, genre].filter(Boolean).join(' · ')
  const players = s.supportedPlayers.filter(n => n >= 4 && n <= 6)
  const facts = [players.length ? players.join('/') + '인' : '', minutesText(s.estimatedMinutes)].filter(Boolean).join(' · ')
  return (
    <div className="cf-case__copy">
      {tags && <span className="cf-case__tags">{tags}</span>}
      {labelId
        ? <span className="cf-case__title" id={labelId}>{s.title}</span>
        : <h1 className="cf-title">{s.title}</h1>}
      <div className="cf-case__meta" id={labelId ? labelId + '-info' : undefined}>
        {feature?.tagline && <span className="cf-case__line">{feature.tagline}</span>}
        {facts && <span>{facts}</span>}
        <Difficulty value={feature?.rating ?? s.difficulty} starsOnly={!!feature?.rating} />
      </div>
    </div>
  )
}
