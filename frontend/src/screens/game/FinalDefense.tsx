import type { StateDTO } from '../../api/types.ts'
import { Button, Card, Icon } from '../../ui/index.tsx'
import { CaseImages } from './PeoplePanel.tsx'

/** 최종 변론: 발언 순서는 앱이 정하지 않는다. 안내 텍스트만 보여 준다. */
export function FinalDefense({ state, token, onOpenBoard }: { state: StateDTO; token: string; onOpenBoard: () => void }) {
  return (
    <>
      <CaseImages token={token} state={state} onlyCurrentRound />
      <Card aria-label="최종 변론">
        <h2>최종 변론</h2>
        <p>투표 전에 한 사람씩 자신의 생각과 입장을 말합니다.</p>
        <p className="muted">발언 순서와 시간은 앱이 정하지 않습니다. 진행자 안내나 참가자끼리의 합의에 따라 정해 주세요.</p>
        <Button block onClick={onOpenBoard} aria-label="증거함 열기">
          <Icon name="file" /> 증거함 열기
        </Button>
      </Card>
    </>
  )
}
