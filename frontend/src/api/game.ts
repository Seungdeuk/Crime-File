import { ApiError, errorMessage } from './client.ts'

// Friendly Korean messages for the Phase 3 game endpoints (contract §2.4, §3).
const MESSAGES: Record<string, string> = {
  no_charges: '조사 횟수를 모두 사용했습니다.',
  no_object_charges: '이 장소에서 조사할 수 있는 횟수를 모두 사용했습니다.',
  not_investigation_stage: '지금은 조사 단계가 아닙니다. 화면을 새로 고쳤습니다.',
  paused: '게임이 일시정지 중입니다. 재개된 뒤 다시 시도해 주세요.',
  not_paused: '게임이 일시정지 상태가 아닙니다.',
  not_running: '진행 중인 게임이 아닙니다.',
  stale_round: '이미 다음 단계로 넘어갔습니다.',
  already_voted: '이미 투표했습니다. 투표는 바꿀 수 없습니다.',
  invalid_target: '지목할 수 없는 대상입니다. 후보 목록을 다시 확인해 주세요.',
  not_vote_stage: '지금은 투표 단계가 아닙니다.',
  not_ready_stage: '지금은 완료 버튼을 쓸 수 없는 단계입니다.',
  pause_limit: '일시정지 가능 횟수를 모두 사용했습니다.',
  not_host: '방장만 할 수 있는 동작입니다.',
  puzzle_closed: '지금은 정답을 낼 수 없습니다.',
  no_hints: '더 열 수 있는 힌트가 없습니다.',
  not_found: '대상을 찾을 수 없습니다. 화면을 새로 고쳐 주세요.',
  invalid_request: '요청이 올바르지 않습니다.',
}

export function gameErrorMessage(e: unknown): string {
  if (e instanceof ApiError && e.code !== 'rate_limited' && e.status !== 429) {
    const m = MESSAGES[e.code]
    if (m) return m
  }
  return errorMessage(e)
}
