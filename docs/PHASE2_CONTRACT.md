# Phase 2 API · 데이터 경계 계약

Phase 2(멀티플레이 핵심)의 **모든 에이전트가 따르는 단일 계약**입니다. 시나리오 규격(schemaVersion 1)은 확정된 데이터 계약이며 **변경 금지**입니다 (`models.py`, `docs/*.schema.json`, `SCENARIO_GUIDE.md`, EP.00 파일 수정 금지).
Phase 3(라운드 진행·타이머 루프·조사·증거 공개·투표·결과)는 구현하지 않습니다. Phase 2 는 **게임 시작(역할 배정) 직후 round 0 상태까지**이며, 시작 후 라운드는 자동으로 넘어가지 않습니다.
Docker 는 사용하지 않습니다 (DESIGN §18).

## 1. 파일 소유권 (동시에 같은 파일을 수정하지 않는다)

| 담당 | 소유 파일/폴더 |
|---|---|
| Backend-A (코어) | `backend/app/main.py`, `backend/app/settings.py`, `backend/app/auth.py`, `backend/app/db/connection.py`(필요 시), `backend/app/services/**`, `backend/app/views/**`, `backend/app/api/**` (ws.py 제외), `backend/tests/api/**` |
| Backend-B (보안 모듈) | `backend/app/security/**` (`recovery.py`, `idempotency.py`, `throttle.py`), `backend/tests/security_lib/**` |
| Realtime | `backend/app/realtime/**`, `backend/app/api/ws.py`, `backend/tests/realtime/**` |
| Frontend | `frontend/**` 전체 |
| CI/위생 | `tools/**`, `.github/**`, `backend/tests/test_repo_hygiene.py`, `backend/scenarios/PUBLIC_MANIFEST*`, `docs/HYGIENE.md` |
| QA | `backend/tests/integration/**` |
| Security | `backend/tests/leak/**` |
| Lead | `docs/**`(계약·설계), `backend/app/db/schema.sql`, `backend/pyproject.toml`, 통합 |

다른 담당의 파일이 계약과 맞지 않으면 직접 고치지 말고 보고서에 적는다.

## 2. 설정 (환경변수, `app/settings.py`)

| 이름 | 기본 | 설명 |
|---|---|---|
| `PUBLIC_BASE_URL` | `http://localhost:5173` | QR·초대 링크의 기준 주소. 하드코딩 금지 |
| `DB_PATH` | `backend/data/crimefile.db` | SQLite 파일 (`:memory:` 허용, 테스트용) |
| `SERVER_SECRET` | (필수) | 복구 코드 HMAC·토큰 파생 키. 없으면 기동 실패. 단 `CRIMEFILE_DEV=1` 이면 프로세스마다 임시 키 생성 + 경고 |
| `SCENARIO_DIR` | (Phase 1 규칙) | 시나리오 폴더 |
| `TRUSTED_PROXY` | `0` | `1` 일 때만 `X-Forwarded-For` **가장 오른쪽 값**(신뢰하는 프록시 1단이 덧붙인 값)을 클라이언트 IP 로 사용. 프록시가 2단 이상(CDN+Caddy 등)이면 모든 사용자가 한 IP 로 묶이므로 단일 프록시 가정이다 (Phase 2 검증에서 첫 값 → 오른쪽 값으로 변경) |
| `HOST_GRACE_SEC` | `60` | 방장 접속 끊김 후 자동 이양까지 (로비에서만) |
| `CORS_ORIGINS` | `PUBLIC_BASE_URL` | 허용 origin (개발 시 Vite 주소) |

테스트는 `create_app(settings)` 팩토리로 설정을 주입한다 (환경변수에 의존하지 않음). 시계는 `Clock` 주입(`now_ms()`)으로 테스트 가능해야 한다.

## 3. 식별자·토큰

- 방 코드: 6자, 알파벳 `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (혼동 문자 제외), `secrets` 로 생성, 충돌 시 재시도.
- 플레이어 토큰: `"<player_id>.<secret>"`. `secret` 은 256비트 랜덤(urlsafe). DB 에는 `token_hash = sha256(secret)` 만 저장. 요청은 `Authorization: Bearer <token>` (REST) 또는 WS 첫 메시지.
- **방 격리**: 모든 방 하위 REST 는 경로의 `{code}` 방에 속한 플레이어 토큰만 통과. 다른 방 토큰은 401/404 와 구분 불가한 동일 응답.
- 방 생성/입장 시 토큰은 `HMAC(SERVER_SECRET, "tok|"+requestId+"|"+playerId)` 로 **파생**한다. 그래서 같은 `requestId` 로 재전송하면 토큰을 저장하지 않고도 같은 토큰을 다시 돌려줄 수 있다. 복구로 바뀐 토큰은 무작위 새 토큰이다.
- 개인 복구 코드: `XXXX-XXXX`, 알파벳 31자(0 O 1 I L 제외) 8자리 ≈ 39.7비트 (Lead 결정: 혼동 문자 제외를 유지하고 32번째 문자를 추가하지 않음), 입력 시 대소문자·하이픈·공백 정규화. DB 에는 `HMAC-SHA256(SERVER_SECRET, room_id|player_id|정규화코드)` 만 저장, 유효 6시간, **1회용**. 방장·타인은 열람/발급 불가, 본인 토큰으로만 발급.

## 4. REST (`/api`, JSON). 오류 형식: `{"error": {"code": "<snake_case>", "message": "<한국어>"}}`

| 메서드 경로 | 인증 | 설명 |
|---|---|---|
| `GET /api/health` | - | `{ok:true}` |
| `GET /api/config` | - | `{publicBaseUrl}` (고정 서비스 QR 용) |
| `GET /api/scenarios` | - | 시나리오 목록 (`ScenarioSummaryDTO`: id, episode, title, publicSynopsis, genres, difficulty, estimatedMinutes, supportedPlayers, props, rules). **정답·역할·증거·tags 금지** |
| `POST /api/rooms` | - | `{requestId, scenarioId, players(4/5/6), nickname}` → 201 `{roomCode, playerId, token, seatNo, joinUrl}`. 방장이 첫 참가자 |
| `GET /api/rooms/{code}/preview` | - | `{status, scenarioTitle, targetPlayers, joined}` (닉네임 목록 없음) |
| `POST /api/rooms/{code}/join` | - | `{requestId, nickname}` → 201 `{playerId, token, seatNo}`. 정원 초과 `room_full`, 시작됨 `room_started`, 닉네임 중복 `nickname_taken` (409) |
| `GET /api/rooms/{code}/state` | 토큰 | 본인 기준 `StateDTO` (WS 와 동일 빌더) |
| `POST /api/rooms/{code}/ready` | 토큰 | `{requestId, ready}` — 로비에서만 |
| `POST /api/rooms/{code}/start` | 방장 | `{requestId}` — 정원 충족 + 전원 준비 + 로비일 때만. 역할 배정(`assign_roles`), `machine.start` |
| `POST /api/rooms/{code}/leave` | 토큰 | `{requestId}` — 로비: 좌석 해제(방장이면 이양 후 해제, 마지막 사람이면 방 폐쇄). 시작 후: 기록만 하고 좌석 유지(재접속 가능) |
| `POST /api/rooms/{code}/transfer-host` | 방장 | `{requestId, toPlayerId}` |
| `GET /api/rooms/{code}/me/role` | 토큰 | 시작 후에만. `RoleCardDTO` (본인 역할만) |
| `POST /api/rooms/{code}/me/recovery-code` | 토큰 | `{requestId}` → `{recoveryCode, expiresAt}` (평문은 이 응답에서만 1회 반환) |
| `POST /api/rooms/{code}/recover` | - | `{seatNo, recoveryCode}` → `{playerId, token}`; 성공 시 이전 토큰 무효·WS 종료·복구 코드 폐기. 실패는 모두 동일한 `invalid_recovery` (좌석 존재 여부 비노출). 제한 초과 429 `Retry-After` |
| `GET /api/rooms/{code}/evidence/{evidenceId}/image` | 토큰 | 비공개 증거 이미지. 그 플레이어가 조사했거나 공용 증거함에 공개된 증거만, 아니면 404. `content.asset` 경로는 어떤 JSON 에도 노출하지 않음. `Content-Type` 은 확장자 허용 목록(png/jpg/webp), `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store` |

상태를 바꾸는 POST 는 모두 `requestId`(UUID 형식, 필수)를 받는다.

## 5. 멱등성 규약 (`security/idempotency.py`)

- 범위(scope): 방 생성 `'new'`, 입장 `'room:<room_id>'`, 그 외 `player_id`. 키 = (scope, requestId).
- `fingerprint = sha256(메서드 + 경로 + 정규화(JSON 키 정렬)한 본문, requestId 제외)`. DB 에는 fingerprint·상태 코드만 저장하고 **요청·응답 본문은 저장하지 않는다**.
- 처리: 행동과 멱등성 기록을 **같은 트랜잭션(`BEGIN IMMEDIATE`)** 에서 수행. 성공한 요청만 기록한다.
  - 처음 보는 키 → 실행 후 기록.
  - 같은 키 + **같은 fingerprint** (재시도) → **행동을 다시 실행하지 않는다.** 현재 상태를 돌려준다: 일반 POST 는 `200 {"duplicate": true, "state": <호출자 기준 StateDTO>}`. 방 생성/입장은 파생 토큰으로 같은 `{roomCode?, playerId, token, seatNo}` 를 다시 반환 (201 이 아니라 200 + `"duplicate": true`).
  - 같은 키 + **다른 fingerprint** → `409 idempotency_key_reuse`, 아무것도 실행하지 않는다.
  - 실패한 요청(4xx)은 기록하지 않는다 (상태를 바꾸지 않았으므로 재시도해도 안전).
- 동시에 같은 키가 두 번 들어와도 정확히 한 번만 실행된다 (SQLite 쓰기 직렬화 + PK).
- 오래된 행은 24시간 후 삭제(요청 처리 중 기회적으로 정리).

## 6. 복구 보안 규약 (`security/recovery.py`, `security/throttle.py`)

- 실패 횟수로 **좌석/방 전체를 잠그지 않는다** (방 코드만 아는 사람이 남의 복구를 막는 것을 방지). 대신 인메모리 스로틀:
  - 키 `(room, seat, ip)`: 연속 실패 5회부터 지수 백오프(30s → 최대 10분). 성공하면 초기화.
  - 키 `ip` 전체: 10분당 실패 30회 초과 시 해당 IP 차단(429).
  - 다른 IP 의 정상 사용자는 영향받지 않는다.
- 비교는 `hmac.compare_digest`. 복구 코드 40비트 + 위 제한으로 분산 대입도 비현실적.
- `redeem` 성공: (한 트랜잭션) 새 무작위 토큰의 해시 저장, `token_version += 1`, 복구 코드 해시·만료 폐기(재사용 불가), 알림 `notifier.revoke(player_id)` 로 기존 WS 종료(코드 4001). 방장이 복구 코드 사용자라도 권한은 그대로 본인 좌석.
- 스로틀 상태는 프로세스 메모리(재시작 시 초기화). 단일 프로세스 서버를 전제로 한다 (문서화).

## 7. 데이터 경계 (스포일러 방지) — `app/views/` 만이 클라이언트 응답의 출처

- 응답은 **전용 DTO(pydantic, `extra="forbid"`, 필드 명시)** 만 사용한다. `ResolvedVariant`, `Role`, `Solution`, `Evidence` 등 시나리오 모델을 직접 반환하거나 `model_dump()` 로 응답에 싣는 것을 금지한다. FastAPI 의 모든 라우트는 `response_model` 을 DTO 로 지정한다.
- `views` 의 각 빌더는 `(conn/상태, 시나리오, viewer_player_id)` 를 받아 **viewer 기준**으로 만든다. 방장도 viewer 일 뿐 특권 필드가 없다 (방장 전용 정보 = `isHost`, `canStart` 뿐).
- `StateDTO` (REST·WS 공통):
  `{version, serverTime, room:{code, status, scenarioId, scenarioTitle, targetPlayers, joinUrl?}, you:{playerId, seatNo, nickname, isHost, ready, characterId?}, players:[{playerId, seatNo, nickname, isHost, ready, connected, characterId?(공개 정보 노출 규칙: 시작 후에만, 이름·직업·공개 소개 포함)}], phase?:{roundIndex, roundId, type, title, mcText, durationSec, endsAt}, canStart?}`
  - 시작 전에는 `characterId`/역할 관련 필드가 일절 없다. 시작 후 `players[]` 에 공개 정보(`publicName`, `job`, `age`, `publicBio`, 공개 관계)만 노출, 누가 범인인지·타인의 역할 정보는 없다.
  - `phase.mcText` 는 공통 안내문이라 공개. `tags`, `pointsTo`, `solution`, `hash`, `isCulprit`, `culpritBrief`(본인 역할 카드 제외)는 StateDTO 어디에도 없다.
- `RoleCardDTO` (본인만): `{character:{id,name,age,job,persona,publicBio}, relationToVictim, relations(본인에게 보이는 전체), whereabouts, knownFacts, secrets, goal, actingNotes, culpritBrief?(범인에게만 키가 존재), privateUpdates:[visible 한 것만: id,title,body]}`. **`isCulprit` 키는 없다.** 범인은 `culpritBrief` 존재로 알고, 비범인 응답에는 키 자체가 없다. privateUpdates 는 `rules.visible_private_updates` 로 현재 라운드 기준 필터.
- 모든 REST 와 WS 메시지는 같은 `views` 빌더를 거쳐 같은 권한 정책을 갖는다.
- DB·로그·이벤트에는 비공개 본문을 쓰지 않는다 (`events.meta_json` 에는 ID 만). 서버 로그에 토큰·복구 코드·요청 본문을 남기지 않는다.
- 시나리오 선택: `ctx.catalog` 에서 `scenario_id` 로 `ResolvedVariant` 를 얻고, 방은 `(scenario_id, variant, scenario_hash)` 로 고정. 시작 시점 해시와 다르면 `SCENARIO_CHANGED` 로 시작 거부. 서버 재시작 후 해시가 없으면 방을 ABORTED (Phase 1 정책).

## 8. 실시간 (`/api/rooms/{code}/ws`)

- 서버 → 클라이언트 push 전용. 클라이언트는 연결 후 5초 안에 `{"type":"auth","token":"..."}` 를 보내야 한다 (아니면 4401 종료). 성공 시 즉시 `{"type":"state","payload":<StateDTO>}`.
- 상태가 바뀔 때마다 방의 연결된 각 플레이어에게 **그 플레이어 기준** `state` 를 보낸다 (브로드캐스트 본문을 공유하지 않는다). `version` 이 같거나 낮은 메시지는 클라이언트가 무시.
- 서버 `{"type":"ping"}` 25초마다, 클라이언트 `{"type":"pong"}`. 무응답 60초면 종료.
- 접속 상태: 연결/해제 시 `players[].connected` 갱신 후 방 전체에 push (`version` 증가 없이 `connected` 만 바뀌어도 push, 클라이언트는 서버가 보낸 최신을 우선).
- 토큰 교체(복구)·좌석 해제 시 해당 플레이어 소켓을 4001 로 종료.
- 방장 자동 이양: 로비에서 방장 소켓이 `HOST_GRACE_SEC` 이상 끊겨 있으면 접속 중이며 가장 먼저 입장한 사람에게 이양 (`services.rooms.auto_transfer_host(conn, room_id, now_ms)` 를 `now` 인자로 테스트 가능).
- 폴링 폴백: `GET /state` (같은 `StateDTO`). 프런트는 WS 실패 시 3초 간격 폴링, WS 가 복구되면 폴링 중단. 재연결은 지수 백오프(1s→10s) + 화면 복귀(visibilitychange)·네트워크 복귀(online) 시 즉시 재시도.
- 알림 인터페이스: `ctx.notifier.notify(room_id)`, `ctx.notifier.revoke(player_id)` (스레드 안전, 동기 함수). Backend 는 `NullNotifier` 기본값, Realtime 이 `install_realtime(app)` 으로 실제 Hub 를 `ctx.notifier` 에 설치한다. 동기 라우트는 DB 커밋 **후** `notify` 를 호출한다.

## 9. 서비스 계층 계약 (Backend-A 가 제공, Realtime·QA·Security 가 사용)

```
app/main.py            create_app(settings: Settings | None = None) -> FastAPI   # app.state.ctx: AppContext
app/settings.py        Settings(public_base_url, db_path, server_secret, scenario_roots, trusted_proxy, host_grace_sec, cors_origins, clock)
app/context.py         AppContext: settings, catalog, notifier, clock, throttle, connect() -> sqlite3.Connection
app/auth.py            authenticate(conn, room_code, token) -> AuthedPlayer | None     # AuthedPlayer(player_id, room_id, seat_no, token_version)
app/views/state.py     build_state(conn, ctx, room_id, player_id, *, connected: set[str]) -> StateDTO
app/views/role.py      build_role_card(conn, ctx, room_id, player_id) -> RoleCardDTO
app/services/rooms.py  create_room / join_room / set_ready / start_game / leave / transfer_host / auto_transfer_host (모두 conn, ctx 를 받고 트랜잭션 안에서 실행, version+1)
```
`connected` 집합은 Realtime Hub 가 `ctx.presence(room_id) -> set[str]` 로 제공한다 (Backend 기본값: 빈 집합).

## 10. 테스트 공통 규칙

- 센티널: 테스트용 시나리오 복사본(tmp)에 고유 문자열(`SENTINEL_<필드>_<n>`)을 `secrets`, `knownFacts`, `culpritBrief`, `privateUpdates.body`, `solution.*`, `tags.pointsTo`, 증거 본문에 심고, 모든 REST 응답·WS 메시지를 모든 플레이어(방장 포함) 관점에서 직렬화해 타인/정답 센티널이 없는지 검사한다. EP.00 원본 파일은 수정하지 않는다.
- 4·5·6인 모두 시나리오 EP.00 으로 테스트한다. 본편 시나리오는 사용하지 않는다.
- 실행하지 않은 테스트를 통과했다고 보고하지 않는다. 검증 기준을 완화해 통과시키지 않는다.

## 11. 보안 모듈 시그니처 (Backend-B 가 구현, Backend-A 가 사용 — 이름·시그니처 변경 금지)

```python
# app/security/tokens.py
def new_token(player_id: str) -> tuple[str, str]            # (token "<pid>.<secret>", token_hash)
def derive_token(server_secret: bytes, request_id: str, player_id: str) -> tuple[str, str]   # 결정적, (token, token_hash)
def parse_token(token: str) -> tuple[str, str] | None       # (player_id, secret) 형식 불량이면 None
def hash_secret(secret: str) -> str                         # sha256 hex
def verify(secret: str, stored_hash: str) -> bool           # 상수 시간 비교

# app/security/idempotency.py
class IdempotencyConflict(Exception): ...
def fingerprint(method: str, path: str, body: dict | None) -> str   # requestId 키는 body 에서 제외
def check(conn, scope: str, request_id: str, fp: str) -> Literal["new", "duplicate"]   # 같은 키·다른 fp → IdempotencyConflict. 호출자의 쓰기 트랜잭션 안에서 호출
def record(conn, scope: str, request_id: str, fp: str, status_code: int, now_ms: int) -> None
def purge(conn, now_ms: int, max_age_ms: int = 86_400_000) -> int

# app/security/recovery.py
ALPHABET: str                                              # 32자, 혼동 문자(0 O 1 I L 등) 제외
def generate_code() -> str                                  # 'XXXX-XXXX'
def normalize(code: str) -> str | None                      # 대소문자·하이픈·공백 정규화, 형식 불량이면 None
def hash_code(secret: bytes, room_id: str, player_id: str, code: str) -> str
def issue(conn, secret: bytes, room_id: str, player_id: str, now_ms: int) -> tuple[str, int]   # (평문 1회, expires_at_ms). 이전 코드는 폐기
@dataclass(frozen=True) class Redeemed: player_id: str; token: str
def redeem(conn, secret: bytes, room_id: str, seat_no: int, code: str, now_ms: int) -> Redeemed | None
    # 성공: 새 무작위 토큰 해시 저장 + token_version+1 + 복구 코드 폐기(1회용). 실패(좌석·코드 없음/불일치/만료/형식불량)는 전부 None, 상태 변경 없음. 호출자의 쓰기 트랜잭션 안에서 호출

# app/security/throttle.py   (인메모리, clock 은 ms 를 돌려주는 callable 주입)
class Throttle:
    def __init__(self, clock: Callable[[], int]) -> None
    def check_recover(self, room_id: str, seat_no: int, ip: str) -> int      # 0 = 허용, 아니면 Retry-After 초
    def record_recover_failure(self, room_id: str, seat_no: int, ip: str) -> None
    def record_recover_success(self, room_id: str, seat_no: int, ip: str) -> None
    def check_lookup(self, ip: str) -> int                                   # 존재하지 않는 방 코드 추측 제한 (10분당 30회 실패 → 차단)
    def record_lookup_miss(self, ip: str) -> None
```

## 12. 이미지 자산 접근 (DESIGN §19 의 Phase 2 최소 준비)
- `assets/**` 는 정적 서빙하지 않는다. 이미지는 인증된 API 로만 제공한다.
- DTO 에는 공개 전 자산의 경로·파일명·메타데이터(크기·mime 등)를 넣지 않는다.
- 접근 판정은 단일 함수 `services/asset_access.can_view_asset(conn, ctx, viewer_player_id, room_id, asset_ref) -> bool` 하나로 한다. Phase 2 는 증거 이미지("조사했거나 공용 증거함에 공개됨")만 허용하고 나머지는 False. Phase 3/4 가 규칙을 확장한다. 스키마 변경 없음.
