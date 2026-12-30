import type { ScenarioSummaryDTO } from './types.ts'
import { isComingSoon } from './scenarios.ts'
import clinicDoor from '../brand/clinic-door.webp'

type Feature = { rating?: 'beginner' | 'intermediate' | 'advanced' | 'expert'; setting?: string; genre?: string; tagline?: string; poster?: string }

// 공개 제목으로만 찾는 편집 정보. 링크·방 생성에는 항상 응답의 id를 쓴다.
const features = new Map<string, Feature>([
  ['완벽한 얼굴', {
    rating: 'intermediate', setting: '병원', genre: '심리 미스터리', poster: clinicDoor,
    tagline: '네 사람은 왜 모였을까?',
  }],
  ['거짓된 결혼식', { rating: 'beginner' }],
  ['방송국 살인사건', { rating: 'advanced' }],
  ['마지막 만찬: 침묵의 상속자들', { rating: 'expert' }],
])

export function catalogFeature(s: Pick<ScenarioSummaryDTO, 'title' | 'availability'>) {
  return isComingSoon(s) ? undefined : features.get(s.title)
}
