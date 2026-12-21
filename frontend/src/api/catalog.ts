import type { ScenarioSummaryDTO } from './types.ts'
import { isComingSoon } from './scenarios.ts'
import clinicDoor from '../brand/clinic-door.webp'

type Feature = { setting?: string; genre?: string; tagline?: string; poster?: string }

// 공개 제목으로만 찾는 편집 정보. 링크·방 생성에는 항상 응답의 id를 쓴다.
const features = new Map<string, Feature>([
  ['완벽한 얼굴', {
    setting: '병원', genre: '심리 미스터리', poster: clinicDoor,
    tagline: '네 사람은 왜 모였을까?',
  }],
])

export function catalogFeature(s: Pick<ScenarioSummaryDTO, 'title' | 'availability'>) {
  return isComingSoon(s) ? undefined : features.get(s.title)
}
