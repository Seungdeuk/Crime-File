# Phase 4 계약 (Lead 작성, 모든 에이전트가 따른다)

기준: Phase 3 승인 커밋 `c2699d1`, `9b81d08`. 브랜치 `phase4-ui-polish`. **원격 푸시 금지, 에이전트 커밋 금지(Lead 만 커밋)**. 새 게임 규칙·새 상태 머신·스키마 변경을 만들지 않는다. EP.00(`backend/scenarios/ep00-lost-trophy/**`)은 수정 금지. 본편·실제 범인·반전·비밀·증거는 출력·기록 금지(합성 시나리오 `backend/tests/fixtures/scenarios/syn-location` 와 EP.00 만 사용). 루트의 프로토타입 파일(`app.js` 등)은 건드리지 않는다.

## 1. 디자인 시스템 (Art Direction V1.0)
반실사 그래픽 노블 / 한국형 범죄 추리 드라마 / 빈티지 수사 파일 / 저채도 / 종이 질감 / 노란 증거 마커 / 비잔혹 / 모바일 우선.
- 색·글꼴·간격·모양·터치 크기는 **`frontend/src/styles/tokens.css` 변수만** 쓴다(화면 CSS 에 #hex·px 매직 넘버 금지, 새 값이 필요하면 Lead 에게 요청하거나 tokens 에 한 줄 추가하고 보고).
- 공통 컴포넌트는 **`frontend/src/ui/index.tsx`** (`Button, Card, Doc, Marker, Badge, Banner, Tabs, Sheet, Skeleton, ProgressBar, Icon`) + `ui/ui.css`. 기능이 모자라면 props 를 **추가만** 한다(기존 props·동작 변경 금지, 새 컴포넌트는 `ui/` 에 파일을 추가). `ui/` 는 Design System 에이전트만 수정한다. 다른 에이전트는 필요한 변경을 보고서에 적는다.
- 장문 역할 대본·증거 문서는 `Doc`(종이, 명조 계열, 줄간격 1.8, 본문 18px) 로 보여 준다. 이미지 안의 글자는 항상 `transcript`/`alt` 텍스트도 제공.
- 모든 상호작용 요소: 최소 48×48px, `:focus-visible` 링, 한국어 `aria-label`, 색만으로 상태를 전달하지 않기(텍스트·아이콘 병행), 360px 에서 가로 스크롤 금지, 16px 미만 입력 글자 금지(iOS 확대 방지), `prefers-reduced-motion` 존중. 과도한 애니메이션·불필요한 이미지 로딩 금지(지연 로딩, 보이는 것만).
- 구 클래스(`.btn .card .badge …`, `src/index.css` 호환 레이어)는 화면을 `ui/` 컴포넌트로 옮기면서 쓰지 않게 한다. 소유 화면을 다 옮기면 보고서에 "삭제 가능한 구 클래스"를 적는다(삭제는 Lead 가 최종에).

## 2. 파일 소유권 (겹치면 안 된다)
| 에이전트 | 소유 |
|---|---|
| Design System | `frontend/src/ui/**`, `src/styles/**`, `src/index.css`, `src/App.tsx`, `src/main.tsx`, `src/nav.ts`, `src/screens/{Home,Join,Lobby,Room}.tsx`, 신규 `src/screens/{EpisodeDetail,ErrorScreen}.tsx` 등 화면 밖 셸, `src/components/{ConnBanner,CopyButton,QrCode,ConfirmButton}.tsx`, 해당 `*.test.tsx` |
| Game UI | `src/screens/Started.tsx`, `src/screens/game/{PhaseHeader,RoleCard,PeoplePanel,ReadyPanel,Recovery}.tsx`, 신규 `src/screens/game/{RoundIntro,Discussion,FinalDefense,SiteMapSheet}.tsx`, `src/game.css`, `src/game/names.ts`, `src/hooks/{useCountdown,useGameAction,useRoomState}.ts`, 해당 테스트 |
| Investigation UI | `src/screens/game/InvestigationPanel.tsx`(+신규 `LocationCard/EvidenceViewer` 등 같은 폴더 신규 파일), `src/components/{EvidenceBoard,GameImage,ImageViewer}.tsx`, `src/components/board.css`, `src/hooks/useBoard.ts`, `src/api/board.ts`, 해당 테스트 |
| Result UI | `src/screens/game/{VotePanel,ResultPanel,TruthPanel}.tsx`, 신규 `src/screens/game/result/**`, 해당 테스트 |
| Backend Hardening | `backend/app/**`, `backend/tests/**`(기존 e2e/leak 포함 필요 시 수정, 기준 약화 금지), `docs/DESIGN.md`(§25 추가), `docs/DEPLOYMENT_NOTES.md`, `tools/**` |
| (후속) QA / Security / Review | 테스트·도구만. 구현 결함은 보고(수정 필요 시 Lead 승인 후) |
공유 파일(`src/api/types.ts`, `src/api/client.ts`, `src/api/game.ts`, `src/api/session.ts`)은 **추가만** 가능(필드 추가는 백엔드 DTO 와 맞출 것). 서로의 `Common` props(`code, token, state, onState, refresh`)는 유지한다.

## 3. 화면 목록(필수) 과 담당
Design System: 서비스 메인, 에피소드 목록·상세(제목·시놉시스·인원·포스터), 방 생성·QR 입장, 대기실, 오류·연결 상태 화면(서버 오프라인, 방 없음, 만료, 잘못된 코드, 재접속 중, 폴링 폴백 안내).
Game UI: 개인 역할 카드, 사건 브리핑(+피해자 초상화), 용의자 자기소개(+초상화), 자유 토론·중간 사건 전개(MC 텍스트·라운드 이미지), 최종 변론, 라운드 전환 안내(라운드 이름·남은 시간·전원 동의·남은 조사 기회 항상 접근), 현장 배치도 시트, 게임 복구·재접속.
Investigation UI: 현장 조사(배치도, 장소 미리보기 카드, 남은 기회, 선택·확정 시트 "확정 후 변경 불가", 상세 이미지, 이번 라운드 획득 증거, 재열람, 조사 완료·동의 연결), 증거 열람(이미지 확대·전체화면·핀치, 판독 텍스트), 개인 증거보드·공용 증거함·별표·필터(전체/중요/공개)·제목 검색·공개·메모 자동 저장(모바일 키보드)·임시 지목.
Result UI: 비밀 투표·재투표, 결과 순차 연출(최다 득표 → 실제 범인 → 검거 성공/실패 → 동기·전말 → 타임라인 → 반전·복선 → 증거 해설 → 캐릭터별 엔딩·이미지). **서버가 단계별로 보내는 데이터(`state.result`, `reveal_step`)만 쓰고, 받지 않은 정답을 화면에서 숨기는 구현 금지.** 연출은 서버 단계와 독립된 순차 표시일 수 있으나 데이터는 서버가 준 만큼만.

## 4. 이미지 UX (Investigation UI 담당 컴포넌트를 모두가 재사용)
- `GameImage`(인증 Bearer 로 blob 가져오기 — 유지): `loading="lazy"` 동등 동작(IntersectionObserver 로 보일 때만 요청), 원본 비율 유지(`object-fit: contain`, 중요한 증거 잘림 금지), alt·판독 텍스트, 로딩 스켈레톤, 실패 시 **스포일러 없는 일반 문구**("이미지를 불러오지 못했습니다") + 다시 시도, 오류 문구·alt 에 경로·ID·파일명 금지.
- `ImageViewer`: 탭으로 전체화면, 확대·축소 버튼, 핀치·더블탭 확대, 드래그 이동, 키보드(+/-/Esc), 닫으면 포커스 복귀, `aria-modal`. 이미지가 없는 시나리오도 정상.
- 비공개 이미지는 권한이 생긴 뒤에만 URL 이 상태에 나타나며(서버 보장) 클라이언트는 URL 을 미리 만들거나 프리페치하지 않는다.

## 5. 라운드·상태 재사용
`screenKind(state)`(`game/names.ts`)와 기존 라운드 종류(role_read, briefing, introduction, investigation, discussion, midgame(없으면 discussion), final_defense(없으면 discussion), vote, revote)를 그대로 쓴다. 새 서버 상태·API 를 만들지 않는다(Backend Hardening 이 지정한 것 제외). MC 텍스트·라운드 이미지로 "중간 사건 전개"/"최종 변론"을 보여 준다.

## 6. 테스트 의무
각 UI 에이전트는 자기 컴포넌트에 vitest + @testing-library 테스트를 쓴다(`npm run test`). 실행: `cd frontend; npm run test; npm run build; npm run lint` 모두 통과해야 보고. 다른 에이전트 파일 때문에 빌드가 깨지면 그 파일은 고치지 말고 잠시 후 재시도(최대 3회) 후 보고. 한 번에 많은 파일을 쓰지 말고 수시로 빌드한다.

## 7. Backend Hardening 요구 (Phase 3 잔여)
1) 게임 쓰기 API 속도 제한(조사·공개·round ready/unready·vote·pause/resume, 플레이어별 분당 상한, 정상 플레이에는 절대 걸리지 않는 값, 설정 가능; 같은 공인 IP 6인 동시 정상 플레이 보장 테스트). 429 + `Retry-After`, 응답 형식 통일, 기존 xfail `test_finding_game_writes_have_no_rate_limit` 를 통과 테스트로.
2) 실제 ticker 루프 검증(`ticker_enabled=True` 로 실제 시간 흐름, 짧은 타이머 시나리오로 전환 관찰).
3) 실제 uvicorn 서버 기반 HTTP+WebSocket E2E(`backend/tests/realserver/`, 서브프로세스로 uvicorn 기동, 4/5/6인 전체 게임·실제 타이머 만료·전원 동의·동의 취소·재접속·폴링 폴백·서버 재시작 복구·같은 IP 6인), 느리지 않게 합성 시나리오의 짧은 시간 변형 사용.
4) 개인 정보(`privateUpdates`) 원본 ID 노출 제거: 응답·이미지 URL 의 ID 를 방별 불투명 ref 로(`services/refs.py` 패턴). 소유자 권한 규칙·테스트 유지.
5) 일시정지 중 장시간 서버 중단 후 복구 정책 결정·구현·테스트(제안: 복구 시 `paused_at=now` 로 일시정지 상한을 다시 시작하거나 명시적으로 유지 — 근거와 함께 DESIGN §25 에 기록).
6) 기존 xfail: 동형 문자(키릴·그리스 등 라틴과 비슷한 글자) 닉네임 위장 개선(혼동 문자 접기로 중복 판정; 정상 한글·영문 닉네임을 막지 않음), 해당 xfail 을 통과 테스트로.
7) 공개 포스터 API: 에피소드 목록·상세용 포스터(`public/` 이미지만, 인증 불필요, `/api/scenarios/{id}/poster`, 캐시 허용, 없으면 404, 비공개 경로 접근 불가). 목록/상세 DTO 에 `hasPoster` 불리언 추가(경로 노출 금지). 비공개 이미지·본편 보호 테스트 포함.
8) 모든 변경 후 `backend/tests` 전체 회귀 통과(느림, 파일로 출력). `docs/DESIGN.md` §25 에 설계·결정·테스트 결과 기록.
