import type { StateDTO } from '../../api/types.ts'
import { Button, Card, Icon } from '../../ui/index.tsx'
import { CaseImages } from './PeoplePanel.tsx'

/** 자유 토론 / 중간 사건 전개: MC 텍스트는 상단 안내 카드, 여기서는 이번 라운드 이미지와 증거함 바로가기. */
export function Discussion({
  state,
  token,
  midgame = false,
  onOpenBoard,
}: {
  state: StateDTO
  token: string
  midgame?: boolean
  onOpenBoard: () => void
}) {
  const retalk = state.phase?.stage === 'revote_discussion'
  return (
    <>
      <CaseImages token={token} state={state} onlyCurrentRound />
      <Card aria-label={midgame ? '사건 전개' : '토론'}>
        <h2>{midgame ? '사건이 전개됩니다' : retalk ? '재토론' : state.phase?.title || '자유 토론'}</h2>
        <p>
          {midgame
            ? '새로 드러난 상황을 함께 읽고, 지금까지 모은 증거와 맞춰 보세요.'
            : '서로의 이야기를 나누고 증거함의 증거를 함께 검토하세요.'}
        </p>
        <Button block onClick={onOpenBoard} aria-label="증거함 열기">
          <Icon name="file" /> 증거함 열기
        </Button>
      </Card>
    </>
  )
}
