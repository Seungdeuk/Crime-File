import { Tm } from '../../ui/TimeText.tsx'

/** 모든 사건에 공통인 규칙 (Phase 6 계약 §2). */
const COMMON_RULES = [
  '범인은 한 명입니다.',
  '범인만 거짓말할 수 있습니다.',
  '범인이 아닌 사람은 자신의 비밀을 먼저 말할 의무는 없지만, 직접 질문받으면 아는 사실에 대해 거짓말할 수 없습니다.',
  '직접 본 것, 들은 것, 추측한 것은 구분해서 말합니다.',
  '모르는 사실은 지어내지 않습니다.',
  '지난 수사 라운드에서만 조사할 수 있던 증거는, 놓치면 이후에 새로 조사해 얻을 수 없습니다.',
  '얻은 증거는 이후 라운드에도 볼 수 있습니다.',
]

/** 이 사건의 규칙(있으면)과 공통 규칙. 사건 기록과 도움말이 함께 쓴다. */
export function GameRules({ rules }: { rules: string[] }) {
  return (
    <>
      {rules.length > 0 && (
        <>
          <h5>이 사건의 규칙</h5>
          <ul>
            {rules.map((r, i) => (
              <li key={i}><Tm text={r} /></li>
            ))}
          </ul>
          <p className="case-precedence">이 사건의 규칙이 공통 규칙과 다르면 이 사건의 규칙을 따릅니다.</p>
        </>
      )}
      <h5>공통 규칙</h5>
      <ol>
        {COMMON_RULES.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ol>
    </>
  )
}
