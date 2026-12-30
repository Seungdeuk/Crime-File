# 퍼즐형 증거 계약 (`hotspot` 방식 전용)

설계 배경은 `PUZZLE_DESIGN.md`, 수사 규칙은 `PHASE8_CONTRACT.md`. 브랜치 `phase7-ux`. 퍼즐은 **선택 기능**이며, 퍼즐이 없는 시나리오의 응답·해시·화면은 달라지지 않는다.

## 0. 공통 규칙
- 원격 push·배포 금지. 저장소 밖 `Documents\`, `private_scenarios/` 는 열지 않는다. 시험은 합성 데이터와 EP.00 만.
- 정답·해설·열지 않은 힌트·풀지 않은 보상 증거는 어떤 응답에도 넣지 않는다(해시 포함). 다른 사람의 발견·해결 여부는 종료 전 비공개.
- 예외: 작가가 보상 증거를 `mandatory` 로 지정하면, 풀지 못했어도 `mandatoryRevealBy` 라운드가 끝날 때 공용 증거함에 공개된다.

## 1. 스키마 (`variants/<인원>.json` 의 `puzzles`, 선택)
| 필드 | 뜻 |
|---|---|
| `id` | 인원판 안에서 유일 |
| `locationId`, `hotspotId` | 퍼즐이 걸린 오브젝트. 한 오브젝트에 퍼즐 1개 |
| `title` | 제목 |
| `prompt` | 문제 글 (문단 목록) |
| `image?` | 문제 그림 (`private/`), 대체 텍스트는 `imageAlt` |
| `input` | `{type: "digits"\|"text", length?}` — `length` 를 쓰면 화면에 자리 수가 보인다 |
| `answers` | 허용 정답 목록 (각 64자 이하) |
| `ignoreSpaces?` | 비교할 때 모든 공백 무시 (기본 false) |
| `discoverRounds` | 조사로 발견할 수 있는 `hotspot` 수사 라운드 |
| `solveRounds?` | 정답을 낼 수 있는 수사 라운드 (생략 = `discoverRounds`) |
| `discussionAccess?` | 발견 뒤 토론 라운드에서 `"none"` 안 보임 / `"view"` 다시 보기(기본) / `"solve"` 정답 제출 가능 |
| `hints?` | 최대 2개, 순서대로 연다 |
| `rewards` | 맞히면 받는 증거 ID (1개 이상) |
| `explanation` | 종료 후 풀이 (문단 목록) |

보상 증거: `locationId`·`hotspotId` 가 퍼즐과 같고, `availableRounds` 가 `discoverRounds` 와 같은 집합이며, 한 퍼즐에만 속한다. 기본적으로 퍼즐 물건에는 보상 증거만 둔다. 예외로 `previewEvidenceId`에 같은 물건의 비보상 증거 한 건을 지정할 수 있다. 최초 퍼즐 발견 라운드보다 이른 조사와 모든 발견 라운드에서 얻을 수 있어야 한다. 물건을 직접 조사할 때만 기존 획득 규칙으로 지급하며 퍼즐을 풀어야 얻는 정보는 넣지 않는다. 잘못된 연결은 `PUZZLE_PREVIEW_INVALID`로 거부한다.

## 2. 규칙
- 발견: `discoverRounds` 에서 퍼즐 오브젝트를 조사하면(오브젝트 횟수 1) 발견. 보상은 주지 않는다. 다른 라운드에 조사하면 "특별한 단서 없음".
- 발견한 퍼즐의 오브젝트를 다시 조사해도 횟수를 쓰지 않는다. 다시 열기·오답·재입력·힌트도 횟수를 쓰지 않는다.
- 제출 가능: 수사 라운드는 `solveRounds`, 토론 라운드는 `discussionAccess == "solve"`. 재투표 토론·투표·일시정지 중에는 불가.
- 정답 비교: 유니코드 NFKC, 앞뒤 공백 제거, 연속 공백 합치기, 대소문자 무시(+`ignoreSpaces`). 상수 시간 비교.
- 맞히면 보상 증거가 개인 증거함에 들어간다(한 번만). 공유는 본인이 정한다. 사람마다 따로 푼다.
- 제출 속도: 참가자·퍼즐마다 1분 5회 (`429 rate_limited` + `Retry-After`). 같은 `requestId` 재전송은 세지 않는다.

## 3. API
| 요청 | 본문 | 응답 |
|---|---|---|
| `POST /api/rooms/{code}/puzzles/{ref}/answer` | `{requestId, roundIndex, answer}` (answer 1~64자) | `{duplicate, correct, state}` |
| `POST /api/rooms/{code}/puzzles/{ref}/hint` | `{requestId, roundIndex}` | `{duplicate, state}` |

오류: 발견하지 않은·모르는·다른 방 ref `404 not_found` / 지난 라운드 `409 stale_round` / 일시정지 `409 paused` / 지금 제출 불가 `409 puzzle_closed` / 남은 힌트 없음 `409 no_hints` / 제한 `429 rate_limited`. 이미 푼 퍼즐에 다시 내면 `correct: true`, 중복 지급 없음.

## 4. 상태 응답
### 4.1 `state.puzzles` — 본인이 발견한 것만, 발견 순. 없으면 키 없음. 진행 중(RUNNING)의 수사·토론 라운드에서만.
```
puzzles?: [{
  ref: string,                 // "z" + 16 hex, 방별 불투명
  title: string,
  locationName: string,
  objectName: string,
  solved: boolean,
  canSolve: boolean,           // 지금 정답·힌트를 보낼 수 있는가 (solved 면 false)
  viewable: boolean,           // false 면 아래 prompt·image·hints 없음
  prompt?: string[],
  image?: ImageDTO,            // 자산 종류 "puzzle", key = ref
  input?: { type: "digits"|"text", length?: number },
  hints?: string[],            // 내가 연 것만
  hintsLeft: number,
  retryAfterSec?: number,      // 제한에 걸려 있을 때만
  rewardRefs: string[]         // 풀었을 때만 값이 있다. 본문은 evidence.mine 에서 ref 로 찾는다
}]
```
### 4.2 조사 화면의 오브젝트 (`investigation.locations[].detail.objects[]`)
내가 발견한 퍼즐이 걸린 오브젝트에만 `puzzleRef: string` 이 붙는다(라운드와 무관, `checked` 와 별개). 발견 전에는 다른 오브젝트와 완전히 같은 모양이다.

### 4.3 종료 후 `result.truth.puzzles?` (퍼즐이 있는 시나리오만)
```
[{ title, locationName, objectName, prompt: string[], image?: ImageDTO,
   answers: string[], explanation: string[],
   discoveredBy: string[], solvedBy: string[],   // "인물 이름 (닉네임)", 좌석 순
   rewards: [{ ref: string, title: string }] }]
```

## 5. 화면 (`frontend/**`)
- 퍼즐 오브젝트를 조사해 `puzzleRef` 가 오면: 결과 시트 대신 퍼즐 시트("잠겨 있습니다"). 이후 그 오브젝트는 확인 창 없이 바로 퍼즐 시트를 연다. 평면 그림·목록에 "잠김"/"열림" **글자** 표시(색만으로 구분하지 않음).
- 퍼즐 시트: 제목·장소·오브젝트, 문제 문단, 그림(확대 가능), 입력(`digits` 는 숫자 자판 `inputmode="numeric"`, `length` 가 있으면 자리 수 안내), 제출 버튼(요청 중 비활성, 중복 제출 방지), 오답이면 짧은 글자 안내 + 흔들림(`prefers-reduced-motion` 이면 움직임 없음), `429` 는 남은 초 안내, 힌트 펼치기(확인 후 서버 요청, 남은 개수 표시), 해결하면 잠금 해제 애니메이션 + 토스트 + 그 자리에서 보상 증거 보기·공개 + "증거함에서 보기".
- 발견한 퍼즐 목록("내 잠긴 것"): 수사 화면과 증거함 탭. 토론 라운드에서도 `state.puzzles` 로 보인다. `viewable: false` 면 "지금은 열 수 없습니다", `canSolve: false` 면 "지금은 정답을 낼 수 없습니다".
- 결과 화면: 퍼즐 기록(발견·해결한 사람 또는 "아무도 …", 정답, 풀이, 보상 증거 제목).
- 라운드가 바뀌면 시트를 닫는다. 기존 바텀 시트·토스트·햅틱·동작 토큰을 재사용하고 새 라이브러리를 넣지 않는다. 375px·200% 글자·터치 48px.
- 입력 중인 답은 화면 상태에만 두고 저장하지 않는다.

## 6. 소유권
Lead: `backend/**`, `docs/**`, `tools/**`. Frontend 에이전트: `frontend/**` 만. 기존 테스트를 삭제하거나 약화하지 않는다. git commit 은 Lead 만.

## 7. 알고 남겨 둔 것 (독립 보안 검토: Critical·High·Medium 없음)
- 힌트를 열거나 퍼즐을 풀면 방 `version` 이 올라 전원에게 상태가 다시 전달된다. 개발자 도구를 보면 "누군가 무언가 했다"는 것은 알 수 있다(누가·무엇인지는 알 수 없다). 수사 행동(`PHASE8_CONTRACT.md` §8)과 같은 구조이며, 없애려면 개인 행동용 별도 revision 이 필요하다.
- 정답은 같은 인원판을 쓰는 모든 방에서 같다. 직접 방을 만들어 끝까지 가면 결과 화면에서 알 수 있다.
- 제출 제한은 메모리에 있어 서버를 다시 시작하면 초기화된다 (단일 프로세스 전제).
