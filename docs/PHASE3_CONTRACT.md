# Phase 3 계약 (Lead 소유 · 구속력 있음)

기준: `docs/DESIGN.md` §19.9–19.10(승인된 A안·이미지), §21(해시 정책), §22(개인 증거보드), `docs/PHASE2_CONTRACT.md`(인증·멱등성·DTO 경계·실시간). 이 문서와 `backend/app/views/game_dto.py`, `backend/app/db/schema.sql`, `backend/app/scenario/models.py` 가 Phase 3 의 단일 기준이다. 에이전트는 이 네 파일을 고치지 않는다(필요하면 Lead 에게 요청).

## 0. 불변 원칙
1. 서버가 유일한 진실. 모든 규칙(조사 횟수·접근·투표·시간)은 서버에서 검증한다. 클라이언트 표시는 신뢰하지 않는다.
2. 응답은 `views/*` DTO(`extra=forbid`)만. `ResolvedVariant`·`Role`·`Solution`·`Evidence`·`tags` 는 직렬화하지 않는다. 증거 `kind`/`pointsTo`/`mandatory`/`availableRounds`/내부 증거 ID/이미지 파일 경로는 어떤 응답·로그·오류 메시지에도 없다.
3. REST·WebSocket·폴링·재접속 응답은 같은 `build_state` 를 쓴다. 개인 수사 기록(`/me/board`)만 예외로 본인 REST 전용이다(WS·`/state` 에 넣지 않는다).
4. 방장에게 추가 권한이 없다: 일시정지/재개/방장 이양/시작 외에 조사·열람·투표·기록에 대한 특권 없음.
5. 모든 쓰기는 `BEGIN IMMEDIATE` 한 트랜잭션: 검증 → 변경 → `rooms.version` 증가 → 이벤트(ID 만) → 멱등 기록 → 커밋 후 `notify`. 개인 수사 기록 쓰기는 `rooms.version` 을 올리지 않고 notify 하지 않는다.
6. 런타임 LLM 호출 없음. 결정론적. 시간은 `ctx.clock.now_ms()` 만 쓴다(테스트에서 `FakeClock`).
7. 실제 본편 보호: 테스트는 EP.00 과 합성 시나리오만. 합성 시나리오의 센티널 문자열은 실제 내용이 아니다.

## 1. 파일 소유권 (동일 파일 동시 수정 금지)
| 소유자 | 파일 |
|---|---|
| Lead | 이 문서, `views/game_dto.py`, `views/state.py`, `views/role.py`, `views/base.py`, `db/schema.sql`, `db/migrate.py`, `scenario/models.py`, `services/refs.py`, `settings.py`, `context.py`, `main.py`, `api/deps.py`(요청 시 P 가 수정 가능), `docs/DESIGN.md` |
| Schema (S) | `scenario/{checks,resolve,assets,lint,loader,validate,schema,docgen,queries}.py`, `docs/*.schema.json`, `docs/SCENARIO_GUIDE.md`, `docs/SCHEMA_CHANGELOG.md`, `tools/build_authoring_kit.py`, `backend/tests/fixtures/**`, `tests/test_schema_*.py`, `tests/test_scenario_*.py`, `tools/check_repo_hygiene.py`(합성 픽스처 허용), `backend/scenarios/PUBLIC_*` |
| Game (G) | `engine/*`, `services/game.py`, `ticker.py`, `api/game.py`, `views/phase.py`, `views/result.py`, `tests/game/**` |
| Investigation (I) | `services/investigation.py`, `services/asset_access.py`, `api/investigation.py`, `api/assets.py`, `views/assets.py`, `views/evidence.py`, `tests/investigation/**`. 기존 `api/rooms.py` 의 구 증거 이미지 라우트 삭제(해당 부분만) |
| Board (B) | `services/board.py`, `api/board.py`, `views/board.py`, `tests/board/**` |
| Platform (P) | `realtime/*`, `api/ws.py`, `security/recovery.py`, `services/rooms.py`, `api/rooms.py`(구 증거 이미지 라우트 외), `api/middleware.py`, `docs/DEPLOYMENT_NOTES.md`, `tools/hooks/*`, `tests/platform/**` |
| Frontend core (F1) | `frontend/src/**` 중 아래 F2 소유 외 전부 |
| Frontend board (F2) | `frontend/src/components/EvidenceBoard*.tsx`, `ImageViewer.tsx`, `frontend/src/api/board.ts`, `frontend/src/hooks/useBoard.ts`, 같은 접두 CSS(`board.css`) |
| QA (Q), Security (X) | Q: `tests/e2e/**`; X: `tests/leak/**` (기존 파일 포함). 구현 코드는 수정하지 않고 결함은 보고 |

`api/rooms.py`·`services/rooms.py` 는 P 만 고친다. 다른 에이전트가 거기에 필요한 변경이 있으면 P 가 아닌 Lead 에게 요청한다.

## 2. 상태 머신과 진행 (Game)
엔진 `engine/machine.py` 의 순수 함수와 `RoomState` 를 유지·확장한다. 서비스 `services/game.py` 가 DB 와 연결한다.

### 2.1 라운드 유형
`role_read`, `briefing`, `introduction`, `investigation`, `discussion`, `vote` (+ 엔진 삽입 `revote_discussion`, `revote`). 각 라운드 `durationSec` 가 상한이고 `advance.mode` 가 `all_ready` 면 접속 중인 참가자 전원이 완료했을 때 조기 진행(접속자가 0명이면 타이머만). `vote` 는 `timer` 만.

### 2.2 `services/game.py` 공개 함수
- `ensure_current(conn, ctx, room_id)`: `ctx.ensure_current` 로 설치된다. 방이 RUNNING/RESULT 이고 전이 시각이 지났거나(타이머) 조건이 충족(all_ready/all_voted)되었거나 일시정지 최대 시간을 넘겼으면 **전이 1단계**를 별도 `BEGIN IMMEDIATE` 로 실행하고 notify. 해당 없으면 쓰기 트랜잭션을 열지 않는다(읽기만). `build_state` 와 모든 게임 행동 서비스가 먼저 호출한다. 중복 호출·동시 호출에 안전(`phase_seq` CAS).
- `tick_all(ctx)`: 활성 방 전체에 위 로직. 티커가 주기 호출.
- `recover_rooms(ctx)`: 서버 시작 시. (a) RUNNING/RESULT 방의 `scenario_hash` 가 현재 카탈로그와 다르면 ABORTED, (b) LOBBY 방의 구 형식 해시(`h2:` 없음)는 현재 해시로 재고정, (c) 구 형식 해시의 RUNNING/RESULT 는 ABORTED, (d) 일시정지가 아닌 RUNNING/RESULT 방은 `ends_at = max(ends_at, now + restart_grace_sec)` (아무도 놓친 라운드를 잃지 않게). 일시정지 방은 그대로. 비밀·정답을 로그에 남기지 않는다.
- 한 번의 `ensure_current` 호출은 전이를 **한 단계만** 한다(새 `ends_at = now + duration` 이므로 연쇄 건너뛰기 없음).

### 2.3 전이 규칙
- 라운드를 떠날 때 같은 트랜잭션에서 `rules.mandatory_due(rv, leaving_index, shared)` 의 필수 증거를 `shared_evidence`(shared_by NULL, round_id=떠나는 라운드)에 넣는다. 최종 토론 전 모든 필수 증거가 공개된다(검증기가 `mandatoryRevealBy` 가 최종 토론 이전임을 보장).
- `vote` 단계 마감: 이 방 해당 `vote_round` 투표를 모아 `engine.vote.resolve` 로 판정(미제출은 기권), `machine.close_vote`. 동률 → `revote_discussion` → `revote`(후보는 동률 후보로 한정). 재투표 동률은 범인 승리. RESULT 1~4단계 `revealStepSec` 마다 진행, 4단계 뒤 FINISHED.
- 일시정지: 방장만(`POST /pause`, `/resume`). RUNNING 만(RESULT/LOBBY 불가). 게임당 `settings.max_pauses` 회, 1회 `settings.pause_max_sec` 초 초과 시 자동 재개(`ensure_current`). 일시정지 중에는 모든 전이·조사·공유·투표·완료가 `409 paused`.
- 방장이 오프라인이어도 진행은 서버 타이머로 계속된다(방장 연결에 의존하는 전이 없음).

### 2.4 REST (모든 쓰기는 `requestId`(UUID) 필수, 응답 `ActionResponse{duplicate, state}`)
| 메서드·경로 | 본문 | 권한·조건 | 오류 |
|---|---|---|---|
| POST `/api/rooms/{code}/round/ready` | `{requestId}` | 참가자. RUNNING·일시정지 아님·현재 단계 `advanceMode=all_ready` | 409 `not_ready_stage` `paused` |
| POST `/api/rooms/{code}/pause` | `{requestId}` | 방장·RUNNING | 403 `not_host`, 409 `paused` `pause_limit` `not_running` |
| POST `/api/rooms/{code}/resume` | `{requestId}` | 방장 | 403 `not_host`, 409 `not_paused` |
| POST `/api/rooms/{code}/vote` | `{requestId, target: str\|null}` | 참가자·`vote`/`revote` 단계·일시정지 아님 | 400 `invalid_target`(자기 자신·후보 아님), 409 `not_vote_stage` `already_voted`(다른 대상으로 재제출) `paused` |
- 투표는 확정이다. 같은 대상으로의 재전송은 멱등(`duplicate`), 다른 대상은 409. `target:null` 은 명시적 기권. 득표 현황은 결과 공개 단계 전까지 어떤 응답에도 없다(`VoteDTO.votedCount` 만).
- 전원(방에 좌석이 있는 모든 플레이어)이 제출하면 즉시 마감(`all_voted`).
- 투표자 식별은 캐릭터 ID.

### 2.5 결과(`ResultDTO`)
`views/result.py`. RESULT 단계는 `reveal_step` 까지만: step≥1 `counts`(+`revealVoters` 이면 `ballots`), step≥2 `accusedId`, step≥3 `culpritId`, step≥4 `winner`. FINISHED 만 `truth`(동기·진상·타임라인·핵심 증거 해설·엔딩·진상/엔딩 이미지). 재투표 동률로 범인 승리면 `accusedId` 없음. 그 외 시점·그 외 필드는 절대 없음.

## 3. 조사 (Investigation)
### 3.1 모드
라운드의 `investigation.mode` (생략=`evidence`). `charges` 는 모드에 따라 증거 카드 수 또는 장소 수. 횟수는 **플레이어별·라운드별 독립**.

### 3.2 `POST /api/rooms/{code}/investigate`
본문 `{requestId, locationId?: str, evidenceRef?: str}` — 모드에 맞는 정확히 하나. 모드와 다르거나 둘 다/없음이면 400 `invalid_request`.
공통 조건(전부 같은 트랜잭션 안에서 검증): 참가자, RUNNING, 일시정지 아님, 현재 단계가 investigation `main`, 대상 장소/증거가 **현재 라운드**의 조사 대상.
- **location 모드**: `locationId` 가 이 라운드 `locations` 에 있어야 한다(아니면 404 `not_found`).
  - 이미 이번 라운드에 이 장소를 골랐다면 **차감 없이** 해당 장소의 증거를 다시 보여준다(성공, `duplicate` 아님).
  - 아니면 이번 라운드 선택한 장소 수 `< charges` 일 때만 `location_visits` 에 행을 넣고 그 장소에서 이 라운드에 얻을 수 있는 모든 증거(`availableRounds` 에 현재 라운드 포함, `locationId` 일치)를 `investigations` 에 `INSERT OR IGNORE` (UNIQUE(player,evidence)). 다음 라운드에 같은 장소를 다시 고르는 것은 그 라운드 횟수 1 차감이며 이미 가진 증거는 유지·새 증거만 추가.
  - 선택은 확정·취소·환불 불가. 다른 플레이어와 같은 장소 가능.
  - 횟수 초과: 409 `no_charges`.
- **evidence 모드**: `evidenceRef` 를 해석해 현재 라운드·장소에서 열 수 있는 증거여야 한다. 이미 가진 증거는 무료. 아니면 이번 라운드 `investigations`(round_id=현재) 행 수 `< charges` 일 때만 `investigations` 에 추가. 초과 409 `no_charges`.
- 조사 가능한 증거가 없는 장소를 골라도 횟수는 소모된다(장소 선택은 확정).
- 오류: 409 `not_investigation_stage`(라운드 전환 후 포함), 409 `paused`, 404 `not_found`.
- 이전 라운드의 증거는 계속 열람 가능. 증거의 삭제·수정·위조 API 없음.

### 3.3 `POST /api/rooms/{code}/evidence/share`
본문 `{requestId, evidenceRef}`. 내가 조사해 가진 증거만(아니면 404 `not_found`). 공용 증거함에 이미 있으면 멱등. 허용 단계: RUNNING·일시정지 아님·단계 `investigation`/`discussion`/`revote_discussion`. 회수 API 없음. 응답에 누가 공개했는지는 없다.

### 3.4 DTO 노출 규칙
- location 모드의 조사 화면(`InvestigationDTO.locations[]`)은 고르기 **전**에는 증거 제목·힌트·개수 등 증거 정보가 전혀 없다. 고른 뒤 증거는 개인 증거함(`EvidenceBoxesDTO.mine`)으로 들어간다.
- evidence 모드는 장소별 봉인 카드(`SealedCardDTO`: ref·제목·힌트·opened)를 현재 라운드 대상 증거에 대해 보여준다(기존 동작과 호환). 카드 순서는 `refs.display_order_key` 로 섞는다.
- 모든 증거 카드는 같은 모양(분류·중요도·색상·아이콘 구분 없음). 개인 증거함은 발견 순서(`investigations.created_at, id`), 공용 증거함은 공개 순서(`shared_evidence.created_at`). 증거 파일명·내부 ID 비노출(ref 사용).
- 방장 포함 누구도 남의 개인 증거함·미조사 장소 증거를 볼 수 없다.

### 3.5 이미지 (`/api/rooms/{code}/assets/{kind}/{key}`, `api/assets.py`)
`can_view_asset(conn, ctx, viewer_player_id, room_id, asset_ref)` 가 유일한 결정 지점(`asset_ref = "<kind>:<key>"`). 모두 인증된 방 참가자에게만, 응답 `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`, 권한 없음·없는 자산은 동일한 404.
| kind | 열람 조건 |
|---|---|
| `victim` `briefing` `sitemap` | 게임 시작 후(LOBBY 제외) 참가자 |
| `round` (roundId) | 그 라운드에 도달(round_index ≥ 해당 라운드) |
| `locprev` (locationId) | 시작 후 참가자 (스포일러 없는 미리보기) |
| `locdetail` (locationId) | 본인이 그 장소를 조사함(location_visits 또는 그 장소 증거 보유) |
| `pu` (privateUpdateId) | 본인 역할의 개인 정보이고 그 공개 라운드 도달 |
| `evidence` (ref) | 본인이 조사했거나 공용 증거함에 있음 |
| `truth` `ending` (characterId) | 방이 FINISHED |
`views/assets.py::build_images`·각 DTO 의 `ImageDTO` 는 위 조건을 이미 만족하는 이미지의 URL 만 만든다. 대체 텍스트는 `rv.imageAlt[경로]`. 파일 읽기 전 `scenario.assets.check_asset_ref` 로 경로를 재검증한다.

## 4. 개인 수사 기록 (Board, DESIGN §22)
`services/board.py`, `api/board.py`, `views/board.py`. 응답은 `BoardDTO`. 모두 인증된 본인만. 쓰기는 `rooms.version` 을 올리지 않고 notify 하지 않는다. 게임 시작 전(LOBBY)·ABORTED 는 409 `not_started`.
| 메서드·경로 | 본문 | 비고 |
|---|---|---|
| GET `/api/rooms/{code}/me/board` | – | `BoardDTO` |
| POST `/api/rooms/{code}/me/notes` | `{text: str(≤4000), baseRev: int}` | 일반 텍스트. 제어 문자(`\n` `\t` 제외)·NUL·lone surrogate 거부(400 `invalid_note`). `baseRev != 현재` 면 409 `note_conflict` + 본문에 현재 `BoardDTO`. 같은 내용 재전송은 리비전 불변(멱등). 플레이어당 분당 60회 초과 429. FINISHED/RESULT 후에도 읽기 가능, 쓰기는 FINISHED 전까지(RESULT 허용) |
| POST `/api/rooms/{code}/me/star` | `{ref, starred: bool}` | ref 는 본인이 열람 가능한 증거여야 함(아니면 404). 집합 의미(멱등). 분당 60회 제한 공유 |
| POST `/api/rooms/{code}/me/suspect` | `{suspectId: str\|null}` | 캐릭터 ID(cast 안, 본인 캐릭터 제외) 또는 null(보류). 최종 투표와 완전히 독립 |
- 별표·메모·임시 지목은 조사 횟수·공식 증거·진행·정답·투표에 영향이 없다(코드·테스트로 독립 보장).
- 메모 본문·길이를 로그·이벤트에 남기지 않는다.
- 별표된 증거가 사라지는 경우는 없다(공개는 회수되지 않음). 응답의 `starred` 는 현재 열람 가능한 ref 만.

## 5. Platform (Phase 2 잔여)
1. 시작된 방 링크에 참가 폼 숨김 (F1 의 `Join.tsx`; P 는 백엔드 오류 코드만 점검).
2. 방장 자동 이양을 LOBBY·RUNNING·RESULT 로 확장: 방장이 접속 중이 아닌 채 `host_grace_sec` 경과하고 접속 중인 다른 플레이어가 있으면 가장 먼저 입장한 접속자에게 이양(서버 재시작 직후 방장이 한 번도 접속하지 않은 방 포함). 게임 진행은 방장과 무관.
3. 복구 코드 응답 유실: 사용 직후 `recovery_used_hash/at` 에 방금 쓴 코드의 해시를 남기고, 같은 코드가 **120초 안에** 다시 오면(그 사이 토큰 버전이 그대로일 때) 같은 새 토큰을 결정적으로 다시 돌려준다(`derive`: HMAC(server_secret, "recov|player|token_version")). 120초 후엔 400. 코드는 여전히 1회용이며 다른 코드나 다른 좌석에는 적용되지 않는다. 스로틀·균일 응답 유지.
4. 같은 공인 IP 6명 동시 참여(REST 입장·준비·시작·WS 6개+재접속 중복)가 어떤 한도에도 걸리지 않음을 테스트로 검증하고, 걸리는 한도는 조정.
5. 재접속 중 일시적 중복 연결(플레이어당 5 소켓 한도 내)·이전 소켓 정리 검증.
6. `X-Forwarded-For` 신뢰 경계·프록시 정책 문서(`docs/DEPLOYMENT_NOTES.md`): `TRUSTED_PROXY`, 단일 프록시 가정, 프록시가 헤더를 덮어쓰기/덧붙이기 해야 함, 앱 포트 직접 노출 금지, 2단 프록시/CDN 시 `TRUSTED_PROXY_HOPS`(필요하면 구현).
7. pre-commit 훅 설치(`tools/install_hooks.ps1`)와 실행 확인(위반 커밋이 거부되는 것까지, 임시 파일은 되돌림). 설치는 로컬 git 설정(`core.hooksPath`)만 바꾼다.

## 6. 스키마·검증기 (Schema)
모델은 Lead 가 이미 확장했다(`scenario/models.py`): `Investigation.mode`, `Location.detailImage`, `Round.image`, `Scenario.{victimPortrait,briefingImage,siteMap,imageAlt}`, `PrivateUpdate.image`, `ImageContent.transcript`, `Solution.{truthImage,endingImages}`, `Variant.imageAlt`, `EvidenceTags.kind`. Schema 는 다음을 구현한다.
- 해시를 §21.3 방식으로 변경(`resolve.compute_hash`: `model_dump(mode="json", by_alias=True, exclude={"hash"}, exclude_defaults=True)`, 접두사 `h2:`). 알려진 기본값 스냅숏 테스트로 "기본값 불변" 규칙 고정. EP.00 의 4·5·6 해시 변화 기록.
- `resolve_variant`: `ResolvedVariant` 의 `victimPortrait/briefingImage/siteMap/imageAlt`(공통+Variant 병합, Variant 우선) 채움.
- `checks`/`assets`: 새 이미지 경로 전부(폴더 규칙 `public/` vs `private/`, 정규형, 대소문자, 존재). `imageAlt` 키는 해당 파일에 선언된 이미지 경로여야 함(없으면 오류), `endingImages` 키는 cast 안, `mode=location` 인 라운드의 `charges` ≤ 장소 수 권장(초과 경고), `mode=location` 라운드의 장소에 그 라운드 증거가 하나도 없으면 경고, 이미지 증거에 `transcript` 없으면 info, 이미지 경로에 alt 없으면 info. `mode` 필드 없는 기존 시나리오는 동작·검증 결과 불변.
- `lint`(경고 전용, 엔진 강제 아님): `tags.kind` 가 일부에만 있거나 `decisive` 가 하나도 없으면 info, 필수 증거가 `red_herring` 이면 경고. 비율·개수는 강제하지 않는다.
- `docgen`/`schema`: JSON Schema·가이드 자동 생성, 동기화 테스트 통과.
- 합성 시나리오 `backend/tests/fixtures/scenarios/syn-location/`(4·5·6인, `mode: "location"`, 한 장소에 여러 증거, 라운드별 신규 증거, 필수 증거, 이미지 필드 전부 + 합성 PNG 소량, 센티널 문자열 포함, 증거 kind 태그 포함)와 evidence 모드 호환 케이스. 허용 목록·매니페스트 검사에 합성 픽스처 경로를 명시적으로 추가.
- `SCENARIO_GUIDE.md` 에 §11.5 제작 가이드(진짜 단서·레드 헤링·맥거핀 혼합, 1차 가설·2차 검증, 장소 간 연결, 의심 분산, 반박 단서, 충분한 정보, 모든 장소의 가치, 이미지·텍스트 정합성, 증거 ID·파일명에 정답 암시 금지)와 location 모드 규칙(기본 charges 2, `mode` 명시) 추가. `docs/SCHEMA_CHANGELOG.md`.
- `tools/build_authoring_kit.py` 로 `scenario-authoring-kit.zip` 재생성(최신 JSON Schema 2개, SCENARIO_GUIDE, EP.00 예제, 합성 location 예제, SCHEMA_CHANGELOG, 등록·검증 방법 `REGISTER_AND_VALIDATE.md`). 본편·비밀·환경변수 미포함, 파일 목록 테스트로 고정.

## 7. 프런트엔드 (F1/F2)
`frontend/src/api/types.ts` 는 `game_dto.py` 와 필드명이 같다(상태 문자열 대소문자는 서버 값 그대로: status 는 대문자, phase.type/stage 는 소문자). 새 쓰기 API 는 모두 `post()`(requestId 자동). 화면(F1): 단계별(`role_read`·`briefing`·`introduction` → 완료 버튼(all_ready)·타이머·일시정지 배너), 조사(location/evidence 모드), 증거함 진입, 토론, 투표/재투표, 결과 단계 연출, 최종 진상·엔딩, 방장 일시정지/재개, 이미지 표시, 시작된 방 링크에서 참가 폼 숨김. F2: `EvidenceBoard` 컴포넌트(전체/중요(별표)/공개 필터·검색·상세·이미지 썸네일·확대/전체 화면·별표·공개 버튼·개인 메모 자동 저장·임시 지목, 개인 기록 vs 공용 증거함 구분, 어두운 차콜/네이비 + 금색 별표, 모바일 우선). 증거 카드는 분류·중요도에 따라 모양·색·아이콘이 달라지지 않는다(별표는 사용자 본인 표시). 텍스트는 React 텍스트 노드로만 렌더(`dangerouslySetInnerHTML` 금지).

## 8. 검증 기준(최종)
Q: 4·5·6인 전체 흐름(합성 location, EP.00 evidence), 범인 1명, 횟수 초과, 동일 장소 재열람, 동시·중복 조사, 라운드 전환 중 조사, 미조사 장소 차단, 공유 후 공용 접근, 필수 증거 자동 공개, privateUpdates 공개 시점, 타이머·일시정지, 방장 이탈, 서버 재시작 복구, 재접속·폴링, 비밀 투표·자기 투표 차단·동률·기권, 결과 전 정답 차단, EP.00 회귀, 같은 IP 6인, SQLite 동시 정합성, 개인 기록 14개 항목(§22 12.6).
X: 센티널(증거 kind/pointsTo/태그, 정답, 엔딩, 이미지 경로, 메모, 임시 지목) 누출을 REST·WS·이미지·오류·로그에서 검사, 새 엔드포인트 권한 매트릭스, 방 간·플레이어 간 격리, 방장 우회, 증거 ID/파일명 비노출, 정렬 순서로 중요도 비노출.
