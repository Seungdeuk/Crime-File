# Phase 6 계약 — 신규 시나리오 정책 엔진 개선

브랜치 `phase6-reveal-policy` (기준 `1565bca`). 사용자 승인 범위: 조사 요청 `roundIndex`, 사건 기록 화면, 종료 후 전체 증거·인물 비밀 공개, 작성 가이드·검증 정책.

## 0. 공통 규칙
- 보고·문서는 한글. git commit/push 는 Lead 만. 원격 push·클라우드 배포 금지.
- 실제 본편과 `private_scenarios/` 는 열람·수정·등록하지 않는다. EP.00 은 동결(해시 불변).
- **결과 확정(방 상태 `FINISHED`) 전에는 새 비공개 데이터를 응답에 담지 않는다.** 받아서 화면에서 숨기는 구현 금지.
- 새 필드는 모두 선택이며 기본값이 있다(기존 시나리오의 해시·응답·동작 불변). 새 상태 머신 단계를 만들지 않는다.

## 1. 조사 요청
`POST /api/rooms/{code}/investigate` 본문: `requestId`, **`roundIndex`(정수, 필수)**, `locationId` 또는 `evidenceRef`.
- 누락·형식 오류 422. 현재 라운드와 다르면 `409 stale_round`(조사 횟수·기록 변화 없음).
- 같은 `requestId` 의 재전송은 라운드가 지났어도 최초 결과(duplicate)로 응답한다.
- 프런트는 누른 시점의 `state.phase.roundIndex` 를 보내고 재시도에도 같은 본문을 쓴다. `stale_round` 면 상태를 새로 받고 "이미 다음 단계로 넘어갔습니다" 안내.

## 2. 사건 기록 (`StateDTO.caseFile`, 게임 시작 후에만)
```
caseFile: {
  synopsis: string,                      // publicSynopsis
  rules: string[],                       // 시나리오 rules
  records: { title, paragraphs[] }[],    // 감식 결과·공통 사건 정보. 공개 라운드에 도달한 것만
  rounds: { roundIndex, title, mcText }[]// 0 ~ 현재 라운드. 아직 시작하지 않은 라운드는 없음
}
```
- 화면: 게임 중 언제든 열 수 있는 "사건 기록"(헤더 버튼 → 시트 등). 구성: 사건 브리핑, 감식·공통 정보, 지난 진행 멘트, 게임 규칙. 결과 화면에서도 열 수 있다.
- 게임 규칙은 "이 사건의 규칙"(시나리오) + "공통 규칙"(프런트 고정 문구). "이 사건의 규칙이 공통 규칙과 다르면 이 사건의 규칙을 따릅니다"를 적는다.
- 공통 규칙 문구:
  1. 범인은 한 명입니다.
  2. 범인만 거짓말할 수 있습니다.
  3. 범인이 아닌 사람은 자신의 비밀을 먼저 말할 의무는 없지만, 직접 질문받으면 아는 사실에 대해 거짓말할 수 없습니다.
  4. 모르는 사실은 지어내지 않습니다.
  5. 지난 수사 라운드에서만 조사할 수 있던 증거는, 놓치면 이후에 새로 조사해 얻을 수 없습니다.
  6. 얻은 증거는 이후 라운드에도 볼 수 있습니다.

## 3. 시나리오 형식 추가 (전부 선택)
| 위치 | 필드 | 내용 |
|---|---|---|
| `options` | `revealAllEvidenceAfterGame: bool = false` | 종료 후 전체 증거 기록 공개 |
| `scenario.json`, `variants/N.json` | `caseRecords: [{id, title, paragraphs[], visibleFromRound?}] = []` | 감식 결과·공통 정보. 공통 뒤에 Variant 것을 붙인다. id 유일, 라운드 참조 검사 |
| `solution` | `evidenceNotes: {evidenceId: {meaning, links[]=[], category?}} = {}` | 종료 후 증거 해설. `category` 는 작가가 공개용으로 따로 적는다(`tags.kind` 는 계속 비공개) |
| `solution` | `characterReveals: {characterId: {secrets[], relationships[], motive?, notes[]}} = {}` | 종료 후 인물별 공개. 하나라도 쓰면 cast 전원 필수. 역할 대본은 자동 공개하지 않는다 |

## 4. 결과 DTO (`result.truth`, `FINISHED` 에만. 해당 없으면 키 자체가 없음)
```
characterSecrets?: { characterId, secrets[], relationships[], motive?, notes[] }[]   // cast 순서
evidenceRecord?: {                      // options.revealAllEvidenceAfterGame 일 때만
  total, found, autoRevealed, missed,   // found + autoRevealed + missed = total
  items: { ref, title, type, locationName, rounds: string[](라운드 제목),
           status: "shared" | "unshared" | "auto" | "missed",
           content: EvidenceContentDTO, meaning?, category?, explanation?(keyEvidence 해설), links: string[](ref) }[]
}
```
- `shared` 누군가 발견했고 공용 증거함에 있음 / `unshared` 발견했지만 미공유 / `auto` 아무도 조사하지 않았으나 자동 공개 / `missed` 아무도 발견 못함.
- 자산 API: 증거 이미지는 기존 조건(본인 획득·공용) **또는** (`FINISHED` 이고 옵션이 켜짐). 장소 상세 이미지 조건은 그대로.
- 결과 화면 순서: 투표 결과·범인(기존) → 동기와 전말 → 타임라인 → 인물별 숨겨진 비밀 → 전체 증거 기록 → 추리·복선 해설 → 캐릭터별 에필로그. 증거 내용·이미지는 항목을 펼칠 때만 렌더링한다.
- 분류 표시: decisive 결정적 증거, connective 연결 단서, alibi 알리바이, red_herring 레드 헤링, macguffin 맥거핀, narrative 이야기 단서. 상태 표시: 공용 공개 / 발견·미공유 / 자동 공개 / 미발견.

## 5. 검증 정책
- `LINT_NO_MANDATORY_EVIDENCE` 경고 → 정보(info). `LINT_FEW_CULPRIT_EVIDENCE` 문구에서 "필수 증거" 권고 제거.
- 추가 정보: `LINT_MULTI_ROUND_EVIDENCE`(availableRounds 2개 이상).
- 추가 오류: caseRecords id 중복·모르는 라운드, evidenceNotes 의 모르는 증거/links, characterReveals 누락/출연자 아님/빈 항목.
- 추가 경고: 옵션이 꺼진 채 evidenceNotes 사용(표시되지 않음).

## 6. 소유권
- Lead: `backend/**`, `docs/**`, `tools/synthetic/**`, 계약.
- Frontend 에이전트: `frontend/**` 만.
