import type { StateDTO } from '../../api/types.ts'
import { GameImage } from '../../components/GameImage.tsx'
import { Card } from '../../ui/index.tsx'

/** `scene` 라운드: 모두가 함께 보는 사건 현장 그림. 공통 브리핑은 위의 진행자 안내(mcText)다. */
export function ScenePanel({ token, state }: { token: string; state: StateDTO }) {
  const scene = state.images?.scene
  return (
    <Card aria-label="사건 현장">
      <h2>사건 현장</h2>
      <p>당신은 현장에 도착했습니다. 먼저 사건 현장을 살펴보세요.</p>
      {scene ? (
        <div className="cf-reveal">
          <GameImage image={scene} token={token} fallbackAlt="사건 현장" eager />
        </div>
      ) : (
        <p className="muted">이 사건에는 현장 그림이 없습니다. 진행자 안내를 읽어 주세요.</p>
      )}
    </Card>
  )
}
