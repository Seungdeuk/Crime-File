import type { StateDTO } from '../../api/types.ts'
import { consentLabel, objectParticle, screenKind, untimedOpening } from '../../game/names.ts'

/** 라운드 종류별 고정 안내. 특정 인물·증거·장소를 가리키거나 의심을 유도하지 않는다. */
export interface StepGuideText {
  purpose: string
  steps: string[]
  /** timer 라운드의 주 버튼 (아래 본문으로 이동). */
  jump: string
}

export const STUCK_QUESTIONS = [
  '사건 당시 어디에 있었나요?',
  '피해자와 마지막으로 만난 것은 언제인가요?',
  '이 증거에 대해 알고 있는 것이 있나요?',
  '당시 다른 사람을 목격했나요?',
  '앞서 한 말과 지금 설명이 다른 이유는 무엇인가요?',
]

export function stepGuide(state: StateDTO): StepGuideText {
  const phase = state.phase
  const label = consentLabel(state)
  const consent = phase?.advanceMode === 'all_ready' && phase.stage === 'main'
  const finish = (fallback: string) => {
    if (!consent) return fallback
    const action = `끝나면 '${label}'${objectParticle(label)} 누릅니다.`
    return untimedOpening(state) ? action : `${action} 남은 시간이 끝나도 자동으로 넘어갑니다.`
  }
  if (phase?.stage === 'revote') {
    return {
      purpose: '동률이 된 후보 중에서 다시 지목합니다.',
      steps: ['후보 한 명을 고르거나 기권하세요. 시간이 지나면 미제출로 마감됩니다.', "'투표하기'를 누르고 확정합니다."],
      jump: '투표 대상 보기',
    }
  }
  if (phase?.stage === 'revote_discussion') {
    return {
      purpose: '동률이 나와 다시 이야기합니다.',
      steps: ['동률이 된 후보의 말을 다시 듣습니다.', '증거함을 보며 생각을 정합니다.'],
      jump: '토론 자료 보기',
    }
  }
  switch (screenKind(state)) {
    case 'role_read':
      return {
        purpose: '내 역할과 비밀을 혼자 읽고 화면을 가리세요.',
        steps: ['다른 사람에게 화면이 보이지 않게 합니다.', "'역할 열기'를 눌러 다섯 장을 넘겨 연기 지침과 대본 원문까지 확인합니다.", finish("읽었으면 '가리기'를 누릅니다.")],
        jump: '역할 카드 보기',
      }
    case 'briefing':
      return {
        purpose: '공개된 사건 개요와 규칙을 함께 읽으세요.',
        steps: ['아래 진행자 안내를 함께 읽습니다.', "위의 '사건 기록'에서 개요와 규칙을 확인합니다.", finish('다 읽었으면 다음 단계를 기다립니다.')],
        jump: '사건 안내 보기',
      }
    case 'introduction':
      return {
        purpose: '내 차례에 소개 대사를 읽고, 당시 행적을 말하세요.',
        steps: ['돌아가며 자신의 인물을 소개합니다.', '다른 인물의 공개 정보를 읽습니다.', finish('비밀은 먼저 밝히지 않아도 됩니다. 직접 질문을 받으면 범인 외에는 사실대로 답하세요.')],
        jump: '내 소개 대사 보기',
      }
    case 'scene':
      return {
        purpose: '조사를 시작하기 전에 사건 현장을 함께 살펴봅니다.',
        steps: ['위의 현장 그림을 눌러 크게 봅니다.', '눈에 띄는 것을 함께 이야기합니다. 증거는 아직 얻지 않습니다.', finish('다 살펴봤으면 다음 단계를 기다립니다.')],
        jump: '사건 현장 보기',
      }
    case 'investigation':
      if (state.investigation?.mode === 'hotspot') {
        return {
          purpose: (phase?.investigationCount ?? 0) > 1
            ? '다녀온 장소도 다시 살펴보세요. 같은 물건에서 새 단서가 나올 수 있어요.'
            : '장소에 들어간 뒤 물건을 하나씩 조사하세요.',
          steps: [
            '장소 카드에서 조사할 곳을 고릅니다.',
            '사진이나 목록에서 물건을 고르고 ‘조사 확정’을 누릅니다.',
            '모두에게 알릴 증거는 공용 증거함에 공개합니다.',
            finish('남은 조사 기회는 다음 단계로 이월되지 않습니다.'),
          ],
          jump: '조사 화면으로',
        }
      }
      return {
        purpose: (phase?.investigationCount ?? 0) > 1 ? '새 증거를 찾아 이전 진술과 대조하세요.' : '조사 대상을 고르고 얻은 증거를 읽으세요.',
        steps: [
          state.investigation?.mode === 'evidence' ? "열고 싶은 증거의 '봉인 열기'를 누릅니다." : "조사할 곳을 골라 '이 장소 조사하기'를 누릅니다.",
          '얻은 증거를 눌러 읽습니다.',
          '모두에게 알릴 증거는 공용 증거함에 공개합니다.',
          finish('남은 조사 기회는 다음 단계로 이월되지 않습니다.'),
        ],
        jump: '조사할 곳 보기',
      }
    case 'discussion':
      return {
        purpose: phase?.nextType === 'vote'
          ? '모은 증거와 진술을 종합해 범인을 추리하세요.'
          : '공유할 단서를 고르고, 서로의 진술과 맞는지 확인하세요.',
        steps: ['사건 당시 무엇을 했는지 돌아가며 말합니다.', '증거함을 보며 서로에게 질문합니다.', finish('설명이 맞지 않는 부분을 다시 확인합니다.')],
        jump: '토론 자료 보기',
      }
    case 'midgame':
      return {
        purpose: '새로 드러난 상황을 확인합니다.',
        steps: ['아래 진행자 안내를 함께 읽습니다.', finish('지금까지 모은 증거와 맞춰 봅니다.')],
        jump: '새 상황 보기',
      }
    case 'final_defense':
      return {
        purpose: '투표 전에 각자 입장을 말합니다.',
        steps: ['한 사람씩 자신의 생각을 말합니다.', finish('투표할 사람을 마음속으로 정합니다.')],
        jump: '발언 안내 보기',
      }
    case 'vote':
      return {
        purpose: '한 명 또는 기권을 선택하고 투표를 확정하세요.',
        steps: ['후보 한 명을 고르거나 기권하세요. 시간이 지나면 미제출로 마감됩니다.', "'투표하기'를 누르고 확정합니다.", '확정한 투표는 바꿀 수 없습니다.'],
        jump: '투표 대상 보기',
      }
    default:
      return { purpose: '진행 안내를 확인합니다.', steps: ['아래 진행자 안내를 읽습니다.', finish('다음 단계를 기다립니다.')], jump: '진행 안내 보기' }
  }
}
