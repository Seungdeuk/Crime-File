# Phase 4 보안 검증 기록 (Security 에이전트)

기준: 브랜치 `phase4-ui-polish`, 승인 기준 `c2699d1`. 구현 코드(`backend/app`, `frontend/src` 비테스트)는 수정하지 않았다. 합성 시나리오(`syn-location` 변형 `syn-sec`)만 사용했고 EP.00·본편은 건드리지 않았다. 서버는 8000/5173 을 쓰지 않고 OS 가 준 빈 포트의 실제 uvicorn(서브프로세스, 임시 DB)으로 띄웠고 끝나면 종료·삭제했다.

## 0. 요약

| 항목 | 결과 |
|---|---|
| 1 이미지 접근 행렬 (실서버) | **통과** (8,704 탐침, 불일치 0) |
| 1 경로·인코딩·헤더·Range·메서드 공격 | **통과** (정보성 관찰 1건) |
| 2 불투명 ref·원본 ID 전수 스캔 (4/5/6인 + WS) | **통과** |
| 3 프런트 소스/번들 정적 검사 | **통과** |
| 4 DOM 스포일러 테스트 | **통과** |
| 5 속도 제한·닉네임·포스터/상세·일시정지 | **통과** + 결함 1건(Low, 닉네임) |
| 6 기존 leak/authz 기준 약화 점검 | **약화 없음** (강화 3, 정당한 변경 4) |

결함: **Low 1건**(닉네임 대문자 동형 문자), **Info 4건**. 심각도 Medium 이상 없음.

새 테스트(`pytest`, `vitest`) 결과는 §8.

## 1. 이미지 접근 행렬 (`backend/tests/leak/test_phase4_asset_matrix.py`)

방법: 5인 방 하나를 LOBBY → r-read → r-brief → r-intro → r-inv1(조사 전·후) → r-talk1(공유 전·후) → r-inv2 → r-talk2 → r-vote → RESULT step 1~4 → FINISHED 까지 실제 진행하며 **단계마다** 68개 키 × 8 행위자(무인증, 잘못된 토큰, 타 방 토큰, 참가자 5명)를 요청했다. 키는 모든 kind(victim, briefing, sitemap, round×8, locprev×5, locdetail×5, pu(ref/원본ID)×3, truth, ending, evidence(ref/원본ID)×12, portrait(ref/원본ID)×6) 이며, 서버 비밀을 아는 테스트가 방별 ref 를 계산해 **미공개 증거·타인 개인 정보·시작 전 초상화**의 진짜 ref 로도 접근을 시도했다. 기대값은 계약 §3.5 에서 이 파일이 독자적으로 유도했다(장부: 누가 어느 장소를 조사했는지, 누가 공유했는지, 필수 증거 자동 공개).

| 측정 | 값 |
|---|---|
| 단계 | LOBBY, r-read, r-brief, r-intro, r-inv1(전/후), r-talk1(공유 전/후), r-inv2, r-talk2, r-vote, RESULT 1~4, FINISHED (16곳). RESULT 는 step 1 에서 시작하므로 step 0 은 존재하지 않음(엔진 `reveal_step=1`) |
| 탐침 | 8,704 (200: 730, 참가자 404: 4,710, 무인증류 401: 3,264) |
| 기대와 불일치 | **0** |
| 200 응답 | 전부 `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`, `image/png`, PNG 시그니처, 기대상 허용된 경우만 |
| 참가자 404 응답 | **본문·헤더 완전 동일 1종**(kind·키·단계·행위자 무관) |
| 무인증/잘못된 토큰/타 방 토큰 | **세 경우 모두 동일한 401 1종** → 방 존재 여부·자산 존재 여부 비노출 |
| ABORTED (서버 재시작으로 시나리오 변경된 방) | 모든 kind 404 (고정된 시나리오가 없어 보수적으로 전부 거부). `test_aborted_room_assets` |
| 로그 | 접근 로그 요청 줄(공격자가 보낸 경로) 제외, 앱 로그에 원본 ID·센티널·`Bearer`·Traceback 없음, `token=` 없음 |

개별 확인: 미조사 장소 locdetail 404, 미공개 증거 이미지 404(소유자만 200, 공유·필수 공개 후 전원 200), 결과 전 truth/ending 404(FINISHED 에서만 200), LOBBY 의 portrait/victim 404, 타인 pu ref 404(방장 포함), 원본 ID/파일명(`pu-hidden-twist`, `ev-atrium-photo`, `alpha`)으로의 접근 전부 404, 이미지 없는 장소(vault, roof)·이미지 없는 라운드 404.

### 1.1 경로·인코딩·헤더 공격 (`test_phase4_attacks.py`)
요청 줄을 `http.client` 로 그대로 보냈다(httpx 의 `..` 정규화 회피). 65개 변형(`..`, `%2e%2e`, `%2f`, `%5c`, 백슬래시, `..;`, NUL, 이중 확장자, 대소문자, 전각 문자, 오버롱 UTF-8, RTL 마크, 65자 초과 키, 트레일링 슬래시, 추가 세그먼트, 평문 원본 파일명)가 모두 **표준 404 와 동일**했다. 정적 서빙 탐침(`/scenarios/.../assets/private/...`, `/private/...`, `/static/...`, 포스터 하위 경로 `..`, `/.env`, DB 경로 등 22개)은 이미지·PNG 시그니처·센티널을 한 번도 돌려주지 않았다.
- Range(`bytes=0-3`)·`If-None-Match`·`If-Modified-Since`·`If-Range`: 허용된 자산은 200/206 + `no-store`, 304 없음, `ETag`/`Last-Modified`/`Content-Disposition` 없음. 권한 없는 자산에 붙여도 표준 404 와 동일.
- HEAD/POST/PUT/DELETE/OPTIONS/PATCH: 허용·비허용 자산이 같은 응답(404/405).
- **정보성(I-1)**: 라우터 정규식의 `$` 때문에 `/assets/victim%0a`(끝 개행)도 `/assets/victim` 과 같은 자산으로 해석된다. 권한 판단은 같은 키로 하므로 접근 범위는 늘지 않는다(Phase 4 후속 수정: 제어 문자 경로는 라우팅 전에 404, `test_trailing_newline_is_not_an_alias`). 캐시 키·WAF 규칙을 우회하는 별칭이 될 수 있으므로 프록시에서 개행을 거부하거나 `_KEY_RE` 를 `\Z`/`fullmatch` 로 바꾸길 권고.

### 1.2 포스터·상세 라우트
- `GET /api/scenarios/{id}` 와 목록 모두 키가 정확히 공개 필드 11개(`id, episode, title, publicSynopsis, genres, difficulty, estimatedMinutes, supportedPlayers, props, rules, hasPoster`)이며 본문에 센티널·경로·`assets`·`ev-`·`solution`·`roles` 없음.
- `/poster`: `public/` PNG 만, `Cache-Control: public, max-age=3600`, nosniff, `image/png`. 포스터 경로가 `private/truth.png`, `public/../private/truth.png`, `../scenario.json`, `poster.png.png` 인 변형 시나리오는 모두 404 이고 `hasPoster=false`(또는 시나리오 자체가 거부됨). 경로 탈출·대소문자·NUL·점·하위 경로 변형 11개는 포스터 자체가 아닌 파일을 돌려주지 않았다.

## 2. 불투명 ref (`test_full_games_4_5_6_players_no_raw_ids_paths_or_cross_room_refs`)
4인·5인(2방)·6인 방을 같은 서버에서 동시에 끝까지 플레이(조사, 공유, 별표, 메모, 투표, 결과, 오류 유도 요청 포함, 방마다 모든 플레이어의 실제 WebSocket 연결)하며 **모든 REST 응답·WS 프레임**(수백 건)을 모았다. 시나리오 JSON 에서 뽑은 증거·개인 정보 ID 전부, 모든 이미지 파일 경로와 파일명, `private/`, `assets/public|private`, `scenario.json`, `pointsTo`, `mandatoryRevealBy`, `availableRounds`, `"tags"`, `"kind"`, `red_herring`, `macguffin`, `"importance"` 가 어느 응답·프레임·서버 앱 로그에도 없었다. 원본 ID 를 입력으로 넣은 오류 응답(investigate/share/star/suspect/vote/assets)이 입력을 되돌려주지 않았다.
- 같은 인원수 두 방(a5, b5)의 evidence/pu/portrait ref 집합이 **서로 겹치지 않는다**(방별). 형식 `e|u|c + 16hex`. 같은 방에서는 재조회해도 안정적.
- `role.privateUpdates[].id` 와 이미지 URL 키가 ref 이고 소유자만 열 수 있다. 원본 ID 는 소유자도 열 수 없다.

## 3. 프런트 정적 검사 (`frontend/src/source.security.test.tsx`, 14개)
- `dangerouslySetInnerHTML`/`innerHTML`/`outerHTML`/`insertAdjacentHTML`/`document.write`/`eval`/`new Function`: **없음**. `console.*`·`debugger`: **없음**.
- 토큰: `localStorage` 는 `api/session.ts` 한 곳, 쿠키 없음. URL·쿼리·해시·history 에 토큰 없음. WebSocket 주소에 토큰 없음(첫 메시지 `auth`).
- 이미지: `<img>` 는 `GameImage`·`ImageViewer`(blob), `QrCode`(data URL), `EpisodePoster`(공개 `/api/scenarios/{id}/poster`) 4개 파일뿐. 방 이미지는 `useAuthImage`(fetch + `Authorization: Bearer`, `/api/` 로 시작하는 URL 에만)로만 나간다. `<link rel=preload|prefetch>`, `<picture>/<source>/<video>/<iframe>`, `new Image()`, CSS `url(/api/...)`, 배경 이미지 `url()` 없음.
- alt/aria-label/title 에 id·ref·url·path 보간 없음. 이미지 실패 문구는 단일 상수 `IMAGE_FAIL_TEXT`.
- 빌드 산출물(`vite build` 를 임시 폴더에 새로 빌드해 확인, 기존 `frontend/dist` 와 해시 동일: `index-PmDHXNO4.js`, `index-GYrKSASn.css`): 센티널·`PUBLICMARK`·`syn-*`·`ev-*`·`pu-*`·`ep00`·`lost-trophy`·`SERVER_SECRET`·`pointsTo`·`mandatoryRevealBy`·`availableRounds` 없음, `sourceMappingURL`·`.map` 없음, `localhost`/`127.0.0.1` 박힘 없음. (`culpritBrief` 필드명은 범인 본인 응답을 표시하는 코드이며 값은 없다.) 이 검사는 `frontend/dist` 가 있을 때 자동으로 실행된다(없으면 skip).

## 4. DOM 스포일러 (`frontend/src/screens/Started.security.test.tsx`, 15개)
실제 `Started` → 결과/투표/증거함/조사 패널을 렌더하고 `document.body.innerHTML` 전체(숨김 요소 포함)를 검사했다.
- RESULT step 별: step 1 은 득표만(진범 이름은 DOM 어디에도 없음), step 2 는 지목만, step 3 은 범인까지, step 4 는 승패까지 — **다음 단계 필드는 숨김 DOM 으로도 없다**. FINISHED 에서 truth 는 한 단계씩만 DOM 에 있다(타임라인·증거 해설·엔딩은 열리기 전 없음). 재렌더 시퀀스(1→2→3)에서도 미래 정보 생성 없음.
- 투표: 본인은 후보에 없음, 제출 후에는 내 선택과 `제출 수` 만(타인 선택·득표·`→`·집계 없음), 기권은 기권으로만 표시.
- 증거 카드: kind/importance/decisive/red_herring/macguffin/pointsTo/mandatory/availableRounds/`private/`/`.png`/`ev-` 문자열과 `data-kind|importance|category` 속성 없음(레이아웃 클래스 이름은 제외).
- 이미지 실패: 일반 문구만. alt/aria-label/title/본문에 `/api/`, `assets`, 파일명, ref, 토큰, `404`, `not_found` 없음.
- 요청 규율: 모든 `/assets/` fetch 가 `Bearer` 헤더와 `/api/rooms/{code}/assets/` 로 시작, `<img src>` 는 `blob:`/`data:` 뿐, `<link>`·`picture`·`iframe` 없음, 화면에 보이기 전(IntersectionObserver 미발동)에는 지연 이미지 요청 없음, 토큰이 DOM 에 나타나지 않음.

## 5. 신규 변경점 공격

### 5.1 게임 쓰기 속도 제한 (`GAME_WRITE_LIMIT_PER_MIN=8` 서버, 6인 같은 IP)
- 새 requestId 8회 후 429. 본문 `{"error":{"code":"rate_limited","message":...}}` 뿐, `Retry-After`=정수 초, `Cache-Control: no-store`, `X-RateLimit-*`·한도 수치·창·플레이어 ID·스택 없음.
- 우회 시도: `X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `X-Client-IP` 위조 → 계속 429(키는 player_id). **토큰 복구**(`recovery-code` → `recover`, 같은 `playerId`)로 새 토큰을 받아도 계속 429. 다른 플레이어(같은 IP)는 영향 없음.
- 24개 동시 연결(서로 다른 requestId)에서 정확히 8건 통과·16건 429(한도 초과 통과 없음, 이번 실행 기준. 코드상 확인-기록은 비원자적이므로 이론적 초과 여지는 I-3).
- 같은 IP 6인이 기본 한도(90/분)로 오류 유도 요청까지 섞어 끝까지 플레이: 429 0건. 멱등 재전송은 한도를 소모하지 않는다(설계, 기존 leak 테스트로도 고정).

### 5.2 닉네임 혼동 문자
- 정상 닉네임 31개(한글, 영문, 일본어, 키릴 단독 `Ольга`/`Иван`, 그리스 단독 `Σοφία`/`Νίκος`, 악센트, `O0`, `l1I`, `Il1`, `rn`/`m`, 이모지, 한 글자)가 모두 통과하고 서로 충돌하지 않는다. 실제 `join` 에서 `Аlice`(키릴 А)·`ALICE`·전각 `Ａlice` 는 409, `Ольга` 는 201.
- 흔한 위장 조합 21개(키릴·그리스 소문자 유사 글자, 전각, 수학 알파벳, 원문자, 자모 결합, ß/SS, 점 없는 ı)가 모두 같은 키로 접힌다.
- **결함 F-1 (Low)**: 소문자로 접힌 뒤 라틴과 달라지는 **대문자 모양 동형 문자**는 통과한다. 재현: 방에 `Bob` 이 있을 때 `Воb`(키릴 В U+0412) 입장이 201. 같은 부류: 키릴 В Т М Н, 그리스 Β Τ Ζ Η Ν Υ(예: `Μax`, `Νick`, `Τim`). `test_finding_capital_only_cyrillic_greek_lookalikes_not_folded` 가 strict xfail 로 고정한다. 영향: 로비 안에서 같은 방 참가자를 닉네임으로 사칭(방에 좌석 번호가 함께 표시되고 게임 중에는 캐릭터 이름을 쓰므로 영향 작음). 권고: 소문자 접기 **전에** 대문자 유사 문자(В→B, Т→T, М→M, Н→H, Β→B, Ν→N, Υ→Y, Ζ→Z, Η→H, Τ→T)를 접는다. 적용 후 `Ольга`·`Иван`·`Σοφία`·`Νίκος` 같은 정상 단독 이름이 서로 또는 라틴 이름과 충돌하지 않는지 `test_legit_nicknames_*` 로 회귀 확인.
- 잔여(정보, 의도된 절충): 라틴 내부(l/I, 0/O, rn/m), 소형 대문자(`ᴀ`), 한글 자모(`ㅇ`↔`o`)는 접지 않는다. 측정 결과는 `test_residual_confusables_are_recorded_not_asserted`.

### 5.3 일시정지
- 방장만 pause/resume(타인 403), 일시정지 중 중복 pause 409, 자동 재개 `PAUSE_MAX_SEC`(3초로 줄여 측정), 게임당 3회 후 `pause_limit`, **방장 이양으로 횟수 초기화 불가**. 플레이어가 시도할 수 있는 최대 정지 = `max_pauses × pause_max_sec`(기본 3×300초).
- 일시정지 중 서버를 두 번 재시작: 일시정지 유지, 상한이 재시작부터 다시 계산, **`pause_count` 는 DB 에 남아 초기화되지 않음**(이후 pause 는 총 3회에서 막힘). 재시작은 플레이어가 일으킬 수 없는 운영자 행위이므로 "복구 시 상한 재시작"으로 플레이어가 무한 정지를 만들 수는 없다. 잔여 위험(I-4): 입력으로 서버를 비정상 종료시키는 결함이 따로 있으면 반복 재시작으로 정지가 연장될 수 있으나 이번 측정에서 그런 입력은 없었다.

### 5.4 429·기타 응답
`create`/`recover`/`preview` 의 429 도 같은 `rate_limited` 형식이며(기존 leak 스위트), 위 게임 쓰기 429 와 동일한 필드만 가진다.

## 6. 기존 leak/authz 스위트 변경 점검 (`git diff c2699d1 -- backend/tests/leak`)
7개 파일, +67/−20. 허용 목록 확대·삭제된 단언을 모두 나열한다.

| # | 변경 | 분류 | 평가 |
|---|---|---|---|
| 1 | `harness.py` `PLAYER_KEYS` 에 `"portrait"` 추가 | **허용 목록 확대** | 타당: 새 DTO 필드(`players[].portrait`, `ImageDTO`). 응답 키 화이트리스트가 구현과 같은 DTO 를 가리키며, 이 필드의 내용(ref URL)은 §2·행렬 테스트가 별도로 검증 |
| 2 | `syn_env.py` pu 기대값을 ref 기준으로 + 원본 ID 키는 `None`(누구에게도 불가) | 강화 | 원본 ID 접근을 새로 금지 |
| 3 | `syn_env.py::scan_syn` 의 "소유자 본인·공개 이후에는 pu ID 허용" 예외 삭제 → 원본 ID 는 항상 문제 | **단언 삭제처럼 보이나 강화** | 예외 조건이 사라지고 더 엄격해짐 |
| 4 | `test_assets_access.py` STATIC_PROBES 에서 `/api/scenarios/ep00-lost-trophy` 제거 | **삭제된 탐침** | 타당하되 보완 필요: 공개 상세 라우트 `GET /api/scenarios/{id}` 가 200 이 되었다. 대체 검증은 이 문서의 `test_scenario_detail_and_list_dto_expose_only_public_fields`(합성 시나리오). 같은 DTO 이므로 EP.00 도 같은 필드만 나간다 |
| 5 | `test_assets_access.py` 바이너리 라우트 예외 `if "/assets/" in path or path.endswith("/poster")` | **예외 확대** | 타당: 포스터는 JSON 모델이 없는 바이너리 라우트. 접미사 하나만 추가했고 헤더·내용은 포스터 테스트(§1.2)가 검증 |
| 6 | `test_fix_regressions.py` xfail(동형 문자) → 통과 테스트, 키릴·그리스 3종 + 정상 이름 보호 테스트 추가 | 강화 | xfail 해제의 근거(§5.2)를 독립 확인. 단 §5.2 F-1 의 대문자 동형은 아직 못 막음 |
| 7 | `test_phase3_authz.py` IDOR: pu 를 ref 로 열기 + 원본 ID 는 소유자도 404 | 강화 | |
| 8 | `test_phase3_mutations_and_modes.py` xfail(속도 제한 없음) → 통과, 429·Retry-After·타 플레이어 무영향·창 이동·한도 공유·멱등 재전송 비소모 테스트 | 강화 | 이전 xfail 이 `requestId` 없이 POST 해 항상 422 였다는 설명을 독립 확인(요청 형식 오류는 제한기 앞에서 걸림). 새 테스트는 새 requestId |
| 9 | `test_phase3_races_and_findings.py` pu 원본 ID 가 "소유자에게는 보임" → "누구에게도 안 보이고 소유자만 ref" | 강화 | |

약화로 볼 변경 없음. 비-leak 테스트에서 삭제된 단언: pu 원본 ID 접근(→ ref), 일시정지 복구 정책 5건(→ DESIGN §25.2 정책 변경에 맞춘 새 단언; 정책 자체는 §5.3 에서 독립 평가). 전체 leak 스위트 결과는 §8.

## 7. 발견 결함 요약

| ID | 심각도 | 내용 | 재현 | 권고 |
|---|---|---|---|---|
| F-1 | Low | 대문자 모양 키릴·그리스 동형 문자 닉네임이 접기를 통과 | 방에 `Bob` 이 있을 때 `Воb` 입장 201 | 소문자 접기 전에 대문자 유사 문자 접기. 테스트: `test_finding_capital_only_cyrillic_greek_lookalikes_not_folded` (strict xfail) |
| I-1 | Info | `/assets/…%0a` 가 개행 없는 경로와 같은 자산으로 해석(정규식 `$`) | `GET …/assets/victim%0a` → 200 | `\Z`/프록시에서 개행 거부. ACL 영향 없음 |
| I-2 | Info | CSP·`frame-ancestors`·`Referrer-Policy` 헤더가 앱·`index.html`·배포 문서 어디에도 없음. 토큰이 `localStorage` 에 있어 XSS 가 생기면 노출됨(현재 XSS 싱크는 없음) | `grep` | 프록시에서 `Content-Security-Policy: default-src 'self'; img-src 'self' blob: data:`, `frame-ancestors 'none'`, `Referrer-Policy: no-referrer` 를 DEPLOYMENT_NOTES 에 추가 |
| I-3 | Info | 게임 쓰기 제한의 확인-기록이 비원자적(이론상 동시 요청이 한도를 소폭 초과). 24 동시 요청 실측은 정확히 한도(8) | `test_rate_limit_parallel_overshoot_is_bounded` | 낮음: 락 또는 `check_and_record` 한 호출로 합치기 |
| I-4 | Info | 서버 재시작마다 일시정지 상한이 다시 시작됨(설계 §25.2). 플레이어는 재시작을 유발할 수 없음 | 5.3 | 현행 유지. 재시작 횟수를 운영 로그로 확인 |

## 8. 새 테스트와 실행 결과

| 파일 | 개수 | 결과 |
|---|---|---|
| `backend/tests/leak/rs_support.py` | (지원 모듈: 독립 uvicorn 기동·클라이언트) | – |
| `backend/tests/leak/test_phase4_asset_matrix.py` | 3 (행렬 16단계, 로그, ABORTED) | 통과 |
| `backend/tests/leak/test_phase4_attacks.py` | 19 | 18 통과 + 1 strict xfail(F-1) |
| `frontend/src/screens/Started.security.test.tsx` | 15 | 통과 |
| `frontend/src/source.security.test.tsx` | 14 | 통과 |

실행: `cd backend; .venv\Scripts\python.exe -m pytest tests/leak -p no:warnings`→ **tests/leak 전체 223 통과, 1 xfailed(F-1), 실패 0 (11분 50초)**, `cd frontend; npm run test`(17 파일 178 테스트 통과), `npx tsc -p tsconfig.app.json --noEmit` 오류 없음, `oxlint` 경고 없음.

## 9. 미검증·한계
- 브라우저에서의 실제 렌더·IntersectionObserver 동작(QA 가 8000/5173 과 브라우저를 사용 중이라 열지 않음). DOM 테스트는 jsdom + 모킹이다.
- 운영 프록시(HTTPS, CSP, XFF 덧붙임)와 실제 도메인 환경. `TRUSTED_PROXY=1` 경로의 XFF 위조는 기존 leak 테스트(`test_meta_and_ws_limits` 등)에 의존했고 이번에 다시 측정하지 않았다(실서버는 `--no-proxy-headers`, `TRUSTED_PROXY` 기본 0 에서 위조 헤더가 무시됨만 확인).
- EP.00 시나리오 자체의 이미지 접근 행렬(금지 범위). 같은 코드 경로를 합성 시나리오로 측정했다.
- 6인 방 전체 이미지 접근 행렬은 5인판으로만 측정했다(4·5·6인은 §2 의 스캔으로 ref/ID 비노출만 확인). 인원별 변형 JSON 에서 이미지 증거 구성이 다르면 행렬 기대값(`EV_IMAGE`)을 확장해야 한다.
- 장시간(분 단위) 슬라이딩 윈도 회복은 단위 테스트(`leak/test_phase3_mutations_and_modes.py`)에 의존.
