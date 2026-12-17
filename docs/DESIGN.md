# CRIME FILE — MVP 설계 문서

> 당신들 중 범인이 있다
> 상태: **v2 — 아키텍처·기술 스택 승인됨. 승인 시 요청한 보완 사항을 §15에 반영했고, Phase 1을 진행한다.**
> §15와 본문이 충돌하면 **§15가 우선**한다.
> 작성일: 2026-12-06

---

## 0. 현재 상태 확인

| 항목 | 확인 결과 |
|---|---|
| 저장소 | `Seungdeuk/Crime-File` — **비어 있음** (커밋 0개, 파일 없음). 덮어쓸 기존 파일 없음 |
| 로컬 작업 폴더 | `CrimeFile/` 에 clone 완료 (브랜치 `main`, 커밋 없음) |
| Node | v26.13.1 / npm 11.20.0 — 매우 최신 버전. Vite·React 툴체인과의 호환은 **Phase 1 스캐폴딩 때 실제로 확인**한다 (지금은 미검증) |
| Python | 3.12.10 / pip 25.0.1 — FastAPI·Pydantic v2 사용 가능 |
| Git | 2.56.1 |
| **Docker** | **설치되어 있지 않음.** `docker-compose.yml`은 작성하되, 이 PC에서는 실행 검증을 할 수 없다 (로컬 개발은 uvicorn + vite 직접 실행) |
| gh CLI | 설치되어 있지 않음 (PR 생성 등은 별도 수단 필요) |

기술 스택은 요구사항의 권장안(React+TS+Vite / FastAPI / SQLite / WebSocket / Docker Compose)을 **그대로 채택**한다. 저장소가 비어 있어 기존 환경과 충돌하는 부분이 없고, 바꿀 근거도 없다.

참고: 이전 세션에서 만든 단일 파일 Node 프로토타입(메모리 보관 방, 폴링)은 이 저장소에 포함하지 않는다. 거기서 얻은 교훈(서버에서 플레이어별 화면 데이터를 만들어 보낸다, 모바일에서 연결이 자주 끊긴다)만 이 설계에 반영했다.

---

## 1. 요구사항 분석: 모호한 점과 제안 결정

구현 전에 정해야 하는 항목이다. 각 항목에 **권장안**을 붙였다. 별도 의견이 없으면 권장안으로 진행한다.

### D1. "인원별 Variant"와 작성 비용
- 요구사항은 Variant(4/5/6인)마다 역할·증거·관계·정답이 다를 수 있고, "무작위 제외 방식 금지"라고 한다.
- 모든 것을 3벌 따로 쓰면 작성 비용이 3배다.
- **권장안**: 공통 정의(캐릭터·장소·증거 풀)를 두고, Variant가 *어떤 캐릭터가 출연하는지(cast)*, *어떤 증거를 쓰는지*, *어느 필드를 덮어쓰는지(patch)*, *정답(solution)*을 **명시적으로** 선언한다. 로더가 병합해 **해석 완료된 Variant**를 만들고, 엔진은 이것만 본다. 즉 "무작위 제외"는 불가능하고(출연자는 항상 명시), 중복 작성은 줄어든다. 정답(`solution`)은 Variant마다 반드시 따로 쓴다.

### D2. 인원 확정 방식
- 방 생성 시 N(4/5/6)을 고르고, "설정 인원이 모두 입장 + 준비 완료"여야 시작 가능하다.
- **권장안**: Variant가 인원 수에 묶여 있으므로 **정확히 N명**이어야 시작한다. 로비에서 방장이 N을 바꿀 수 있되, 현재 접속 인원 이하로는 못 줄이고 이미 준비한 사람의 준비 상태는 해제한다.

### D3. 투표 결과 공개 범위
- 요구사항은 "용의자별 득표수"만 명시한다.
- **권장안**: 득표수와 함께 **누가 누구에게 투표했는지(+추리 근거)**도 공개한다. 토론 복기가 재미의 핵심이기 때문이다. 원하지 않으면 시나리오 규칙 옵션 `revealVoters: false`로 끈다.

### D4. 동률·재투표 규칙 구체화
요구사항의 "재토론 및 재투표", "재투표에서도 동률이면 범인 승리"를 다음처럼 확정한다.
1. 1차 투표 마감 시 **최다 득표자가 2명 이상**이면 동률(표를 한 장도 못 받은 경우 포함, 전원 기권도 동률로 취급).
2. 동률이면 `revote_discussion`(기본 90초) → `revote`(기본 60초)를 **한 번만** 진행한다. 투표 후보는 **동률 후보로 한정**한다.
3. 자기 자신에게 투표 불가는 재투표에도 적용한다 (동률 후보 2명이면 각자 상대에게만 투표할 수 있다).
4. 재투표 결과가 다시 동률이면 **범인 승리**.
5. 시간 안에 제출하지 않은 사람은 **기권**(득표에 반영되지 않음).
6. 범인이 최다 득표자(단독)이면 용의자 팀 승리, 다른 사람이 단독 최다이면 범인 승리.

> ⚠️ 위험: **4인 게임**은 자기 자신 제외 후보가 3명뿐이라 표가 갈려 동률이 매우 잦다. 4인 판이 대부분 재투표로 흘러갈 수 있으니 4인 플레이 테스트에서 체감을 확인하고, 필요하면 `revoteCount`·타이머를 시나리오 옵션으로 조정할 수 있게 열어 둔다.

### D5. 방장 권한과 방장 이탈
- 방장 권한은 **일시정지/재개, 대기실에서의 인원·시나리오 설정, 강퇴(대기실 한정)** 뿐이다. 정보 열람 권한은 없고, **복구 코드를 보거나 발급할 수도 없다** (§15.4).
- 방장이 끊긴 채 일정 시간(기본 60초)이 지나면 **먼저 입장한 접속 중인 참가자에게 방장 권한을 자동 이양**한다. (요구사항의 "방 생성자 연결 끊김" 테스트 대응)

### D6. 재접속과 신원 (계정 없음)
- 참가자 신원은 입장 시 발급되는 **불투명 토큰**(브라우저 localStorage 저장)이다. 새로고침/네트워크 복구/탭 재오픈은 토큰으로 복구된다.
- 토큰을 잃은 경우(시크릿 모드, 기기 변경)의 복구는 **본인에게만 보이는 개인 복구 코드**로 한다. (방장이 발급하는 방식은 다른 참가자의 역할을 탈취할 수 있어 폐기했다. §15.4)

### D7. 증거 조사 모델
- "장소 선택 → 증거 표시"와 "조사 횟수 제한"을 모두 만족하도록:
  - 장소를 열면 해당 장소의 현재 조사 가능한 증거가 **봉인된 카드(제목/짧은 힌트만)**로 보인다.
  - 카드를 열면 **횟수가 1 차감**되고 내용이 개인 증거함에 저장된다. 이미 열어 본 증거를 다시 보는 것은 무료다.
  - 같은 증거를 여러 사람이 열 수 있다 (각자 따로 소모).
- 서버는 라운드·장소 조건을 충족하지 않는 증거는 **제목조차 보내지 않는다.**

### D8. 필수 증거 자동 공개
- `mandatory: true`인 증거는 지정 라운드가 끝나는 시점에 아직 공용 증거함에 없다면 **자동 공개**한다. 공용 증거함에는 "자동 공개됨"으로 표시한다. 개인 증거함에는 넣지 않는다.

### D9. 라운드 전환
- 라운드는 **타이머 만료** 또는 **전원이 "완료"를 누르면** 즉시 다음으로 넘어간다 (`advance.mode` 로 라운드별 설정). 방장이 임의로 건너뛰는 기능은 두지 않는다 (일시정지만 가능). 연결이 끊긴 참가자 처리, 필수 증거 보장, 시간 연장은 §15.3 참고.
- 일시정지 중에는 타이머가 멈추고, 증거 조사·투표 등 모든 행동이 막힌다.

### D10. 사건 진상 공개 방식
- 결과 공개 1~4단계(득표수 → 최다 득표자 → 실제 범인 → 승리 팀)는 **서버가 단계를 진행하며 동기화**한다 (각 5초 내외, 시나리오에서 조정).
- 4단계 이후에는 범인이 공개되어 더 이상 숨길 이유가 없으므로 **진상 전체(5~9단계 내용)를 한 번에 내려보내고** 클라이언트가 스크롤형 이야기로 보여준다.

### D11. 이미지 자산
- 대표 포스터, 장소 이미지, 캐릭터 초상화는 공개 자산이다 (목록/브리핑에서 사용).
- **증거 이미지와 비공개 이미지는 정적 파일로 공개하지 않는다.** 인증된 API(`/api/rooms/{id}/assets/{assetId}`)가 권한을 검사한 뒤 내려준다. `assetId`는 추측 불가능한 값이다.

### D12. 통신 구조
- WebSocket은 **서버 → 클라이언트 푸시 전용**(+ 연결 인증, ping)이다. 사용자의 모든 행동(조사, 공개, 투표 등)은 **REST + 멱등 키(`requestId`)**로 보낸다.
- 이유: 모바일에서 소켓이 자주 끊기므로, 끊김 중에도 재시도 가능한 REST가 안전하다. 중복 요청 방지 처리도 단순해진다.
- 소켓이 불가능한 환경을 위해 **3초 간격 폴링 폴백**을 클라이언트에 둔다.
- 서버가 보내는 메시지는 "플레이어별로 가공된 **전체 화면 스냅샷**"이다 (diff 아님). 재접속 시 복구가 자동으로 해결된다.

### D13. 서버 규모
- MVP는 **단일 프로세스, 단일 uvicorn 워커**로 한정한다 (WebSocket 연결 레지스트리가 메모리에 있고 SQLite 쓰기 경합을 피하기 위함). 방 상태의 진실은 항상 SQLite에 있어 서버 재시작 후에도 복구된다.

### 그 외 확인한 사항 (결정 불필요)
- "범인만 거짓말 가능"은 **사회적 규칙**이다. 서버가 강제할 수 없고, 게임 규칙 화면에 명시한다.
- "개인 목표"는 MVP에서 표시만 하고 점수에는 반영하지 않는다. 데이터 필드만 확장 가능하게 둔다.
- 증거 유형 중 음성/영상 파일은 MVP 제외. 스키마에는 `type` 값만 예약한다.
- 실제 공간 QR 카드 증거(확장)는 `evidence.qrToken`을 나중에 추가하면 되는 구조로 둔다.

---

## 2. 기술적 위험 요소

| # | 위험 | 영향 | 대응 |
|---|---|---|---|
| R1 | **휴대폰 화면이 꺼지면 WebSocket이 끊김** (iOS Safari는 특히 심함). 토론 시간에 폰을 내려놓는 게 일반적 | 재접속·상태 불일치 | 자동 재연결 + 연결 직후 전체 스냅샷 수신, 폴링 폴백, Screen Wake Lock API(지원 시) 사용, 끊김 상태 UI 표시 |
| R2 | **QR로 접속하려면 폰이 서버에 닿아야 함** (같은 와이파이, 방화벽, AP 격리, 외부 호스팅) | 아예 접속 불가 | `PUBLIC_BASE_URL` 환경변수로 QR/링크 기준 주소를 명시, 미설정 시 서버가 LAN IP를 추정해 표시. 로컬 방화벽/AP 격리 안내를 README에 포함 |
| R3 | **스포일러 누출 경로가 많음** (API 응답, WS 메시지, 정적 파일, 번들, 로그, 에러 메시지, OpenAPI 문서) | 게임 파괴 | 화면 데이터를 만드는 **단일 직렬화 계층**(§6)만 클라이언트로 나가는 데이터를 만든다. 센티널 문자열 기반 누출 테스트를 자동화하고 CI에서 번들도 검사 |
| R4 | 인원별 Variant 3벌의 **작성·검증 부담** | 시나리오 품질 저하 | 병합 방식(D1) + 린트(결정적 증거 존재, 증거 수 대비 조사 횟수 등) + `validate` CLI |
| R5 | SQLite 동시 쓰기, 중복 요청, 중복 라운드 전환 | 데이터 꼬임 | 방 단위 asyncio Lock + 트랜잭션 + 유니크 제약 + 상태 전환 CAS(`phase_seq`) + 멱등 키 (§7) |
| R6 | 타이머 어긋남 / 서버 재시작 | 진행 불일치 | 서버 기준 **절대 종료 시각** 저장, 지연 평가 + 1초 틱 병행, 재시작 시 DB에서 복구 |
| R7 | 4인 판의 동률 빈도 (D4) | 게임 템포 | 플레이 테스트로 검증, 옵션화 |
| R8 | **Docker가 이 PC에 없음** | compose 검증 불가 | compose/Dockerfile은 작성하되 "미검증"을 문서에 명시. 로컬 개발은 Docker 불필요하도록 구성 |
| R9 | Node v26이 최신이라 툴체인 호환 불확실 | 스캐폴딩 지연 | Phase 1 시작 시 `npm create vite` 실제 실행으로 확인, 문제 시 버전 고정 방안 제시 |
| R10 | 계정이 없어 신원 복구가 어려움 | 좌석 분실 | 토큰 + 방장 발급 복구 코드 (D6) |
| R11 | 공개 서버에 올리면 방 코드 무차별 대입 | 무단 입장 | 6자리 코드, 입장은 로비 단계만 허용, 시도 횟수 제한, 방장 강퇴 |

---

## 3. MVP 시스템 아키텍처

```
┌──────────── 스마트폰 4~6대 (React SPA) ────────────┐
│  REST (명령, 멱등 키)      WS (서버→클라 푸시)      │
└─────────┬──────────────────────────┬───────────────┘
          │                          │
┌─────────▼──────────────────────────▼───────────────┐
│ FastAPI (단일 프로세스)                              │
│  api/        REST 라우트, 인증 의존성                │
│  realtime/   WS 허브(방별 연결 목록), 1초 틱         │
│  services/   방/조사/투표/라운드 전환 (트랜잭션)     │
│  engine/     순수 규칙: 상태 머신, 투표 판정, 배정   │
│  scenario/   Pydantic 모델, 로더, 검증, 린트         │
│  views/      ★ 클라이언트로 나가는 유일한 직렬화     │
└─────────┬──────────────────────────┬───────────────┘
          │                          │
   SQLite (WAL)              scenarios/ (서버 전용 파일)
```

핵심 원칙
1. **서버가 유일한 진실의 원천.** 클라이언트는 받은 스냅샷을 그리기만 한다.
2. **엔진과 시나리오 분리.** 엔진 코드에는 특정 시나리오의 ID·문구가 없다. 시나리오는 데이터(JSON)이고 Pydantic 스키마가 계약이다.
3. **순수 규칙 + 얇은 서비스.** `engine/`은 DB·네트워크를 모르는 순수 함수(상태 전이, 투표 판정)라 단위 테스트가 쉽다. `services/`가 트랜잭션·락·저장을 맡는다.
4. **화면 데이터는 `views/` 한 곳에서만 만든다.** 라우트나 WS 코드가 DB 행이나 시나리오 객체를 직접 반환하는 것을 금지한다 (코드 리뷰 규칙 + 테스트).
5. **프로덕션 배포는 컨테이너 하나.** FastAPI가 빌드된 `frontend/dist`를 정적 서빙하고, SQLite 파일과 `scenarios/`는 볼륨으로 마운트한다.

---

## 4. 게임 상태 머신

### 4.1 방 생애주기

```mermaid
stateDiagram-v2
    [*] --> LOBBY: 방 생성
    LOBBY --> RUNNING: 시작(정확히 N명, 전원 준비) / 역할 배정
    RUNNING --> RUNNING: 라운드 전환(타이머 만료 or 전원 완료)
    RUNNING --> VOTE_TIE: 투표 마감, 최다 득표 동률
    VOTE_TIE --> RESULT: 재투표 마감
    RUNNING --> RESULT: 투표 마감, 단독 최다
    RESULT --> FINISHED: 공개 단계 완료
    FINISHED --> [*]
```

`RUNNING` 중에는 `paused` 플래그가 별도로 존재한다 (일시정지 ↔ 재개).

### 4.2 시나리오 라운드와 요구사항 13단계 대응

요구사항의 13단계는 다음과 같이 대응한다. `rounds`는 시나리오가 순서·시간·문구를 정하는 목록이고, 엔진이 지원하는 라운드 **유형**은 고정이다.

| 요구 단계 | 구현 위치 | 라운드 유형 |
|---|---|---|
| 1 게임 방 생성 | 방 생성 API | (LOBBY 이전) |
| 2 참가자 입장 | 로비 | LOBBY |
| 3 역할 무작위 배정 | `start` 시 엔진 | (시작 시 1회) |
| 4 개인 역할 숙지 | | `role_read` |
| 5 사건 브리핑 | | `briefing` |
| 6 자기소개·알리바이 발표 | | `introduction` |
| 7 1차 증거 조사 | | `investigation` |
| 8 1차 자유 토론·심문 | | `discussion` |
| 9 2차 증거 조사 | | `investigation` |
| 10 최종 자유 토론·변론 | | `discussion` |
| 11 비밀 투표 | | `vote` |
| (동률 시) 재토론·재투표 | 엔진이 자동 삽입 | `revote_discussion`, `revote` |
| 12 투표 결과 공개 | | `result` (공개 단계 1~4) |
| 13 진상·엔딩 | | `result` (공개 단계 5~9) |

- 시나리오는 `investigation`/`discussion` 라운드를 몇 번 넣을지 자유롭게 정한다 (검증기 규칙: `vote` 라운드는 정확히 1개이고 마지막 진행 라운드).
- `role_read`, `briefing`, `introduction`은 선택 사항이다. 없으면 건너뛴다.

### 4.3 전이 규칙

| 이벤트 | 허용 조건 | 결과 |
|---|---|---|
| `start` | 방장, LOBBY, 인원 == N, 전원 ready | 역할 배정, 라운드 0 시작 |
| `tick` / `advance_if_due` | 현재 라운드 종료 시각 경과 **또는** `all_ready` 모드에서 전원 완료 | 필수 증거 자동 공개 처리 → 다음 라운드 |
| `pause` / `resume` | 방장, RUNNING | 남은 시간 저장/재계산 |
| `investigate` | 조사 라운드, 일시정지 아님, 횟수 남음, 증거가 현재 조건 충족 | 개인 증거함 추가 |
| `share` | 본인이 연 증거, 공용 증거함에 아직 없음 | 공용 증거함 추가 |
| `round_ready` | 현재 라운드가 `all_ready` 모드 | 완료 표시 |
| `vote` | 투표 라운드, 아직 제출 안 함, 자기 자신 아님, 후보 유효 | 투표 저장 (변경 불가) |
| vote close | 전원 제출 **또는** 타이머 만료 | 판정(D4) → 결과 또는 재투표 |

### 4.4 중복·경합 방지
- 모든 상태 전이는 방 단위 `asyncio.Lock` 안에서, `rooms.phase_seq`를 비교해 갱신한다:
  `UPDATE rooms SET ..., phase_seq = phase_seq + 1 WHERE id = ? AND phase_seq = ?` → 0행이면 이미 다른 요청이 전환한 것이므로 무시한다.
- 조사 중복 차감: `investigations (player_id, evidence_id)` 유니크.
- 중복 투표: `votes (room_id, vote_round, voter_id)` 유니크.
- 같은 요청 재전송: `requestId`를 저장하고 같은 키가 오면 저장된 결과를 그대로 돌려준다.

### 4.5 타이머
- 각 라운드 시작 시 `round_ends_at`(서버 epoch ms)을 저장한다. 일시정지 시 `paused_at`과 남은 시간을 저장하고, 재개 시 새 종료 시각을 계산한다.
- 라운드 만료는 **두 경로**로 처리하고 둘 다 같은 `advance_if_due`(멱등)를 호출한다.
  1. 1초 주기 백그라운드 틱이 만료된 방을 처리.
  2. 어떤 요청이든 들어오면 먼저 만료 여부를 확인(틱이 늦어도 정확).
- 서버 재시작 후에는 DB에서 진행 중 방을 읽어 틱이 이어서 처리한다 (메모리 상태에 의존하지 않음).
- 클라이언트는 메시지의 `serverTime`으로 시계 오차를 보정해 남은 시간을 표시한다.

---

## 5. 시나리오 데이터 스키마

### 5.1 파일 구성 (서버 전용)

```
backend/scenarios/<scenario-id>/
├─ scenario.json        # 공개 정보 + 공통 정의 + 라운드
├─ variants/
│   ├─ 4.json
│   ├─ 5.json
│   └─ 6.json
└─ assets/
    ├─ public/          # 포스터, 장소·캐릭터 이미지 (공개)
    └─ private/         # 증거 이미지 등 (인증 API로만 제공)
```

### 5.2 Scenario (공통, `scenario.json`)

```jsonc
{
  "schemaVersion": 1,
  "id": "ep00-lost-trophy",
  "episode": 0,
  "title": "사라진 트로피",
  "publicSynopsis": "작은 동네 볼링장에서 대회 우승 트로피가 사라졌다...",
  "genres": ["코미디", "미스터리"],
  "difficulty": "beginner",            // beginner | intermediate | advanced
  "estimatedMinutes": { "min": 10, "max": 15 },
  "supportedPlayers": [4, 5, 6],
  "props": ["스마트폰", "대화할 수 있는 조용한 공간"],
  "poster": "public/poster.jpg",        // 선택 (없으면 기본 포스터)
  "rules": ["범인만 거짓말을 할 수 있습니다.", "..."],   // 화면에 표시되는 규칙 문구
  "options": { "revealVoters": true, "revoteDiscussionSec": 90, "revoteSec": 60 },

  "locations": [
    { "id": "lane", "name": "볼링 레인", "description": "...", "image": "public/lane.jpg" }
  ],

  "characters": [                       // 공통 풀 (공개 정보만)
    { "id": "owner", "name": "...", "age": 52, "job": "볼링장 사장",
      "portrait": "public/owner.png", "publicBio": "...", "persona": "성격 및 말투" }
  ],

  "rounds": [                           // 엔진이 지원하는 type만 허용
    { "id": "r-read",   "type": "role_read",     "title": "역할 확인",  "mcText": "...", "durationSec": 60,  "advance": { "mode": "all_ready" } },
    { "id": "r-brief",  "type": "briefing",      "title": "사건 브리핑", "mcText": "...", "durationSec": 45,  "advance": { "mode": "all_ready" } },
    { "id": "r-intro",  "type": "introduction",  "title": "자기소개",   "mcText": "...", "durationSec": 120, "advance": { "mode": "timer" } },
    { "id": "r-inv1",   "type": "investigation", "title": "1차 조사",   "mcText": "...", "durationSec": 150, "advance": { "mode": "timer" },
      "investigation": { "charges": 2, "locations": ["lane", "counter"] } },
    { "id": "r-talk1",  "type": "discussion",    "title": "1차 토론",   "mcText": "...", "durationSec": 180, "advance": { "mode": "timer" } },
    { "id": "r-inv2",   "type": "investigation", "title": "2차 조사",   "mcText": "...", "durationSec": 120, "advance": { "mode": "timer" },
      "investigation": { "charges": 2, "locations": ["lane", "counter", "storage"] } },
    { "id": "r-talk2",  "type": "discussion",    "title": "최종 토론",  "mcText": "...", "durationSec": 180, "advance": { "mode": "timer" } },
    { "id": "r-vote",   "type": "vote",          "title": "투표",       "mcText": "...", "durationSec": 60,  "advance": { "mode": "timer" } }
  ]
}
```

### 5.3 ScenarioVariant (`variants/<N>.json`)

```jsonc
{
  "players": 5,
  "cast": ["owner", "winner", "runnerup", "staff", "host"],     // 이 인원판의 출연자 (명시)
  "characterPatches": {                  // 공통 풀의 필드를 이 인원판에서 덮어쓰기 (선택)
    "owner": { "publicBio": "..." }
  },
  "roundPatches": {                      // 이 인원판에서 라운드 시간·조사 횟수 조정 (선택, §15.2)
    "r-inv1": { "durationSec": 180, "investigation": { "charges": 3 } }
  },
  "roles": {                             // 출연자별 비공개 역할 정보 (cast 전원 필수)
    "owner": {
      "relationToVictim": "...",         // 피해자(사건 대상)와의 관계
      "relations": [ { "to": "winner", "text": "...", "public": false } ],
      "whereabouts": "사건 당일 행적",
      "knownFacts": ["본인만 아는 사실"],
      "secrets": ["숨기고 싶은 비밀"],
      "goal": "개인 목표",
      "actingNotes": "추가 연기 지침",
      "isCulprit": false,
      "culpritBrief": null,              // 범인일 때만 필수, 아니면 null
      "privateUpdates": []               // 선택: 라운드 이후 특정 역할에게만 공개되는 추가 정보 (§15.5)
    }
  },
  "evidence": [
    { "id": "ev-receipt", "type": "record",       // text | image | chat | record (MVP)
      "title": "영수증", "teaser": "카운터 서랍에 있던 종이",
      "locationId": "counter",
      "availableRounds": ["r-inv1", "r-inv2"],     // 조사 가능한 라운드 (해당 라운드 ID)
      "mandatory": false, "mandatoryRevealBy": null,  // 필수 증거면 공개 기한 라운드 ID
      "content": { "lines": ["..."] },             // 유형별 구조
      "tags": { "pointsTo": ["staff"] } }          // 린트용 (클라이언트로 전송 안 함)
  ],
  "solution": {
    "culpritId": "staff",
    "motive": "...",
    "truth": ["이야기 문단 1", "이야기 문단 2"],
    "timeline": [ { "time": "18:40", "text": "..." } ],
    "keyEvidence": [ { "evidenceId": "ev-receipt", "explanation": "..." } ],
    "endings": { "owner": "후일담...", "winner": "..." }
  }
}
```

- `rounds`, `locations`, `characters`는 공통 정의, `cast`/`roles`/`evidence`/`solution`은 **Variant 필수**.
- 로더가 `characters` + `characterPatches`를 병합해 인원판의 **ResolvedVariant**를 만든다. 엔진과 뷰 계층은 ResolvedVariant만 사용한다.
- 증거 `content`의 유형별 형태 (MVP)
  - `text`: `{ "paragraphs": [...] }`
  - `image`: `{ "asset": "private/xxx.png", "caption": "..." }`
  - `chat`: `{ "participants": [...], "messages": [ { "from", "text", "time" } ] }`
  - `record`: `{ "heading": "...", "lines": [ ... ] }` (영수증, 통화 기록, 문자 등 기록형 문서)

### 5.4 검증기 (서버 시작 시, 시나리오 등록 시, `validate` CLI에서 실행)

**오류 (로딩 거부)**
- 캐릭터 ID / 증거 ID / 장소 ID / 라운드 ID 중복
- `cast` 길이 ≠ Variant `players`, `supportedPlayers`와 Variant 파일 불일치
- `cast`에 없는 캐릭터에 대한 `roles` 또는 `roles`가 없는 출연자
- `isCulprit: true`가 **정확히 1명**이 아님, `solution.culpritId`가 범인이 아니거나 `cast`에 없음
- 관계(`relations.to`)·`endings` 키가 `cast`에 없는 캐릭터를 참조
- 증거의 `locationId`가 없는 장소, `availableRounds`가 없거나 조사 라운드가 아닌 ID, 해당 라운드의 `investigation.locations`에 그 장소가 포함되지 않음
- `mandatory`인데 공개 기한 라운드가 유효하지 않음
- 라운드 유형이 허용 목록 밖이거나 `vote`가 1개가 아님, `vote`가 마지막이 아님
- 필수 필드 누락, 자산 파일 경로가 존재하지 않음

**경고 (린트, 로딩은 허용)**
- 범인을 가리키는(`pointsTo`) 증거가 하나도 없음 / 범인 아닌 인물에게만 몰려 있음
- 전원이 조사 횟수를 다 써도 모든 증거를 볼 수 없는 경우에 대한 안내 (의도된 희소성인지 확인용)
- 필수 증거가 없음
- 텍스트 길이가 모바일 화면에 과도하게 긺

Pydantic v2 모델이 유일한 스키마이며, JSON Schema(`docs/scenario.schema.json`)는 모델에서 **자동 생성**한다 (두 곳에서 따로 관리하지 않는다).

### 5.5 시나리오 추가 방법
1. `backend/scenarios/<id>/` 폴더를 만들고 위 구조로 JSON 작성.
2. `python -m app.scenario.validate backend/scenarios/<id>` 로 검증.
3. 서버 재시작 (또는 개발 모드에서 자동 재로드) → 시나리오 목록에 표시. **엔진 코드 수정 없음.**

---

## 6. 공개 데이터와 비공개 데이터의 접근 경계

### 6.1 데이터 등급

| 등급 | 내용 | 누가 / 언제 볼 수 있나 |
|---|---|---|
| **P0 카탈로그** | 에피소드 번호, 제목, 포스터, 공개 소개, 지원 인원, 시간, 난이도, 장르, 준비물 | 누구나 |
| **P1 방 공개** | 방 코드, 시나리오 제목, 설정 인원, 현재 접속자 수 | 방 코드를 아는 누구나 (로비 입장 화면) |
| **P2 방 구성원** | 참가자 닉네임·준비·접속·투표 완료 여부, 현재 라운드와 MC 문구, 타이머, 장소 목록, 공용 증거함 | 해당 방의 유효한 토큰 보유자 |
| **P3 캐스트 공개** | 배정 후 캐릭터 공개 정보(이름·나이·직업·공개 소개·초상화), **누가 어떤 캐릭터를 맡았는지**, `public: true`인 관계 | 해당 방의 구성원 (역할 배정 이후) |
| **P4 개인 비공개** | 본인의 비공개 역할 정보(행적, 아는 사실, 비밀, 목표, 연기 지침, 범인 여부, 범인 안내), 본인이 연 증거의 내용 | **본인만** (`role_read` 라운드부터) |
| **P5 증거(조건부)** | 증거 제목·힌트(해당 라운드·장소 조건 충족 시), 증거 내용(내가 열었거나 공용 공개/자동 공개된 경우) | 위 조건 충족한 방 구성원 |
| **P6 투표** | 내 투표 내용 | 본인만 (마감 전). 다른 사람 투표는 "제출 완료 여부"만 |
| **P7 투표 결과** | 득표수, 개인별 투표(D3) | 투표 마감 이후 방 구성원 |
| **P8 정답/진상** | 범인, 동기, 진상, 시간표, 증거 해설, 숨겨진 비밀, 엔딩 | 결과 공개 단계 진행에 따라: 1~3단계 후 범인 공개, 4단계 후 전체 (D10) |
| **서버 전용** | 시나리오 원본 파일, 토큰 해시, 복구 코드, 다른 방 데이터, `tags.pointsTo` 등 린트용 필드 | 외부 노출 없음 |

### 6.2 방장은 특별한 데이터 접근 권한이 없다
- 방장은 P0~P8을 다른 참가자와 **동일한 규칙**으로만 본다. 방장 전용 읽기 API는 없다.
- 방장 전용 행동(일시정지/재개, 좌석 복구, 로비 설정, 강퇴)은 **쓰기 권한**일 뿐이며, 응답에 추가 데이터를 싣지 않는다.
- 개발용 "정답 미리보기"는 만들지 않는다. 시나리오 작성자는 파일을 직접 열거나 `validate` CLI(오류/린트만 출력)를 쓴다.

### 6.3 강제 방법 (프론트에서 숨기는 방식 금지)
1. **단일 직렬화 계층 `views/`**: 클라이언트에 나가는 모든 JSON(REST 응답·WS 메시지)은 `build_view(room, player)`와 소수의 전용 응답 모델에서만 만든다. 이 모델들은 *허용 필드만 선언*한다(화이트리스트). DB 행이나 시나리오 객체를 그대로 반환하면 안 된다.
2. **권한 검증 의존성**: 모든 방 단위 API는 `(room_id, player_token)`을 검증하고, 다른 방의 토큰이면 **404**를 반환한다 (방 존재 여부 비노출).
3. **WS도 동일**: 연결 직후 5초 안에 `auth` 메시지로 토큰을 보내야 하고, 소켓은 하나의 `(room, player)`에 묶인다. 푸시할 때마다 그 플레이어 기준으로 `build_view`를 호출한다. 인증 실패/지연은 즉시 종료.
4. **정적 파일 경계**: 서버가 정적으로 서빙하는 것은 `frontend/dist`와 `scenarios/*/assets/public` 허용 목록뿐. `scenarios/` 전체나 `private/`는 절대 마운트하지 않는다.
5. **로그**: 요청 바디·뷰 페이로드를 기본 로그에 남기지 않는다. 시나리오 본문은 로그에 출력하지 않는다. 에러 메시지에 데이터 내용을 포함하지 않는다.
6. **프로덕션 설정**: `/docs`, `/openapi.json` 비활성화 옵션 (스키마 노출 최소화).
7. **번들 검사**: 빌드 산출물(`frontend/dist`)에 시나리오 텍스트·센티널 문자열이 없음을 CI에서 확인한다.

### 6.4 한계 (명시)
서버 운영자가 소스 코드나 DB·시나리오 파일을 직접 열면 정답을 알 수 있다. 이 설계의 목적은 정상적인 플레이 과정에서의 우발적 스포일러와 비인가 API 접근을 막는 것이다.

---

## 7. 데이터베이스, API, WebSocket

### 7.1 SQLite 스키마 (WAL 모드, 외래키 ON)

| 테이블 | 주요 컬럼 | 비고 |
|---|---|---|
| `rooms` | `id`(uuid), `code`(6자리, 유니크), `scenario_id`, `scenario_hash`, `variant`(4/5/6), `status`(LOBBY/RUNNING/RESULT/FINISHED), `round_index`, `round_type`(투표 하위 단계 표현), `round_ends_at`, `paused_at`, `paused_remaining_ms`, `phase_seq`, `host_player_id`, `vote_round`(1/2), `reveal_step`, `created_at`, `updated_at` | `scenario_hash`로 방 생성 후 시나리오 파일이 바뀌었는지 감지 |
| `players` | `id`, `room_id`, `token_hash`, `nickname`, `seat_no`, `character_id`(시작 후), `ready`, `round_ready_index`, `last_seen_at`, `joined_at`, `kicked`, `token_version`, `recovery_code_hash`, `recovery_expires_at`, `recovery_fail_count`, `recovery_locked_until` | 닉네임은 방 안에서 유니크. 복구 관련 컬럼은 §15.4 |
| `investigations` | `id`, `room_id`, `player_id`, `evidence_id`, `location_id`, `round_id`, `created_at` | **UNIQUE(player_id, evidence_id)**. 남은 횟수는 이 행 수로 계산 (별도 카운터 없음 → 불일치 불가) |
| `shared_evidence` | `room_id`, `evidence_id`, `shared_by_player_id`(NULL=자동 공개), `round_id`, `created_at` | **UNIQUE(room_id, evidence_id)** |
| `votes` | `id`, `room_id`, `vote_round`, `voter_id`, `target_character_id`, `reason`, `created_at` | **UNIQUE(room_id, vote_round, voter_id)** |
| `idempotency` | `room_id`, `player_id`, `request_id`, `response_json`, `created_at` | UNIQUE(player_id, request_id), 오래된 행 정리 |
| `events` | `id`, `room_id`, `seq`, `type`, `meta_json`, `created_at` | 디버깅·감사용. **비공개 내용은 저장하지 않음** (ID만) |

- 방 상태 복구에 필요한 모든 정보가 위 테이블에 있다 (메모리 전용 상태 없음).
- 오래된 방(예: 24시간 경과)은 정리 작업으로 삭제한다.

### 7.2 REST API (초안)

모든 응답은 `views/`의 전용 모델을 사용. 인증은 `Authorization: Bearer <playerToken>`.

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET | `/api/scenarios` | 없음 | 카탈로그 (P0) |
| GET | `/api/scenarios/{id}/assets/{path}` | 없음 | 공개 자산만 (허용 목록) |
| POST | `/api/rooms` | 없음 | 방 생성 `{scenarioId, playerCount, nickname}` → 방 코드, 참가 URL, 방장 토큰 |
| GET | `/api/rooms/by-code/{code}` | 없음 | 입장 화면용 P1 정보 |
| POST | `/api/rooms/by-code/{code}/join` | 없음 | `{nickname}` → 플레이어 토큰 (LOBBY만, 정원 초과 거부) |
| POST | `/api/rooms/by-code/{code}/recover` | 없음 | `{seatNo, recoveryCode}` 개인 복구 코드로 좌석 복구 → 새 토큰 (§15.4) |
| GET | `/api/rooms/{id}/view` | 플레이어 | **전체 스냅샷** (WS 푸시와 같은 모양). 새로고침·폴링용 |
| POST | `/api/rooms/{id}/settings` | 방장 | 로비에서 인원 N 변경 |
| POST | `/api/rooms/{id}/ready` | 플레이어 | `{ready}` |
| POST | `/api/rooms/{id}/kick` | 방장 | 로비에서만 |
| POST | `/api/rooms/{id}/start` | 방장 | 시작 |
| POST | `/api/rooms/{id}/pause` · `/resume` | 방장 | |
| POST | `/api/rooms/{id}/me/recovery-code` | 플레이어(본인) | **내** 개인 복구 코드 조회·재발급. 타인 것은 어떤 권한으로도 불가 |
| POST | `/api/rooms/{id}/round/ready` | 플레이어 | `all_ready` 라운드 완료 표시 |
| POST | `/api/rooms/{id}/investigate` | 플레이어 | `{locationId, evidenceId, requestId}` |
| POST | `/api/rooms/{id}/evidence/{evidenceId}/share` | 플레이어 | 공용 증거함에 공개 |
| POST | `/api/rooms/{id}/vote` | 플레이어 | `{targetCharacterId, reason?, requestId}` |
| GET | `/api/rooms/{id}/assets/{assetId}` | 플레이어 | 비공개 자산, 권한 검사 후 제공 |

오류 규약: 형식 오류 400, 토큰 없음/무효 401, 권한 부족(예: 방장 전용) 403, 다른 방/없는 방/아직 볼 수 없는 리소스 404, 상태 충돌(이미 전환됨/중복) 409 (멱등 요청은 200으로 이전 응답 재생).

### 7.3 WebSocket

- 경로: `/ws/rooms/{id}`. 연결 후 첫 메시지 `{type:"auth", token}` (쿼리스트링으로 토큰을 보내지 않는다 — 로그 노출 방지).
- 서버 → 클라이언트
  - `{type:"view", rev, serverTime, view}` : 이 플레이어용 전체 스냅샷. 방 상태가 바뀔 때마다 방의 모든 소켓에 대해 **각자 기준으로** 생성해 전송.
  - `{type:"ping", serverTime}` : 15초 주기.
- 클라이언트 → 서버: `auth`, `pong`, `resync`(스냅샷 재요청)만 허용. **게임 행동은 받지 않는다.**
- 재연결 시: 자동 재접속 → `auth` → 즉시 최신 `view` 수신 → 화면 갱신. 연결 상태(끊김/재연결 중)를 상단에 표시.
- 폴백: 소켓이 열리지 않거나 15초 이상 `ping`이 없으면 3초 간격으로 `GET /view` 폴링.

### 7.4 `view` 스냅샷 개요 (플레이어별)

```
{
  rev, serverTime,
  room:   { code, status, variant, host: playerId, joinUrl },
  me:     { playerId, nickname, isHost, characterId?, role? (P4: 본인 것만), ready },
  players:[ { playerId, nickname, ready, connected, hasVoted, characterId? (P3) } ],
  round:  { id, type, title, mcText, endsAt, paused, index, total, canAdvanceEarly },
  scenario: { title, rules, locations (P2), characters (P3, 공개 정보만) },
  investigation?: { chargesLeft, locations: [ { id, items: [ { evidenceId, title, teaser, opened } ] } ] },
  myEvidence: [ ...내가 연 증거 전체 내용 ],
  sharedEvidence: [ ...공용 증거 전체 내용 ],
  vote?:  { phase: 1|2, candidates, mine?, submittedCount },
  result?: { revealStep, tally?, voters?, topCharacterIds?, culprit?, winner?, story? }   // 조건 충족 시에만 키가 존재
}
```
- 조건을 만족하지 않는 키는 **값이 비어 있는 것이 아니라 아예 포함되지 않는다.**

---

## 8. 프로젝트 디렉터리 구조 (제안)

```
Crime-File/
├─ README.md
├─ Dockerfile                    # 프론트 빌드 → 백엔드 이미지 (단일 컨테이너)
├─ docker-compose.yml            # 서비스 1개 + 볼륨(db, scenarios)  (이 PC에서는 미검증)
├─ .env.example                  # PUBLIC_BASE_URL, DB_PATH, SCENARIO_DIR ...
├─ .gitignore                    # private_scenarios/, *.zip, .env, *.db ... (§15.1)
├─ .dockerignore                 # 비공개 시나리오를 빌드 컨텍스트에서 제외 (§15.1)
├─ private_scenarios/            # (gitignore됨, 로컬 전용) 본편 시나리오. 또는 SCENARIO_DIR 외부 경로
├─ docs/
│   ├─ DESIGN.md                 # 이 문서
│   ├─ ARCHITECTURE.md           # (Phase 5)
│   ├─ API.md
│   ├─ STATE_MACHINE.md
│   ├─ SCENARIO_GUIDE.md
│   ├─ scenario.schema.json      # Pydantic에서 자동 생성
│   └─ DEPLOY.md
├─ backend/
│   ├─ pyproject.toml
│   ├─ app/
│   │   ├─ main.py               # 앱 조립, 정적 서빙, 시작 시 시나리오 검증
│   │   ├─ config.py
│   │   ├─ scenario/             # models.py, loader.py, validate.py, lint.py, __main__.py(validate CLI)
│   │   ├─ engine/               # machine.py(전이), vote.py(판정), assign.py(배정), rounds.py
│   │   ├─ services/             # rooms.py, investigate.py, voting.py, advance.py
│   │   ├─ views/                # ★ build_view, 응답 모델(화이트리스트)
│   │   ├─ db/                   # connection.py, schema.sql, repo.py
│   │   ├─ api/                  # routes_*.py, auth.py(의존성), errors.py
│   │   └─ realtime/             # hub.py, ticker.py, ws.py
│   ├─ scenarios/
│   │   └─ ep00-lost-trophy/     # 테스트용 예시 (서버 전용)
│   └─ tests/                    # unit/, integration/, security/
├─ frontend/
│   ├─ package.json, vite.config.ts, tsconfig.json
│   └─ src/
│       ├─ main.tsx, App.tsx, router
│       ├─ api/                  # REST 클라이언트(requestId 자동), 타입
│       ├─ realtime/             # WS 훅, 재연결, 폴링 폴백, 시계 보정
│       ├─ state/                # 서버 view 저장소 (로컬은 UI 상태만)
│       ├─ pages/                # Home, Episodes, CreateRoom, Join, Lobby, Game, Result
│       ├─ game/                 # RoleCard, Briefing, Investigation, EvidenceBox(개인/공용), Suspects, Vote, Reveal
│       ├─ components/           # 문서 카드, 타이머, 하단 내비, 연결 상태 배너
│       └─ theme/                # 네이비/차콜 + 아이보리 + 레드 토큰
└─ tools/
    ├─ check_repo_hygiene.py     # Git에 비공개 데이터가 추적되지 않는지 검사 (Phase 1)
    └─ leak_scan.py              # 번들·응답 내 센티널 문자열 검사 (Phase 2~)
```

---

## 9. UI/UX 설계 방향

- **콘셉트**: 어두운 네이비/차콜 배경, 아이보리 문서 카드, 붉은 강조(스탬프, 구분선), 수사 기록·기밀 문서 느낌. 장식 애니메이션 최소화, 가독성 우선.
- **글꼴/가독성**: 이전 프로토타입에서 확인한 규칙을 유지한다 — 한글은 단어 단위 줄바꿈(`word-break: keep-all`), 본문 15~16px·줄 간격 1.7 이상, 문단·목록·`[말머리]` 라벨 구분, 상단 타이머와 탭 고정.
- **하단 내비게이션(게임 중)**: 내 역할 · 사건 현장 · 증거함(개인/공용) · 용의자 · 현재 라운드.
- **비공개 정보 보호**: 역할 카드의 비공개 영역은 기본 접힘/블러, "탭해서 보기"로 열람, 다시 가리기 버튼, 화면 전환 시 자동으로 다시 접힘.
- **연결 상태 배너**: 끊김/재연결 중/일시정지를 눈에 띄게 표시.
- 모바일 세로 기준, 태블릿/PC는 가운데 정렬된 최대 폭 레이아웃.
- 필수 15개 화면은 위 구조의 `pages/`, `game/`에 대응한다.

---

## 10. Phase별 구현 계획

각 Phase 끝에 **작동하는 것을 직접 실행해 확인**한다. 규모는 S(작음)/M(중간)/L(큼).

### Phase 1 — 기반 (규모 M)
- 저장소 스캐폴딩(backend/frontend), 툴체인 호환 확인(R9)
- Pydantic 시나리오 모델, 로더, 검증기, 린트, `validate` CLI, JSON Schema 생성
- 상태 머신 순수 함수(`engine/`)와 단위 테스트 (전이, 투표 판정, 역할 배정)
- EP.00 예시 시나리오 작성 (4/5/6 Variant)
- SQLite 스키마
- **완료 기준**: 검증기가 정상/오류 시나리오를 올바르게 구분, 엔진 단위 테스트 통과

### Phase 2 — 멀티플레이 핵심 (규모 L)
- 방 생성/입장/준비/시작, 토큰 인증, QR·참가 URL
- 역할 배정과 개인 역할 조회 (`views/` 도입)
- WebSocket 허브, 스냅샷 푸시, 재접속, 폴링 폴백
- 방장 권한(일시정지/재개/복구 코드/이양)
- **완료 기준**: 6개 클라이언트(테스트 코드)가 한 방에 들어와 역할을 받고, 서로의 역할이 보이지 않음. 새로고침 후에도 유지

### Phase 3 — 추리 게임 기능 (규모 L)
- 자동 MC·라운드 진행·타이머(틱+지연 평가), 서버 재시작 복구
- 장소·증거 조사, 개인/공용 증거함, 필수 증거 자동 공개
- 투표, 동률·재투표, 승패 판정, 단계별 결과 공개
- **완료 기준**: 프런트 없이 통합 테스트만으로 한 판(입장 → 진상 공개)이 끝까지 진행됨

### Phase 4 — UI/UX와 안정화 (규모 L)
- React 화면 15개, 테마, 모바일 최적화, 연결 끊김 UI
- 오류·예외 처리, 중복 요청 방지 확인, 보안 테스트
- 4/5/6인 실제 플레이 테스트
- **완료 기준**: 휴대폰 여러 대로 처음부터 끝까지 플레이 가능

### Phase 5 — 문서화 (규모 S)
- README, ARCHITECTURE, API, STATE_MACHINE, SCENARIO_GUIDE, JSON Schema, DEPLOY, 테스트 실행법
- Docker 파일 정리 (Docker가 있는 환경에서 검증하거나, 미검증임을 명시)

---

## 11. 테스트 계획

원칙: **실행하지 않은 테스트를 통과했다고 보고하지 않는다.** 환경 제약으로 실행하지 못한 항목은 "미실행"으로 표시한다.

### 11.1 단위 테스트 (pytest)
- 역할 배정: 중복 없음, 범인 정확히 1명, 인원별 Variant의 cast만 사용
- 상태 전이: 정상/비정상 이벤트, 일시정지·재개 시간 계산
- 투표 판정: 단독 최다, 동률, 재투표, 재투표 동률, 기권, 자기 투표 금지, 전원 기권
- 시나리오 검증: 오류 케이스 각각 (중복 ID, 범인 0/2명, 잘못된 참조, 인원 불일치, 라운드 규칙 위반 등)
- 증거 가용성: 라운드·장소 조건

### 11.2 통합 테스트 (FastAPI TestClient + WebSocket)
- 4/5/6인 방 생성부터 진상 공개까지 풀 플로우
- 조사 횟수 제한, 이미 연 증거 재열람 무료, 공용 공개 동기화, 필수 증거 자동 공개
- 중복 요청: 같은 `requestId`, 동시 투표, 동시 공개, 중복 라운드 전환
- 재접속: 새로고침, 소켓 끊김/복구, 방장 이탈과 권한 이양, 복구 코드
- 서버 재시작(프로세스 재생성)으로 DB에서 상태 복구
- 타이머: 서버 시각 기반 만료, 일시정지 중 정지

### 11.3 보안 테스트
- **센티널 누출 테스트**: 테스트용 시나리오의 비공개 필드마다 고유한 문자열을 넣고, 플레이어 A·B·방장의 모든 REST 응답과 WS 메시지를 단계별로 수집해, 허용 단계 전에는 해당 문자열이 **한 번도 등장하지 않는지** 검사
- 다른 참가자 역할 조회 시도, 다른 방의 토큰으로 접근(404 확인), 공개 전 증거 접근, 종료 전 정답 접근
- 방장 계정으로 비공개 정보 접근 시도 차단
- 인증 없는 WS 연결·지연 인증 차단
- 정적 서빙 경로로 `scenarios/`·`private/` 접근 불가 (경로 탈출 포함)
- 프런트 번들(`frontend/dist`)과 정적 파일에 시나리오 텍스트가 없는지 `tools/leak_scan.py`로 검사

### 11.4 프런트엔드 / E2E
- 컴포넌트 단위: 비공개 접힘/열람, 타이머 표시, 연결 상태 배너 (Vitest)
- E2E: Playwright로 **브라우저 컨텍스트 4~6개**를 띄워 입장 → 한 판 완주 (모바일 뷰포트)
- **수동 체크리스트**: 실제 스마트폰 4~6대, 화면 잠금 후 복귀, 와이파이 끊김 복구, QR 스캔 입장

### 11.5 알려진 검증 한계
- Docker가 없는 PC에서는 컨테이너 빌드·compose 실행을 검증할 수 없다.
- 실제 스마트폰 다대다 테스트는 사용자 환경에서 수동으로 해야 한다.

---

## 12. EP.00 예시 시나리오 범위 (검증용)

게임 시스템 기능 검증에 필요한 최소한만 작성한다. 본편 시나리오·복잡한 트릭·상세 서사는 범위 밖이다.

- **제목**: EP.00 사라진 트로피 (코미디/미스터리, 초급, 4~6인, 10~15분)
- **장소 3곳**: 볼링 레인, 카운터, 창고
- **라운드**: 브리핑, 자기소개, 1차 조사, 1차 토론, 2차 조사, 최종 토론, 투표
- **캐릭터 풀 6명**: 볼링장 사장 / 대회 우승자 / 대회 준우승자 / 볼링장 직원 / 대회 진행자 / 단골손님
- **인원별 cast**: 4인(사장, 우승자, 직원, 진행자), 5인(+준우승자), 6인(+단골손님). 각 판마다 범인과 증거 구성, 관계가 다르게 정의된다 (무작위 제외 아님).
- **증거**: 판마다 6~10개 (텍스트, 이미지 1개, 메신저 대화 1개, 기록형 문서 몇 개, 필수 증거 1개)
- 이 시나리오가 검증하는 기능: 역할 배정, 비공개 정보, 범인 여부, 조사, 개인 증거함, 공용 공개, 라운드별 증거 제한, 타이머, 비밀 투표, 진상 공개, 인원별 Variant 로딩

---

## 13. 개발 완료 기준 (요구사항 17 재확인)

1. 서로 다른 스마트폰 4~6대로 한 게임에 참여할 수 있다.
2. 별도 진행자 없이 시작 → 역할 배정 → 증거 조사 → 토론 → 투표 → 진상 확인까지 진행된다.
3. 새 시나리오 폴더를 추가하면 **엔진 수정 없이** 목록에 표시되고 플레이할 수 있다.
4. 방 생성자를 포함한 어떤 참가자도 플레이 중 정답이나 타인의 비공개 정보를 볼 수 없다.

---

## 14. 승인 요청 사항

아래 결정(§1의 D1~D13)을 권장안대로 진행해도 되는지 확인이 필요하다. 특히 의견이 필요한 것:

1. **D1** Variant를 "공통 정의 + 명시적 cast/patch 병합" 방식으로 작성 (정답은 Variant마다 별도)
2. **D3** 투표 결과에서 개인별 투표 내용도 공개할지
3. **D4** 4인 판의 동률·재투표 규칙 (플레이 테스트 후 조정 가능)
4. **D5** 방장 이탈 60초 후 권한 자동 이양
5. **D12** 명령은 REST, WebSocket은 푸시 전용 (+폴링 폴백)
6. 이 PC에 Docker가 없으므로 Docker 관련 항목은 **미검증으로 작성**하는 것에 동의하는지

→ **승인됨.** D1~D13은 권장안대로 진행하고, 승인 시 요청한 보완 사항은 §15에 반영했다.


---

## 15. v2 보완 사항 (승인 시 요청 반영)

본문과 충돌하는 부분은 이 절이 우선한다.

### 15.1 본편 시나리오의 GitHub 유출 방지

저장소는 **Public**이다. Git이 추적하는 시나리오는 **EP.00 테스트 시나리오뿐**이다.

| 항목 | 정책 |
|---|---|
| 본편 시나리오 위치 | `private_scenarios/` (저장소 루트, **gitignore**) 또는 저장소 밖 임의 경로 |
| 로딩 경로 설정 | 환경변수 `SCENARIO_DIR` — 경로 여러 개는 OS 경로 구분자(`;` Windows / `:` Linux)로 연결. **지정하면 기본값을 대체**한다. 기본값: `backend/scenarios` + (존재할 때) `<repo>/private_scenarios` |
| 같은 시나리오 ID가 여러 경로에 있을 때 | 오류 (조용히 덮어쓰지 않는다) |
| `.gitignore` | `private_scenarios/`, `**/private_scenarios/`, `*.zip`, `.env`, `*.db`, `*.sqlite*`, `node_modules/`, `backend/.venv/`, `frontend/dist/` 등 |
| `.dockerignore` | `private_scenarios/`, `**/private_scenarios/`, `*.zip`, `.git`, `.env`, `*.db`, `node_modules/`, `backend/scenarios/*` 중 `ep00-lost-trophy`만 예외 허용 |
| 컨테이너에서의 본편 사용 | 이미지에 넣지 않는다. 배포 시 **볼륨 마운트 + `SCENARIO_DIR`**로 주입 (Phase 5 문서) |
| 프론트·정적 서빙 | `frontend/public`에 시나리오 자산을 두지 않는다. 서버가 정적으로 서빙하는 것은 `frontend/dist`와 허용된 공개 자산뿐이며 `private_scenarios`/`scenarios` 루트는 마운트하지 않는다 (§6.3) |
| 커밋 금지 대상 | 시나리오 원본 JSON, 증거 이미지, 정답, ZIP 파일 (EP.00 제외) |
| **검증** | `tools/check_repo_hygiene.py` (Phase 1에서 제공): ① 추적 파일 중 `private_scenarios/`, `*.zip`이 있으면 실패 ② `backend/scenarios/` 아래 추적 중인 시나리오 폴더가 `PUBLIC_ALLOWLIST`에 없으면 실패 ③ `.gitignore`/`.dockerignore`에 필수 패턴이 있는지 확인. 커밋 전 훅(`pre-commit`)으로 쓸 수 있다 |

한계: 이미 push된 내용은 Git 이력에 남는다. 그래서 **커밋 전에 막는 것**이 핵심이다. 외부 AI가 만든 시나리오 산출물도 `private_scenarios/`(또는 외부 경로)에 저장해야 한다.

### 15.2 인원별 라운드 설정 — `roundPatches`

- 위치: Variant 파일의 선택 필드 `roundPatches` (키 = 라운드 `id`).
- 허용 필드: `durationSec`, `mcText`, `advance.mode`, `investigation.charges`, `investigation.locations`. 그 외(`id`, `type`, `title` 등)는 **오류**.
- 병합 순서: 공통 `rounds` → Variant `roundPatches` 적용 → **ResolvedVariant**. 같은 방식으로 `characterPatches`도 적용한다.
- 존재하지 않는 라운드 ID, 알 수 없는 필드, 조사 라운드가 아닌 라운드에 `investigation` 패치는 오류.
- **모든 교차 검증은 병합이 끝난 ResolvedVariant를 대상으로** 한다 (예: 패치로 조사 가능 장소가 바뀌어 증거의 `locationId`와 어긋나는 경우를 잡는다).

### 15.3 라운드 전환 보완

| 요구 | 설계 |
|---|---|
| 타이머 자동 진행 | 모든 라운드는 `durationSec` 필수. 시간이 되면 서버가 자동 전환 (§4.5) |
| 전원 완료 조기 진행 | `advance.mode = "all_ready"`: **접속 중인** 참가자 전원이 완료하면 즉시 전환. 접속 중 = 최근 30초 안에 연결 신호가 있는 참가자 |
| 방장 단독 건너뛰기 금지 | 방장 권한에 건너뛰기 없음 (일시정지/재개만) |
| 끊긴 참가자로 인한 정체 방지 | ① 끊긴 참가자는 `all_ready` 대기 대상에서 제외 ② 모든 라운드에 시간 상한(`durationSec`)이 있어 반드시 끝남 ③ 투표는 전원 제출 시 즉시 마감, 아니면 타이머 만료 시 마감하고 **미제출은 기권** ④ 끊긴 참가자의 좌석은 유지되며 재접속하면 이어서 진행 |
| 라운드 전환 시 필수 증거 보장 | 전환 시 같은 트랜잭션에서 `mandatory_due()`를 실행해, 공개 기한(`mandatoryRevealBy`) 라운드가 **끝났거나 이미 지난** 필수 증거 중 공용 증거함에 없는 것을 모두 자동 공개. 투표 라운드 진입 시 한 번 더 확인 |
| 참가자 합의 시간 연장 | **후순위로 분리**한다 (Phase 3 이후 선택 구현). 정족수·동시 요청·일시정지와의 상호작용 때문에 상태와 경합 처리가 늘어나 MVP 복잡도가 크다. 스키마에는 넣지 않으며, 추가할 때 `schemaVersion`을 올린다. 대안: 토론 라운드 기본 시간을 넉넉히 잡고 `all_ready`로 조기 종료 |

### 15.4 재접속·복구 코드 보안

**위협 분석**: 방장이 다른 참가자의 복구 코드를 발급하고 그 코드로 복구하면, 그 참가자의 새 토큰을 얻어 **비공개 역할 정보를 열람할 수 있다.** D6의 "방장 발급 복구 코드"는 이 요구사항(방장은 타인 역할 열람 불가)과 충돌하므로 **폐기**한다.

**개인 복구 코드**
- 참가자는 입장 후 **본인 토큰으로만** "내 복구 코드"를 볼 수 있다 (`POST /api/rooms/{id}/me/recovery-code`; 재발급하면 이전 코드는 무효).
- 형식: 혼동 문자를 제외한 32자 알파벳 8자리(`XXXX-XXXX`, 약 40비트). 서버는 코드를 **HMAC-SHA256(서버 비밀키)**로 해시해 저장하고 원문은 저장하지 않는다.
- 사용(`POST /api/rooms/by-code/{code}/recover`): `{seatNo, recoveryCode}` 검증이 성공하면
  1. 새 토큰 발급, `token_version` 증가 → **기존 토큰 즉시 무효**
  2. **기존 WebSocket 연결 강제 종료**
  3. 사용한 코드 폐기(**1회 사용**), 새 코드를 새 기기 화면에서 확인 가능하게 재발급
- **만료**: 발급 후 6시간 또는 방 종료 시.
- **방 간 격리**: 검증은 `(방 코드, 좌석)` 범위 안에서만 수행. 다른 방의 좌석/코드로는 시도 자체가 불가.
- **무차별 대입 방지**: 좌석당 연속 5회 실패 시 10분 잠금(실패가 쌓이면 잠금 시간 증가), 방 전체 실패 누적이 50회를 넘으면 해당 방의 복구 기능 잠금, 요청 IP별 속도 제한(Phase 2 구현). 실패 응답은 원인(코드 불일치/잠금/만료)을 구분하지 않고 일정한 지연을 둔다. 잠금 상태는 `players` 컬럼에 저장.
- **방장은** 타인의 토큰·복구 코드·역할을 얻을 경로가 없다. 좌석을 비우거나 교체하는 기능도 두지 않는다.
- 토큰도 코드도 잃은 참가자는 복구할 수 없다. 이 경우 게임은 타이머로 계속 진행되고 그 참가자의 투표는 기권으로 처리된다.
- 같은 기기에서의 새로고침/탭 재오픈은 localStorage 토큰으로 복구되므로 대부분의 재접속은 코드 없이 해결된다.

### 15.5 라운드별 추가 개인 정보 — `privateUpdates`

중반 반전과 스토리 전개를 위한 선택 구조다.

- 위치: Variant의 `roles.<characterId>.privateUpdates[]` — **그 역할에만** 공개된다.
- 필드: `id`(역할 내 유일), `visibleFromRound`(라운드 ID), `title`, `body`.
- 열람 조건: 현재 라운드 인덱스 ≥ `visibleFromRound`의 인덱스. **현재 라운드로부터 계산**하므로 별도 저장이 필요 없고, 공개 이후 재접속해도 계속 열람된다.
- 조건 충족 전에는 REST·WebSocket 응답에 **키 자체를 포함하지 않는다** (뷰 계층에서 필터링, Phase 2).
- 센티널 누출 테스트의 대상에 포함한다 (Phase 2~3 통합 테스트). Phase 1에서는 공개 조건 계산 함수를 단위 테스트한다.
- 검증: `visibleFromRound`가 유효한 라운드 ID여야 하며, `vote` 라운드 이후는 없으므로 `vote` 이전 라운드만 허용. `id` 중복은 오류.
- **공통 사건 정보**의 변화(새로운 단서, 모두에게 일어나는 반전)는 새 기능 없이 기존 `mcText`와 **필수 증거 자동 공개**를 재사용한다.

### 15.6 시나리오 검증 강화

기존 §5.4에 다음을 추가한다 (모두 병합 후 ResolvedVariant 기준).

| 검사 | 수준 |
|---|---|
| `solution.keyEvidence`의 증거 ID가 Variant 증거에 없음 | 오류 |
| 필수 증거의 `mandatoryRevealBy`가 최종 토론(투표 직전 마지막 `discussion`)을 지남, 또는 그 증거의 첫 조사 가능 라운드보다 앞섬 | 오류 |
| Variant의 `cast` 수 ≠ `players` ≠ `roles` 수 | 오류 |
| 범인 역할(`isCulprit`)이 정확히 1명이 아니거나 `solution.culpritId`와 불일치 | 오류 |
| 범인 역할에 `culpritBrief`가 없거나 비범인에게 있음 | 오류 |
| `privateUpdates`의 라운드 참조가 잘못됨 / id 중복 | 오류 |
| `solution.endings`에 출연자 누락 또는 출연자가 아닌 키 | 오류 |
| 알 수 없는 필드 (모든 모델 `extra=forbid`), `characterPatches`/`roundPatches`의 알 수 없는 필드·대상 | 오류 |
| 잘못된 참조 (장소, 라운드, 캐릭터, 관계 대상) | 오류 |
| 자산 경로 탈출 (`..`, 절대경로, 심볼릭 링크로 `assets/` 밖) / 공개·비공개 폴더 규칙 위반 / 파일 없음 | 오류 |
| 범인을 가리키는 증거 없음, 모든 증거를 볼 수 없는 구성 등 | 경고(린트) |

**게임 중 시나리오 파일이 바뀌는 경우**
- 로더는 ResolvedVariant의 정규화 JSON에서 `scenario_hash`(sha256)를 계산하고, 방 생성 시 `rooms.scenario_hash`로 저장한다.
- 서버는 시작 후 로드한 모든 버전을 해시별로 메모리에 보관하므로, 같은 프로세스 안에서 파일이 바뀌어도 **진행 중인 방은 시작 시점 버전을 계속 사용**한다. 신규 방만 새 버전을 쓴다. 기본 설정에서 핫 리로드는 꺼져 있다(`SCENARIO_RELOAD=false`).
- 서버 재시작 후 진행 중인 방의 해시와 일치하는 시나리오를 찾지 못하면 그 방을 `ABORTED`로 표시하고, 참가자에게는 "시나리오가 변경되어 게임을 이어갈 수 없습니다"만 보여준다 (내용 노출 없음).

**검증기의 범위**: 구조적 오류를 찾는 도구다. 서사의 논리적 완성도(범인이 증거로 풀리는지, 알리바이 모순 등)를 자동으로 보장하지 않는다. 린트 경고는 힌트일 뿐이다.

### 15.7 예시 시나리오 범위

- 만드는 시나리오는 **EP.00 사라진 트로피 한 편**뿐이다. 4/5/6인 Variant를 모두 포함하며 엔진·검증 기능을 확인할 수 있는 최소한의 분량이다.
- 본편 시나리오는 별도로 제작하므로 임의로 만들지 않는다.
- Phase 1 완료 시점에 다음을 함께 제공한다: `docs/scenario.schema.json`, `docs/variant.schema.json`, `docs/SCENARIO_GUIDE.md`, EP.00 `scenario.json` / `variants/4.json` / `5.json` / `6.json`, 검증 CLI 사용법.

### 15.8 환경 · 기술 스택

- 승인된 스택: React + TypeScript + Vite / FastAPI + Python / Pydantic v2 / SQLite / REST + WebSocket / Docker Compose.
- Node v26 호환성은 Phase 1에서 실제로 설치·빌드해 검증하고, 결과를 §16에 기록한다.
- Docker는 이 환경에 없으므로 **Docker 관련 항목은 모두 미검증**으로 기록한다.

---

## 16. Phase 1 검증 기록

### 16.1 환경
- Node v26.13.1 / npm 11.20.0, Python 3.12.10, git 2.56.1. **Docker·gh CLI 없음.**

### 16.2 Node 26 · Vite 호환성 (실제 실행)
- `npm create vite@latest frontend -- --template react-ts` → `npm install`(취약점 0, 경고 없음) → `npm run build`(성공, 약 175ms) → `npm run lint`(oxlint, 통과) → dev 서버 기동·HTTP 200 확인. 빌드·린트는 Lead 가 독립적으로 다시 실행해 확인했다.
- 설치 버전: react 19.3.1, vite 8.4.1, typescript 7.0.2, @vitejs/plugin-react 6.3.1, oxlint 1.96.0.
- **Node 고정(pin)은 필요하지 않다고 판단.** 다만 TypeScript 7 / Vite 8 은 새 메이저라 이후 추가할 라이브러리(테스트 러너·린트 플러그인)의 호환은 그때 확인해야 한다. Vite 8 의 공식 최소 Node 버전은 확인하지 못했으므로 CI/Docker 이미지를 정하기 전에 확인할 것.
- 프런트엔드 번들·`public/` 에 시나리오 데이터가 없음을 검색으로 확인(ep00·정답 관련 문자열 0건).

### 16.3 자동 테스트 (backend, pytest)
- **178 통과 / 1 건너뜀 / 0 실패.** 건너뜀 1건은 Windows 에서 심볼릭 링크를 만들 수 없어서 생략한 경로 탈출 테스트(junction 경로 탈출은 보안 점검에서 수동으로 확인됨).
- 구성: EP.00 로딩·병합·해시, 변이(mutation) 검증 50여 건(기대한 오류 코드만 나오고 엉뚱한 오류가 섞이지 않는지까지 확인), 자산 경로, 투표·배정, 상태 머신 전체 흐름(동률·재투표·일시정지·stale seq), 규칙(필수 증거·privateUpdates 공개 시점), SQLite 제약, JSON Schema·가이드 동기화, CLI 종료 코드와 정답 문자열 누출 없음, 저장소 위생 검사.
- 스키마·가이드 동기화: `python -m app.scenario.schema --check` 통과.
- 검증기: EP.00 4/5/6인판 모두 오류 0, 경고 0. (범인: 4인 진행자, 5인 준우승자, 6인 단골)

### 16.4 독립 검증 결과와 조치 (Review / Security 에이전트, 둘 다 읽기 전용)
수정함:
- `characterPatches` 에 null → 검증기 크래시 → `PATCH_FIELD_NULL` 오류로 처리(portrait 만 null 허용).
- `--no-assets` 가 경로 규칙까지 건너뜀 → 파일 '존재' 검사만 생략, 경로 규칙은 항상 검사.
- 일시정지 중 `advance`/`close_vote` 가 통과 → 모두 `InvalidTransition`. 결과 공개 단계용 `reveal_due` 추가.
- 자산 경로: `//`, `./`, 끝 `/`·`.`, 제어 문자 거부, **대소문자까지 실제 파일명과 일치**해야 통과(Windows 통과·Linux 실패 방지).
- 저장소 위생 검사기 전면 보강(보안 점검에서 우회 7종 재현): 대소문자 무시, backend/scenarios 아래 모든 깊이·바로 아래 파일 검사, 어디에 있든 `scenario.json`/`variants/<n>.json` 검사, `.env*`·DB·키·tar/gz/bak 금지, **미추적이지만 무시되지 않은 파일**(= `git add .` 하면 들어갈 파일)도 검사, 하위 폴더에서 실행해도 동작. `.gitignore` 에 `backend/scenarios/*` 기본 차단(EP.00 만 예외) 추가.
- 검증기 출력: 알 수 없는 키 이름·잘못된 키 이름 가림, 범인 ID 값 미출력, JSON 출력에 절대 경로 대신 폴더명, 존재하지 않는 `SCENARIO_DIR`/경로는 종료 코드 2.
- Variant 파일명은 `[1-9][0-9]*` 만 허용(`04.json` 거부). 중복 검사 추가(`keyEvidence`, `availableRounds`, `relations.to`).
- SQLite: `seat_no` 1–6 CHECK, `events` UNIQUE(room_id, seq), `players.token_hash` 인덱스, `busy_timeout`, `user_version = 1`.
- 문서: §5.3 의 `mandatoryRevealAfter` → `mandatoryRevealBy`.
- 테스트: 항상 참이던 단언 3건과 약한 변이 테스트 정리, roundPatches 병합 결과 직접 검증, DB 제약·재투표 동률 경로 테스트 추가.

**설계 변경과 이유**
- `idempotency.response_json` → `status_code` + `response_hash`. 응답 본문(역할·증거)이 DB 에 평문으로 남는 것을 막기 위함(스키마 헤더의 "DB 에 시나리오 본문 없음" 원칙 준수). 재전송 시 현재 상태로 응답을 다시 만든다.

Phase 2 로 넘기는 항목 (Phase 1 범위 밖이라 구현하지 않음, 반드시 지킬 것):
1. **뷰 계층 화이트리스트**: `ResolvedVariant`·`evidence_available` 결과(정답·`pointsTo`·다른 역할 비밀 포함)를 그대로 직렬화하지 말고 `*View` DTO 로만 응답. 비범인 플레이어 기준으로 REST·WS 전 페이로드에 `isCulprit`, `culpritBrief`, `solution`, `pointsTo`, 타인 `secrets`/`knownFacts`, 미공개 `privateUpdates` 가 없는지 센티널 테스트. 타인에게는 `public: true` 관계만 전송. `ResolvedVariant.hash` 는 필요한 범위 밖으로 노출하지 않는다.
2. **비공개 이미지 제공**: `evidence_id` 로만 제공하고 경로는 서버에서 조회, 제공 시점에 경로 재검증(`is_relative_to`·`is_file`), `content.asset` 은 JSON 에 노출 금지, 확장자 허용 목록·`nosniff`·`Cache-Control: private, no-store`.
3. **복구 코드 잠금 정책 재검토**: 현재 설계(방 전체 50회 실패 시 잠금)는 방 코드만 알면 전원을 잠글 수 있음(악용 가능). 좌석별·IP별 제한과 지수 백오프를 우선하고 방 전체 잠금은 재검토. HMAC 서버 비밀키는 필수 환경변수로(없으면 기동 실패), 비교는 상수 시간, 복구 코드 엔트로피 40비트 이상(`XXXX-XXXX`·32자 알파벳=40비트), 방 코드 추측 제한, `token_hash` 는 128비트 이상 랜덤 토큰일 때만 SHA-256.
4. `events.meta_json`·`votes.reason` 은 자유 입력이므로 ID 만 저장하도록 코드에서 강제, 길이 제한, 클라이언트 이스케이프.
5. 허용 목록(PUBLIC_ALLOWLIST)은 폴더 이름만 본다 → 누가 `ep00-lost-trophy` 내용을 본편으로 덮어써도 위생 검사는 통과한다. 사람이 리뷰하는 저장소라는 전제로 남겨 두며, 필요하면 내용 해시 목록을 추가한다.
6. 위생 검사는 훅·CI 에 연결되어 있지 않다(수동 실행). `.git/hooks/pre-commit` 설치는 사용자가 결정.
7. 시나리오 해시는 모든 기본값 필드를 포함하므로 모델에 새 기본값 필드를 추가하면 모든 해시가 바뀌어 진행 중 방이 ABORTED 된다 → 모델 변경은 새 `schemaVersion`/마이그레이션 계획과 함께.
8. 그 밖의 낮은 우선순위: 닉네임 대소문자 구분, SQLite `check_same_thread`(Phase 2 비동기 코드), `votes.target_character_id` 가 cast 안인지는 서비스 계층에서 검증.

### 16.5 미실행·환경 제약
- Docker/Compose, 클라우드 배포: **미검증**(Docker 없음, 배포 승인 없음).
- 실제 휴대폰·모바일 브라우저 확인, WebSocket·네트워크 장애·동시성 테스트: Phase 2 이후 범위라 **미실행**.
- 프런트엔드 dev 서버는 HTTP 응답만 확인했고 브라우저 렌더링은 확인하지 않음(빌드 성공).
- 심볼릭 링크 경로 탈출 테스트는 Windows 권한 문제로 건너뜀.
- 이 저장소는 아직 커밋이 없다(커밋·푸시하지 않음).

---

## 17. 최종 배포 요구사항 (기록 전용 — Phase 1 범위 아님)

> 추가 요구로 기록만 한다. **Phase 1 범위는 확대하지 않으며**, 구현은 후속 Phase(배포 단계)에서 별도 승인 후 진행한다.
> **실제 클라우드 계정 생성, 서버 생성, 배포는 별도 승인 전까지 수행하지 않는다.**

### 17.1 성격과 목표
- 친구 4~6명이 비정기적으로 즐기는 소규모 개인용 서비스. **최종 운영 비용 월 0원** 목표.
- 1차 배포 후보: **Oracle Cloud Always Free VM** (후보일 뿐 확정 아님. 한도·정책은 배포 직전에 공식 문서로 재확인).

### 17.2 요구사항 체크리스트
| # | 요구 | 비고 / 영향 |
|---|---|---|
| 1 | React + FastAPI + SQLite + WebSocket 구조 유지 | 현 설계 그대로 |
| 2 | 외부 유료 DB 금지 | SQLite 파일만 사용 |
| 3 | 유료 LLM API 금지 | 자동 MC는 시나리오의 `mcText`로만 진행 (이미 그렇게 설계됨) |
| 4 | Docker 기반 단일 서버 배포 | 컨테이너 1~2개(앱 + 리버스 프록시) compose |
| 5 | SQLite 영구 저장 | DB 파일을 호스트 볼륨에 마운트, WAL 사용 |
| 6 | 비공개 시나리오 외부 볼륨 마운트 | `SCENARIO_DIR`(기구현) 가 마운트 경로를 가리킴. 이미지에 굽지 않음 (`.dockerignore` 반영됨) |
| 7 | HTTPS / WSS | 리버스 프록시(Caddy 등)가 자동 인증서 발급. 프록시가 WebSocket 업그레이드를 통과시켜야 함 |
| 8 | 무료 서브도메인 | DuckDNS 등 무료 DDNS 사용 가능하도록 도메인을 설정값으로만 취급 |
| 9 | `PUBLIC_BASE_URL` 환경변수 | QR/초대 링크와 CORS·WS origin 검사에 사용. 하드코딩 금지 |
| 10 | 서버 재시작 시 게임 상태 복구 | 상태는 이미 SQLite 기준(§15.1 시나리오 해시 정책, `ends_at` 절대시각, `phase_seq`). 재시작 시 만료 방 재계산·타이머 재등록이 Phase 2/3 구현 항목 |
| 11 | 개발 PC 종료 후에도 이용 가능 | 서버는 클라우드 VM에서 상시 실행 (`restart: unless-stopped`) |
| 12 | SQLite·비공개 시나리오 백업 문서화 | 후속 `docs/DEPLOY.md`에 절차 작성: SQLite `.backup`(온라인 백업)·시나리오 폴더 사본(암호화 저장 권장, **공개 저장소에 올리지 않음**)·복구 리허설 |
| 13 | 무료 한도 초과·과금 위험 검토 | 아래 17.4 |

### 17.3 QR코드 두 종류
1. **서비스 접속용 고정 QR** — `PUBLIC_BASE_URL` 루트(메인/방 만들기 화면)를 가리킨다. 변하지 않으므로 인쇄·고정 게시 가능.
2. **방 참가용 동적 QR** — 방 생성 시마다 달라지는 초대 링크(`PUBLIC_BASE_URL/r/<초대코드>` 형태 예정)를 가리킨다. 로비 화면에서 방장 화면에 표시.
- 두 QR 모두 클라이언트(브라우저)에서 URL 문자열로 생성하며 외부 QR 생성 서비스에 URL을 보내지 않는다. 초대 링크에는 개인 토큰·복구 코드를 넣지 않는다 (§15.4 유지).

### 17.4 무료 한도·과금 위험 (배포 전 검토 항목)
- Always Free 자원은 리전·계정 상태에 따라 달라질 수 있어 **배포 직전 공식 문서로 재확인**한다. 이 문서에 숫자를 확정해 적지 않는다.
- 위험 목록: ① 유료 계정(PAYG)로 전환 시 무료 범위 초과분 과금 ② 아웃바운드 트래픽 한도 ③ 유휴 인스턴스 회수 정책 ④ 인스턴스 용량 부족으로 생성 실패 ⑤ 증거 이미지·백업 보관 용량 ⑥ 도메인·인증서(무료 서비스 정책 변경).
- 완화 방침: 예산 알림 설정, 불필요한 리소스 미생성, 이미지 크기 제한, 정기 백업 파일 보관 개수 제한, 단일 VM 외 유료 관리형 서비스(DB·로드밸런서·LLM) 미사용.
- 체크는 후속 `docs/DEPLOY.md`에 "배포 전 체크리스트"로 옮긴다.

### 17.5 이 요구가 현재 설계에 미치는 영향 (Phase 1 변경 없음)
- 이미 반영됨: `SCENARIO_DIR`, `.dockerignore`의 비공개 폴더 제외, SQLite 단일 파일, 절대시각 타이머, 해시 기반 시나리오 고정.
- 후속 Phase에 추가: `PUBLIC_BASE_URL` 설정, 시작 시 복구 루틴, Caddy/compose 구성, 백업 스크립트·문서, 두 종류 QR UI.
- 설계 변경은 없다. Docker/클라우드는 이 환경에서 **미검증** 상태로 남는다.

---

## 18. 개발 환경 정책 — Docker 는 필수가 아니다 (변경 기록)

- 로컬 개발·테스트·운영 모두 **Docker 없이** 실행할 수 있어야 한다: 백엔드는 `python -m uvicorn`, 프런트엔드는 `npm run dev` / `npm run build`(Vite)를 직접 실행한다. 모든 기능과 테스트는 Docker 없이 통과해야 한다.
- Docker 설치를 요구하지 않는다. Docker 관련 미검증 사항은 Phase 완료 판단 기준에서 제외하며, 매 Phase 보고서에서 반복 보고하지 않는다.
- Dockerfile / Docker Compose 설계(§17 포함)는 **선택적 배포 수단**으로만 유지한다. 실제 클라우드 배포 단계에서 Docker 사용 여부를 결정한다. 이 정책은 §17 과 §16.5 의 Docker 관련 서술보다 우선한다.

---

## 19. 추가 요구사항 — 이미지 자산 · 장소 단위 조사 (검토 기록, 스키마 변경 없음)

> **상태: 검토·계획만 기록한다. schemaVersion 1(데이터 계약)은 변경하지 않았고, 승인 전까지 변경하지 않는다.**
> 이미지 제작은 별도 진행이며 개발은 본편 이미지·시나리오를 임의로 만들지 않는다. 테스트에는 EP.00과 합성 데이터만 쓴다.
> 상세 조사 시스템은 **Phase 3**, 이미지 UX는 **Phase 4**에서 구현한다. 진행 중인 Phase 2는 중단하지 않고 아래 "Phase 2 최소 준비"만 반영한다.

### 19.1 요구 요약
- 이미지 유형: 에피소드 포스터 / 사건 브리핑·범죄 현장 / 피해자 초상화 / 용의자 초상화 / 조사 장소 / 개별 증거 / 라운드별 스토리 전개 / 개인별 추가 정보(privateUpdates) / 진상·엔딩. 이미지는 장식이 아니라 **추리 자료**이므로 정확한 텍스트 설명(대체 텍스트·판독 텍스트)을 함께 제공해야 한다.
- 표시 UX(Phase 4): 모바일에서 충분한 크기, 터치 확대/축소(핀치·더블탭), 비율 유지, 중요한 부분이 잘리지 않게(contain), 로딩 실패 시 대체 텍스트, WebP 등 효율적 형식, **이미지 없는 시나리오도 정상 동작**. Hotspot(장소 이미지 위 증거 마커)은 확장 가능하게만 고려하고 MVP 필수 범위에서 제외.
- 공개 권한: 이미지 접근 권한 = 연결된 게임 데이터의 공개 조건과 동일.

| 이미지 | 열람 가능 시점 |
|---|---|
| 포스터 | 공개 |
| 용의자 초상화 | 역할 배정 이후 |
| 피해자 초상화·사건 현장 | 사건 브리핑 라운드 시작 이후 |
| 조사 장소 | 시나리오가 정한 공개 조건(해당 장소가 조사 가능해지는 라운드부터) |
| 증거 | 조사로 발견했거나 공용 증거함에 공개된 뒤 (+필수 증거 자동 공개) |
| 라운드 스토리 이미지 | 해당 라운드 시작 이후 |
| 개인별 추가 정보 이미지 | 해당 역할 + 지정 라운드 이후 본인만 |
| 진상·엔딩 이미지 | 최종 결과 공개(FINISHED) 이후 |

- 공개 전 이미지의 **경로·파일명·메타데이터·실제 파일**은 REST/WS 응답에 없어야 하고, 비공개 자산은 공개 URL·정적 서빙으로 접근할 수 없어야 한다.

### 19.2 schemaVersion 1 이 지원하는 이미지 필드 (현황, 코드 기준)
| 위치 | 필드 | 규칙 |
|---|---|---|
| `Scenario.poster` | 문자열 경로 | `public/` |
| `Location.image` | 문자열 경로 | `public/` |
| `Character.portrait`, `CharacterPatch.portrait` | 문자열 경로 | `public/` (용의자 초상화) |
| 증거 `type: image` → `content.asset` + `content.caption` | 문자열 경로 + 설명 | `private/` |

### 19.3 부족한 부분 (식별만 함)
1. **피해자 초상화**: 피해자를 나타내는 엔티티가 스키마에 없다 (`relationToVictim` 문자열만 있음).
2. **사건 브리핑·현장 이미지, 라운드별 스토리 이미지**: `Round` 에 이미지 필드가 없다.
3. **개인별 추가 정보 이미지**: `PrivateUpdate` 에 이미지 필드가 없다.
4. **진상·엔딩 이미지**: `Solution.endings` 가 `{캐릭터ID: 문자열}` 이라 이미지를 붙일 수 없고, 진상 이미지 필드도 없다.
5. **대체 텍스트·판독 텍스트**: 포스터·장소·초상화에는 설명 필드가 없고, 증거 이미지는 `caption` 하나뿐이다. 이미지가 추리 자료인 경우 "정확한 텍스트 데이터"(예: 사진 속 글자·수치) 필드가 별도로 필요하다.
6. **형식·크기 제한**: 현재 검증기는 확장자·용량 규칙이 없다 (WebP 허용, 최대 용량 등은 미정).
7. **Hotspot 확장 여지**: 장소 이미지 위 좌표·증거 연결 필드가 없다 (MVP 제외, 아래 확장 방안만 기록).
8. **공개 조건 표현**: 현재 `public/` 폴더 = "증거별 비밀이 아님"일 뿐 공개 시점을 표현하지 못한다. 시점은 **소유한 데이터의 공개 조건을 상속**하는 것으로 해결하고(19.5), 스키마에 별도 공개 조건 필드를 만들지 않는다.

### 19.4 스키마 변경안 (미적용 — 승인 필요)
모두 **선택(optional) 필드의 추가**라 기존 파일(EP.00 포함)은 그대로 유효하다. 다만 모델이 `extra="forbid"` 이므로 **새 필드를 쓴 시나리오는 구버전 검증기에서 거부**된다(역호환은 되고 전방 호환은 안 됨).
- 공통: 이미지 참조를 `{ "asset": "<경로>", "alt": "<대체 텍스트>", "transcript": "<판독 텍스트, 선택>" }` 형태의 `ImageRef` 로 통일. 기존 문자열 필드(`poster`, `image`, `portrait`)는 그대로 유지하고 각각 옆에 `posterAlt`/`imageAlt`/`portraitAlt` 를 추가하는 방식도 가능(기존 키 불변).
- `Scenario.victim`(선택): `{name, bio, portrait?, portraitAlt?}`.
- `Round.image`(선택, `ImageRef`): 브리핑·사건 현장·스토리 전개 이미지. 공개 시점 = 그 라운드 시작.
- `PrivateUpdate.image`(선택): 본인·지정 라운드 이후.
- `ImageContent`: `alt`, `transcript` 추가(선택). 기존 `caption` 유지.
- `Solution.truthImages: list[ImageRef]`(선택), `Solution.endingImages: dict[Id, ImageRef]`(선택). 공개 시점 = FINISHED.
- 검증기 추가 규칙: 확장자 허용 목록(png/jpg/jpeg/webp), 파일 크기 상한(경고/오류 기준 별도 협의), 이미지 있으면 `alt` 필수 권고(린트), 폴더 규칙(`public/`, `private/`) 유지, 이미지 없는 시나리오 허용(전 필드 선택).
- Hotspot(미적용, 확장 방안): `Location.hotspots: [{id, x, y(0~1 비율), evidenceIds[]}]`. 장소 조사 모델(19.6)과 호환되도록 증거는 항상 장소에 속하며 hotspot 은 표시 방식일 뿐 접근 권한을 바꾸지 않는다.

**호환성 영향 요약**: EP.00·기존 테스트 영향 없음(필드 추가만). `docs/*.schema.json`·가이드 자동 생성물은 갱신 필요, `PUBLIC_MANIFEST.sha256` 갱신(EP.00 파일을 바꿀 때만). **버전 정책 권고: `schemaVersion` 은 1 유지 + 추가 선택 필드 방식**(진행 중인 본편 제작과 충돌 최소). 단, 구버전 검증기가 새 필드를 거부하므로 본편 제작 쪽에는 "필드 추가 확정 시점"을 한 번에 공지하는 것이 안전하다.

### 19.5 이미지 공개 권한 설계 (스키마와 무관하게 적용 가능)
- **정적 서빙 금지**: `assets/**` 는 어떤 정적 경로로도 노출하지 않는다. 모든 이미지는 인증된 API 로만 제공한다.
- **불투명 ID**: 클라이언트는 파일 경로가 아니라 `assetId`(서버가 방·자산마다 HMAC 으로 만든 불투명 문자열) 또는 소유 데이터의 ID(예: `evidenceId`)로 요청한다. 경로·파일명은 어떤 JSON 에도 나오지 않고, 공개 전 자산은 **존재 자체가 응답에 없다**(`has_image` 같은 힌트도 공개 시점 이후에만).
- **단일 판정 함수**: `can_view_asset(conn, ctx, viewer, room, asset_ref)` 하나가 위 표의 규칙을 구현한다(Phase 2 에서 시그니처와 증거 이미지 규칙만 준비, 나머지는 거부). REST·WS 는 같은 함수를 쓴다.
- **응답 헤더**: `Content-Type` 은 확장자 허용 목록에서만, `X-Content-Type-Options: nosniff`, 공개 이전 가능성이 있는 자산은 `Cache-Control: private, no-store`(포스터만 공개 캐시 허용). 제공 시점에 경로를 다시 해석해 `is_relative_to`·`is_file` 재검증.
- 센티널 테스트: 공개 조건 전/후로 모든 응답·WS 메시지를 훑어 자산 파일명·경로 센티널이 없는지 확인(Phase 3/4 보안 에이전트 과제).

### 19.6 조사 시스템 변경 — 증거 카드 단위 → 장소 단위
**기본 방향**: 개별 증거를 몇 개 열 수 있는가가 아니라 **한 라운드에 플레이어가 조사할 장소를 몇 곳 고를 수 있는가**로 제한한다.

규칙(요청 사항 그대로):
- 횟수는 플레이어별·라운드별로 독립. 같은 장소를 여러 플레이어가 중복 조사 가능.
- 장소 선택을 **확정**하면 취소·변경 불가. 확정된 장소의 그 라운드 조사 가능 증거를 모두 열람(추가 차감 없음). 같은 라운드에서 같은 장소 재열람은 차감 없음. 선택하지 않은 장소의 증거는 조사 불가.
- 이전 라운드에서 발견한 증거는 계속 열람 가능. 이전에 조사한 장소도 새 라운드에서 다시 선택 가능(그 라운드의 기회 1회 사용). 새 라운드에 추가된 증거는 그 장소를 다시 조사해야 획득.
- 발견 증거 → 개인 증거함. 공용 증거함 공개는 선택, **공개한 증거는 삭제·회수 불가**. 필수 증거는 최종 토론 전에 자동 공개(기존 규칙 유지). **방장 추가 권한 없음.** 조사 횟수·접근 권한은 **서버**가 검증한다.
- 시나리오 설정: 장소 수·라운드별 가능 장소 수는 하드코딩하지 않고 시나리오/Variant 에서 설정. **기본값 라운드당 최대 2개 장소.**

**스키마 방안 비교** (현재 `investigation: {charges, locations}`; EP.00 은 `charges: 2`, 장소 2~3곳, 의미 = 증거 열람 횟수):

| 방안 | 내용 | 장점 | 단점 |
|---|---|---|---|
| **A. 필드 유지 + 단위 옵션 추가 (권고)** | `investigation.mode: "evidence" \| "location"` 선택 필드 추가, 기본값 `"evidence"`. `mode: "location"` 이면 `charges` 는 **조사 가능한 장소 수**를 뜻하고 생략 시 기본 2 (이 경우 `charges` 를 선택으로 완화). `roundPatches` 로 인원별 조정 가능 | EP.00·기존 데이터 100% 호환, 필드 의미 변경 없음, 변경 폭 최소, 라운드/인원별 설정이 이미 `roundPatches` 로 해결 | 한 필드가 모드에 따라 의미가 달라져 문서화 필요, 구버전 검증기는 `mode` 거부 |
| B. 장소 조사 전용 필드 추가 | `investigation.maxLocations` 추가, `charges` 는 유지(증거 모드 전용) | 의미가 명확 | `charges` 가 필수라 location 모드에서 무의미한 값이 남음, 두 필드의 상호 배제 검증 필요, 데이터가 장황 |
| C. schemaVersion 2 | 새 버전으로 조사 모델 재정의 | 가장 깔끔한 모델 | 본편 제작 중인 데이터와 마이그레이션 부담, EP.00 및 도구 전부 이중 지원, 승인된 "schemaVersion 1 확정" 방침과 충돌 |

**권고: 방안 A.** 전환 규칙: `mode` 가 없으면 현재와 동일하게 증거 모드로 동작(기존 시나리오 불변). EP.00 파일은 **수정하지 않는다**(데이터 계약·매니페스트 보호). 장소 모드는 합성 테스트 시나리오(테스트 폴더 복사본)로 검증한다. **승인 전에는 모델을 변경하지 않는다.**

**필요한 데이터 모델 변경(Phase 3, 스키마 시나리오와 별개의 DB 변경)**
- 새 테이블 `investigation_choices(room_id, player_id, round_id, location_id, created_at, UNIQUE(player_id, round_id, location_id))` — 확정된 장소 선택. 라운드별 선택 수 ≤ 한도는 같은 트랜잭션에서 검증.
- 기존 `investigations`(player, evidence_id, …)는 "발견한 증거" 기록으로 용도를 바꾸거나(장소 확정 시 그 라운드의 열람 가능 증거를 일괄 기록), `player_evidence` 로 대체. 증거 단위 UNIQUE(player_id, evidence_id)는 유지해 이전 라운드 발견분 보존.
- `shared_evidence` 변경 없음(삽입만, 삭제 금지).
- 순수 엔진: `engine/investigation.py`(선택 검증, 남은 선택 수, 새로 발견되는 증거 계산)를 추가하고 `rules.evidence_available` 을 "플레이어가 확정한 (라운드, 장소) 조합" 입력으로 확장. 상태 머신은 영향 없음.
- 멱등성: 장소 확정은 `requestId` 필수, 중복 요청은 재실행하지 않는다(§5 규약 재사용).

**기존 테스트·시나리오 영향**: EP.00·Phase 1 검증기·상태 머신 테스트는 영향 없음(방안 A 가 기본 모드를 유지하므로). 영향이 생기는 곳은 (1) 모델에 `mode` 를 추가할 때 생성되는 JSON Schema·가이드 갱신과 동기화 테스트, (2) Phase 3 에서 `rules.evidence_available`/investigations 사용 코드와 관련 테스트의 확장, (3) 증거 이미지 접근 판정(`can_view_asset`)이 "조사한 증거" 정의를 장소 기반으로 바꾸는 것뿐이다.

### 19.7 Phase 계획
| Phase | 이 요구사항과 관련된 작업 | 선행 승인 |
|---|---|---|
| **Phase 2 (현재, 최소 준비)** | 자산은 정적 서빙 금지·DTO 에 경로/메타 금지(계약 §7 에 이미 있음), `can_view_asset` 단일 판정 함수 자리 마련, 증거 이미지 엔드포인트가 그 함수를 통해 판정. 스키마·시나리오·EP.00 무변경 | 불필요 |
| **Phase 3 (추리 게임)** | 장소 단위 조사 엔진·API·DB(19.6), 개인/공용 증거함, 필수 증거 자동 공개, 서버 검증, 관련 테스트(동시 요청·멱등성·재접속). `mode` 와 이미지 필드를 도입하려면 **스키마 변경 승인(19.4/19.6 방안 선택) 선행** | 스키마 변경안 승인 |
| **Phase 4 (UI/UX)** | 이미지 표시 UX(확대·축소·비율 유지·대체 텍스트·로딩 실패 처리·WebP), 이미지 접근 규칙 전체(19.5 표) 구현·누출 테스트, Hotspot 은 확장 설계만 문서화(구현 제외) | 이미지 필드 스키마 확정 |

### 19.8 열린 결정 (사용자 승인 필요)
1. 조사 단위 스키마 방안: **A(권고) / B / C**.
2. 이미지 필드 추가 방식: `ImageRef` 통일 vs 기존 키 옆에 `...Alt` 추가. `schemaVersion` 은 1 유지(권고) vs 2.
3. 이미지 파일 크기 상한과 허용 형식(권고: png/jpg/webp, 1장당 상한은 별도 협의).
4. EP.00 은 현재 증거 모드로 유지(권고) vs 장소 모드로 이전(이 경우 EP.00 변경과 매니페스트 갱신 필요).

### 19.9 승인된 결정 (사용자 승인 반영)
**조사 단위 — A안 채택.**
- `investigation.mode: "evidence" | "location"`. **필드가 없는 기존 데이터의 기본 모드는 `"evidence"`** (EP.00 유지, 수정하지 않음). 본편 시나리오는 `mode: "location"` 을 쓰는 것을 기본으로 한다 — 호환을 위해 "필드 생략 = evidence" 규칙은 바꾸지 않으므로 본편 작성 가이드에서 `mode: "location"` 을 **명시**하도록 안내한다(결정 해석, 승인 보고서에 확인 요청).
- 장소 모드: `charges` 는 **조사할 수 있는 장소 수**, 생략 시 기본 2. 횟수·장소 수는 시나리오와 Variant(`roundPatches`)에서 설정.
- 장소 선택을 확정하면 취소·변경·횟수 복구 불가. 확정한 장소의 그 라운드 조사 가능 증거는 추가 차감 없이 모두 열람, 같은 라운드 재열람은 차감 없음. 다음 조사 라운드에 같은 장소를 다시 고르면 그 라운드 횟수 1회 사용.

**이미지 필드 — 선택 필드 추가 승인(필드명·구조는 Phase 3 설계 시 기존 Pydantic 모델과 일관되게 확정).**
승인된 항목: 피해자 초상화 / 사건 브리핑 이미지 / 전체 현장 배치도 / 장소 미리보기 이미지 / 장소 상세 이미지 / 라운드별 이미지 / privateUpdates 이미지 / 진상 공개 이미지 / 캐릭터별 엔딩 이미지 / 이미지 대체 텍스트 / 증거 판독 텍스트. 이미지가 없어도 시나리오는 정상 실행.

**접근 권한 (`can_view_asset` 중앙 관리, §19.5 보완).**
| 자산 | 열람 조건 |
|---|---|
| 전체 현장 배치도, 스포일러 없는 장소 **미리보기** | 조사 이전에도 열람 가능 |
| 장소 **상세** 이미지 | 해당 장소를 조사 확정한 이후(그 장소의 조사 권한을 획득) |
| 증거 이미지 | 해당 증거에 접근할 수 있는 참가자만 |
| privateUpdates 이미지 | 해당 역할 + 공개 라운드 조건 충족 |
| 진상·엔딩 이미지 | 결과 공개 이후만 |
- 경로·파일명으로 추리를 유추할 수 없어야 한다(불투명 `assetId`, 파일명 비노출). 비공개 자산 응답에 캐시 제어(`private, no-store`), 인증 없는 직접 URL 접근 차단.

**이미지 UX (Phase 4)**: 모바일 확대·축소, 원본 비율 유지, 중요 증거 잘림 방지, 전체 화면 열람, 지연 로딩, WebP·PNG·JPEG, 로딩 실패 시 대체 텍스트, 증거 판독 텍스트 제공. Hotspot 은 MVP 제외.

**Schema 호환성 — schemaVersion 1 유지 승인**(추가 필드가 모두 선택이고 EP.00 이 유효한 한). 구버전 검증기는 새 필드를 거부하므로 완전한 양방향 호환으로 보지 않는다. Phase 3 에서 확장할 때의 필수 작업:
1. 기존 시나리오(EP.00)가 신버전 검증기에서 그대로 유효함을 확인하는 호환 테스트, 기존 필드 의미 불변.
2. 진행 중 게임의 시나리오 해시 영향 검토: 해시는 `ResolvedVariant` 전체(기본값 포함)를 해싱하므로 **새 필드(기본값 포함)를 추가하면 모든 시나리오의 해시가 바뀐다.** 배포 시점에 진행 중인 방이 없도록 하거나, 해시 계산에서 기본값(None/빈 값)인 신규 필드를 제외하는 방식(기존 시나리오의 해시를 유지) 중 선택해야 한다 — Phase 3 설계 항목.
3. 스키마 변경 이력 기록(이 문서의 변경 이력 표), JSON Schema 자동 재생성, SCENARIO_GUIDE.md 갱신, 신규 필드 테스트, EP.00 회귀 테스트.
4. 필수 필드 변경이나 기존 의미 변경이 필요해지면 별도로 버전 변경을 검토한다.

**진행**: Phase 2 = 멀티플레이·권한 검증·재접속·QR 참여(현재 작업 유지). Phase 3 = 장소 단위 조사·증거함·관련 스키마 확장. Phase 4 = 이미지 표시·UX. 본편 시나리오와 실제 이미지는 별도 제작(개발 에이전트는 임의로 만들지 않음). **Phase 3 의 스키마 확장 완료 후 `scenario-authoring-kit` 을 최신 JSON Schema 2종·SCENARIO_GUIDE.md·합성 테스트 시나리오와 함께 다시 생성한다.**

**스키마 변경 이력**
| 날짜 | 버전 | 내용 |
|---|---|---|
| 2026-12-06 | 1 | Phase 1 확정 (변경 없음) |
| (Phase 3 예정) | 1 (선택 필드 추가) | `investigation.mode`, 이미지·대체 텍스트·판독 텍스트 필드 |

### 19.10 추가 결정 (사용자 확정)
- 조사 기본 모드 해석 확정: `mode` 생략 시 `evidence` 유지, EP.00 수정 금지, 신규 본편 시나리오는 `mode: "location"` 을 **명시**한다. 장소 모드의 기본 조사 횟수는 개인별 라운드당 **2회**이며 시나리오·Variant 에서 조정 가능. SCENARIO_GUIDE.md(Phase 3 갱신)에 이 규칙을 명시한다. 기존 데이터의 기본 동작은 바꾸지 않는다.
- 시나리오 해시: **Phase 3** 에서 해시 계산 방식과 호환 유지 방안을 비교·보고한다. 고려 사항: 의미가 같은 선택 필드·기본값 추가로 해시가 불필요하게 바뀌지 않을 것, 실제 내용 변경은 감지할 것, 진행 중인 게임의 역할·증거·정답이 바뀌지 않을 것, 기존 데이터 호환, 보안·정합성, 과도한 버전 관리 시스템 금지. **Phase 2 에서는 관련 코드를 변경하지 않는다.**

## 20. Phase 2 검증 기록

### 20.1 범위와 결과
방 생성/입장(QR·URL), 닉네임, 준비, 시작, 무작위 역할 배정, 개인 역할 조회, 토큰 세션, WebSocket 동기화(폴링 폴백·자동 재접속), 방장 관리·이양, 개인 복구 코드, 멱등성, DTO 기반 스포일러 차단, 위생 자동화를 구현했다. 계약은 `docs/PHASE2_CONTRACT.md`.

### 20.2 검증
- 백엔드 전체 `pytest tests`: 508건 수집, 506 통과, 1 xfail(아래 알려진 한계), 1 skip(Windows 심볼릭 링크 불가). 영역별: 기존 Phase 1 및 위생 195, API 58, 보안 모듈 32, 통합(QA) 62, 누출·보안 132, 실시간 29.
- 프런트엔드 `npm run build`(tsc 포함), `oxlint` 통과. `python tools/check_repo_hygiene.py` 통과. 스키마 동기화 검사 통과.
- 브라우저(모바일 375×812, 실제 uvicorn+Vite): 방 생성, 3명 입장 시 실시간 갱신, 준비·시작, 역할 카드(가림/보기), 방장 화면에 타인 역할 없음, 복구 코드 발급→복구(구 토큰 401, 코드 재사용 400)를 확인했다. 서버 재시작 재접속·폴링 폴백은 자동 테스트로만 확인했고 브라우저로는 확인하지 못했다. 실제 휴대폰은 확인하지 못했다.
- 독립 검증: 보안(F1–F11 재검증 포함)과 코드 리뷰를 구현자와 분리해 수행했다. 리뷰에서 BLOCKER·스포일러 유출은 없었다.

### 20.3 설계 변경과 이유
- `X-Forwarded-For`: 첫 값 → **가장 오른쪽 값**(클라이언트가 앞쪽 값을 위조해도 제한 키를 바꿀 수 없다). 프록시 1단 가정.
- 생성/참가 토큰은 `HMAC(SERVER_SECRET, requestId|playerId)` 파생값: 응답 본문·토큰을 저장하지 않고도 재전송 시 같은 토큰을 돌려준다.
- `/recover` 는 요청 본문에 requestId 가 없고, `seatNo` 범위 검사를 핸들러에서 해 모든 실패가 균일한 400 `invalid_recovery` 가 되도록 했다(방 존재 오라클 차단).
- 로비 점유 방지: IP당 열린 방 50개, 로비는 마지막 활동과 무관하게 생성 12시간 후 정리, 전체 500개 상한 유지.
- 닉네임: NFKC+casefold 중복 비교, 제어·서식·결합 표식·변이 선택자 거부.
- WebSocket 종료 코드(계약 외 추가): 4408 무응답, 4429 한도·속도 초과. IP당 30소켓/인증 전 10개(→ Phase 3 에서 60/20 으로 상향, §23), 플레이어당 5, 방당 12, 첫 메시지 1 KiB. 운영 시 uvicorn `--ws-max-size 4096` 권장.
- 클라이언트: 60초간 서버 메시지가 없으면 소켓을 교체하고, 화면 복귀 시 항상 상태를 한 번 조회한다. 복구 코드 발급 응답이 유실돼 재전송된 경우 새 요청으로 다시 발급한다.

### 20.4 알려진 한계와 남은 위험
- 제한기·스로틀·허브는 단일 프로세스 가정(다중 프로세스 시 공유 저장소 필요).
- 다른 문자(키릴 등)로 만든 동형 닉네임은 막지 않는다(UI에 좌석 번호 병기로 완화, 혼동 가능성 낮음). xfail 로 고정.
- 복구 요청은 멱등이 아니다(계약 규정). 응답이 유실되면 코드는 소모되고 좌석 접근이 막힌다. 다른 기기가 로그인 중이면 새 코드를 발급할 수 있다. 짧은 재시도 창 도입은 후속 검토.
- 방 나가기 재전송은 인증 실패(401)로 처리된다(프런트는 이를 '나감'으로 처리, 사용자 영향 없음).
- 소켓 IP 한도 초과는 accept 전 거절이라 클라이언트에는 4429 가 아니라 비정상 종료로 보인다(폴링으로 동작). 같은 IP 공유(통신사 NAT 등) 시 폴링으로 저하될 수 있다.
- 방장이 이미 오프라인인 방은 자동 이양되지 않는다(수동 이양만). 진행 중 방(RUNNING)은 Phase 2에서 끝나지 않으므로 정리 대상이 아니다.
- 시작된 방 링크에 닉네임 참가 폼이 함께 표시된다(서버가 거부, UX 개선 대상).
- pre-commit 훅은 설치 스크립트만 있고 설치되지 않았다. GitHub Actions 워크플로는 아직 GitHub 에서 실행된 적이 없다(미검증).
- 시나리오 해시 취약성(선택 필드 추가 시 모든 해시 변경)은 Phase 3 에서 비교·보고한다(§19.10). Phase 2 코드는 변경하지 않았다.

## 21. Phase 3 — 시나리오 해시 정책 (비교 및 결정)

### 21.1 현황 (분석)
`ResolvedVariant.hash = sha256(canonical JSON(model_dump(by_alias, exclude={"hash"})))`. `model_dump` 가 **기본값 필드까지 모두 포함**한다. 방은 `rooms.scenario_hash` 로 시나리오를 고정하고, 시작 시·서버 재시작 시 해시가 다르면 방을 `ABORTED` 로 만든다. 선택 필드(기본값 있음)를 모델에 하나 추가하면 **내용이 같은 모든 시나리오의 해시가 바뀌어** 진행 중인 방이 전부 중단된다. (측정: EP.00 의 4·5·6인 해시는 `exclude_defaults` 로 계산한 값과 모두 다르다 = 기본값이 해시에 들어 있다.)

### 21.2 대안 비교
| 기준 | ① 현행 (기본값 포함 전체) | ② 기본값 생략 정규 JSON (`exclude_defaults`) | ③ 원본 파일 바이트 해시 | ④ DB 에 시나리오 스냅숏 고정 | ⑤ 게임/표현 분리 해시 |
|---|---|---|---|---|---|
| 기본값 필드 추가 시 기존 해시 | 전부 변경 (중단) | **불변** | 불변 | 해당 없음 | 불변(표현 필드만) |
| 실제 내용 변경 감지 | 감지 | **감지** | 감지(서식만 바뀌어도 오탐) | 변경 자체가 무의미 | 표현 변경을 놓침 |
| 진행 중 내용 불변 | 보장(중단으로) | **보장(중단으로)** | 보장(오탐 많음) | 완전 보장 | 부분 보장 |
| 이미지 변경 영향 | 경로 변경만 감지 | 경로 변경만 감지(바이트 미포함) | 이미지 무관 | 파일 바이트는 별개 | 이미지 무시 |
| 서버 재시작 복구 | 파일 필요 | 파일 필요 | 파일 필요 | 파일 불필요 | 파일 필요 |
| 기존 시나리오 호환 | — | 해시 값은 바뀌나 이후 안정 | 불변 | 마이그레이션 필요 | 값 변경 |
| 보안 | 정답이 DB 에 없음 | 정답이 DB 에 없음 | 정답이 DB 에 없음 | **정답·역할이 DB 에 저장됨** (Phase 1 정책 위반) | 정답이 DB 에 없음 |
| 구현 복잡도 | 현재 | 매우 낮음(덤프 옵션 1개) | 낮음 | 높음 | 높음(분류 기준 관리) |

### 21.3 결정: ② 기본값 생략 정규 JSON
- 새 선택 필드를 기본값과 함께 추가해도 그 필드를 쓰지 않은 기존 시나리오의 해시는 바뀌지 않는다. 필드를 **기본값과 같은 값으로 명시**해도 생략과 같은 해시다(의미가 같으므로 의도된 동작).
- 내용(역할·증거·정답·라운드·이미지 경로·대체 텍스트)이 바뀌면 해시가 바뀐다. ⑤처럼 일부를 무시하지 않는다.
- **규칙: 기존 필드의 기본값은 바꾸지 않는다.** 바꾸면 해시가 못 잡는다. 기본값을 바꿔야 하면 새 필드를 추가한다. (테스트로 고정: 알려진 기본값 스냅숏.)
- 해시 문자열은 `h2:` 접두사를 붙여 구방식(64자 hex)과 구분한다.
- **이미지 파일의 바이트는 해시에 넣지 않는다.** 경로가 바뀌면 감지되고, 같은 경로의 파일을 교체하면 진행 중 방에도 즉시 반영된다(내용이 아닌 표현 변경으로 취급). 바이트까지 포함하면 이미지 수정 한 번에 진행 중인 모든 방이 중단되기 때문이다. 배포 절차에서 게임 중 이미지 교체를 피한다.
- 호환: `h2:` 접두사가 없는 구 해시의 방 중 **LOBBY** 는 진행 내용이 없으므로 시작 시 현재 해시로 다시 고정한다. 구 해시의 **RUNNING/RESULT** 방(Phase 2 에는 진행 기능이 없어 실사용 없음)은 중단한다.
- 정식 범위를 넘는 데이터 계약 변경이 아니다(해시 계산은 내부 구현). 별도 검토 요청 사항 없음.

## 22. Phase 3 추가 요구사항 — 개인 증거보드 · 추리 메모 · 임시 지목 (사용자 확정)

### 22.1 기능
- **증거보드**: 내가 확보한 전체 증거(제목·상세·발견 장소·획득 라운드·이미지·공개 여부), 개인 별표(추가/해제), 공용 증거함 공개(회수 불가), 전체/중요(별표)/공개 필터와 검색. 공용 증거함 증거도 열람하고 개인적으로 별표할 수 있다. 별표는 **플레이어 본인의 판단만** 나타내며 증거의 실제 중요도·내부 유형은 표시하지 않는다.
- **개인 추리 메모**: 자동 저장, 새로고침·재접속·서버 재시작·복구 코드 사용 후에도 복원. 길이 4,000자 제한, 제어 문자(탭·줄바꿈 제외) 거부, 저장 요청 제한(플레이어당 분당 60회), 일반 텍스트로만 저장·렌더링(XSS 방어: 서버는 JSON 으로만 반환, 클라이언트는 텍스트 노드로만 표시).
- **개인 임시 지목**: 게임 중 자유롭게 변경/보류. 다른 참가자·방장에게 비공개. **최종 투표에 반영되지 않으며** 최종 투표는 별도의 명시적 제출(`/vote`)만 사용한다.

### 22.2 저장·권한 설계
- 별도 테이블 `player_board`(메모·메모 리비전·임시 지목), `evidence_stars`(별표). 공식 증거(`investigations`/`shared_evidence`)·진행 상태·정답과 분리. 방/플레이어 삭제 시 CASCADE 로 삭제(방 정리 정책과 동일).
- 플레이어 id 로 격리하므로 복구 코드로 토큰이 바뀌어도 같은 기록이 유지되고, DB 에 있으므로 서버 재시작 후에도 유지된다.
- 개인 기록은 **WebSocket·`GET /state` 에 포함하지 않는다**. 본인 토큰으로 `GET /rooms/{code}/me/board` 로만 조회하고, 쓰기 응답도 본인 `BoardDTO` 뿐이다. 이 값들은 `rooms.version` 을 올리거나 다른 참가자에게 알림을 보내지 않는다.
- 방장에게 어떤 열람 권한도 없다. 메모 내용은 로그·이벤트에 남기지 않는다(ID·길이도 남기지 않는다).
- 메모 동시 저장: 낙관적 동시성(`baseRev`). 리비전이 다르면 409 `note_conflict` 와 현재 값을 돌려주고, 같은 내용의 재전송은 리비전을 올리지 않는다(멱등).

### 22.3 범위 밖
증거 연결 그래프, 자유 배치 보드, AI 추리 추천·자동 정답 분석. 공식 아트 스타일 등 시각 완성도는 Phase 4.

## 23. Phase 3 검증 기록

### 23.1 구현 범위와 설계 변경
- 서버 권위 상태 머신(`engine/machine.py`, `phase_seq` CAS, 절대 `ends_at`)과 자동 MC, 라운드·타이머·준비 기반 진행, 일시정지(방장 전용, 방당 `max_pauses`, `pause_max_sec` 후 자동 재개), 역할·라운드별 개인 정보, 장소 기반 조사(location 모드, 기본 `charges`=2, 확정·같은 라운드 재열람 무료·이후 라운드 재선택 1회 소모)와 기존 증거 모드, 개인·공용 증거함, 선택 공개(회수 불가)와 필수 증거 자동 공개, 비밀 투표·동률 재투표·기권, 결과 4단계 공개, 재접속·서버 재시작 복구, 개인 증거보드(§22).
- 해시: `h2:` + 기본값 생략 정규 JSON (§21). `Investigation.charges` 기본값은 모드에 따라 location=2, evidence 는 명시 필수.
- 이미지: 선택 필드 11개 구체화(schemaVersion 1 유지). 모든 이미지는 `can_view_asset` 단일 판정을 거치는 인증 라우트로만 나간다.
- Phase 2 이월: 시작된 방의 가입 폼 숨김, 방장 오프라인 시 위임과 진행 독립, 복구 응답 유실 안전 처리(120초 재전송 창), 같은 공인 IP 6인, 일시적 중복 연결, XFF 신뢰 경계(`TRUSTED_PROXY_HOPS`, `docs/DEPLOYMENT_NOTES.md`), pre-commit 훅 설치. IP당 소켓 한도는 60/인증 전 20으로 상향, 무응답 소켓 정리 코드 4410 추가.
- 독립 리뷰·보안 검증 후 수정: `build_vote`/`POST /vote` 의 `vote_round` 0 방어, 투표 화면의 이전 라운드 선택 초기화, JSON 응답 `X-Content-Type-Options: nosniff`, 자동 공개 증거 순서를 방별 섞기 키로 정렬, SCENARIO_GUIDE 에 ID 이름 규칙 추가.

### 23.2 검증
- 백엔드 e2e(QA, `tests/e2e`): 114 통과 — 4/5/6인 전체 게임(15+9), 동시성, 재시작, 방장·일시정지, 재접속·폴링, 투표, 동일 IP, 개인 보드(14항목), 증거 배치.
- 보안(`tests/leak`): 196 통과, 알려진 한계 xfail(동형 문자 닉네임 등). 합성 시나리오로 모든 응답·WS 프레임·오류·로그·이미지에 대한 누출 스캐너, 변이 대조군, 권한 매트릭스, 악성 본문, ref 위조, 재전송, 이미지 경로 공격.
- 실서버 확인(브라우저, 모바일 뷰포트 375×812 + 봇): 로비→시작→조사→일시정지(조사 버튼 비활성)→재개→확정 단계→동률 재투표→결과·진상 공개, 새로고침 복구, 메모 저장·XSS 문자열 평문 표시.

### 23.3 알려진 한계·잔여 위험
- 게임 쓰기 API(조사·공개·준비·투표)에는 플레이어별 속도 제한이 없다(보드 쓰기만 분당 60회). 인증된 사용자의 증폭·DB 증가 위험(LOW).
- (해소됨, §24) 조기 진행은 접속 여부와 무관하게 착석한 전원의 동의를 요구한다. 접속이 끊긴 참가자가 있으면 조기 진행은 막히고 타이머로만 진행된다.
- 일시정지 중 서버가 길게 꺼지면 재시작 유예 없이 다음 틱에 자동 재개될 수 있다.
- 개인 정보(`privateUpdates`) ID 는 소유자에게 원본 ID 로 나간다. 저작 시 이름에 정답을 암시하지 말 것(SCENARIO_GUIDE).
- 단일 프로세스 전제, 진짜 기기(모바일) 실측·프런트엔드 단위 테스트·GitHub CI 실행 없음, 실제 ticker 루프·uvicorn 하의 e2e 는 미검증, 서로 다른 문자(키릴 등) 닉네임 위장은 출시 전 개선 항목.
- 이번 Phase 에서 수동으로 확인하지 못한 UI: 장소 조사 성공 후 개인 증거함 채움, 별표·공개 버튼, 임시 지목 저장 화면.

## 24. Phase 3 추가 요구사항 — 전원 동의 기반 라운드 조기 진행 (사용자 확정)

### 24.1 원칙
- 각 라운드의 제한 시간은 **최대 진행 시간**이다. 시간이 남아 있어도 **착석한 참가자 전원**이 진행에 동의하면 즉시 다음 단계로 전환한다.
- 방장 단독 강제 진행 없음, 과반수 종료 없음, 범인·일반 용의자 동일 권한. **접속이 끊긴 참가자를 자동 동의로 치지 않는다**(그러면 조기 진행이 막히고 타이머로 진행). 일시정지 중에는 전원 동의·타이머 전환 모두 차단.
- 비밀 투표에는 동의 버튼이 없다. 모든 참가자의 유효한 제출(기권 포함)이 끝나면 즉시 마감한다(기존 `all_voted`).
- 필수 증거 공개·`privateUpdates`·필수 상태 전이는 조기 진행에서도 같은 코드 경로(`_perform('advance')` → `_reveal_mandatory`)를 타므로 생략되지 않는다. 미사용 조사 기회는 이월되지 않으며, 조사 기회가 남은 참가자가 동의하려 하면 UI 가 사용할 수 없게 됨을 안내한다.

### 24.2 설계 — 새 상태 머신 없이 기존 구조 재사용
- 기존 라운드 `advance.mode = all_ready`(시나리오가 **라운드별로** 조기 진행 허용 여부를 정한다. `timer` 라운드는 동의 불가)와 `players.round_ready_index`(동의한 라운드 인덱스, -1=없음)를 그대로 쓴다. **스키마·시나리오 형식 변경 없음.**
- `machine.advance_reason(ready, seated)`: 전원 동의(`seated ⊆ ready`)면 `all_ready`, 아니면 시간 만료 시 `timer`. 전이는 기존 `ensure_current`/티커의 단일 경로(`BEGIN IMMEDIATE` + `phase_seq` CAS)에서만 일어나므로 타이머 만료와 전원 동의가 동시에 와도 한 번만 전환된다.
- API: `POST /rooms/{code}/round/ready`(동의), `POST /rooms/{code}/round/unready`(취소, 전환 전까지). 본문 `{requestId, roundIndex}` (**`roundIndex` 필수**: 누락·형식 오류 422, 현재 라운드와 다르면 409 `stale_round` — 이전 라운드의 지연 요청 차단), 일시정지 중 409 `paused`, 같은 요청 재전송은 멱등(`duplicate:true`).
- 동의 상태는 DB 에 있어 재접속·서버 재시작 후에도 유지되고, 다음 라운드 인덱스가 바뀌면 자동으로 초기화된다. 상태 DTO `roundReady = {you, count, total, members:[{characterId, ready, connected}]}`(모든 착석자 기준, WS·폴링 동일). 동의 여부는 공개 정보이며 역할·범인과 무관하다.

### 24.3 UI (최소, 아트 스타일은 Phase 4)
현재 라운드 이름·남은 시간(기존), 동의 인원, 참가자별 동의 상태(접속 끊김 표시), "다음 단계로 진행 동의"·"동의 취소" 버튼, 전원 동의 안내, 조사 기회 미이월 안내.

### 24.4 검증
`backend/tests/e2e/test_round_consent.py`(요구 13.6 항목별) 와 갱신된 엔진·게임 테스트. 
**최종 전체 회귀(§13 반영 후): `pytest backend/tests` 1161 통과 / 1 건너뜀 / 2 xfail (동형 문자 닉네임, 게임 쓰기 속도 제한 미구현), exit 0.** 프런트엔드 `npm run build`·`npm run lint`, `check_repo_hygiene`, `schema --check` 통과. `test_round_consent.py` 85개 통과(roundIndex 누락·불일치, 만료와 마지막 동의 경합, 취소와 전원 동의 경합, 필수 증거·privateUpdates 동일성, 일시정지, 재시작 복원, 방장 단독 불가 등). 라이브 브라우저에서 동의 3/4 → 취소 2/4 → 재동의 전환 확인.

## 25. Phase 4 — 백엔드 하드닝 기록

### 25.1 게임 쓰기 속도 제한 (플레이어 단위)
- 대상: 조사·증거 공개·`round/ready`·`round/unready`·`vote`·`pause`·`resume`. 키는 **플레이어(토큰이 가리키는 player_id)** 이고 IP 가 아니다. 같은 공인 IP(가정·카페·학교 NAT)의 6명은 서로의 한도를 쓰지 않는다. 슬라이딩 윈도 60초, 기본 **분당 90회**(`Settings.game_write_limit_per_min`, 환경변수 `GAME_WRITE_LIMIT_PER_MIN`). 정상 플레이는 라운드당 한 자리 수 요청이다.
- 초과 시 서비스 호출 전에 `429 {"error":{"code":"rate_limited",...}}` + `Retry-After`(초). 새 `requestId` 요청은 성공·오류 모두 1회로 센다(잘못된 요청이나 같은 동의를 새 ID 로 반복하는 연타도 제한).
- **멱등 재전송**(이미 기록된 `requestId`)은 소모하지 않고 한도 초과 중에도 막지 않는다. 근거: 저장된 결과를 돌려줄 뿐 상태를 바꾸지 않아 `GET /state` 와 같은 비용이고, 네트워크 재시도가 정상 플레이를 429 로 막으면 안 된다. 새 ID 를 쓰는 우회는 위 규칙으로 센다. 재전송 면제는 **요청 지문(fingerprint)이 같을 때만**이다: 성공한 `requestId` 를 재사용하며 본문만 바꾸면 면제되지 않고 한도에 센다(서비스는 기존대로 409 `idempotency_key_reuse`). 한도 확인과 기록은 락 안에서 한 번에 한다(`SlidingLimiter.acquire`).
- 보드 쓰기(메모·별·지목, 분당 60)는 **별도 버킷**이다(자동 저장 때문에 게임 행동이 막히거나 그 반대가 되지 않게). 둘 다 플레이어 단위, 429 형식 동일.
- 이전 xfail 은 `requestId` 없이 POST 해 항상 422 였기 때문에 제한기가 있어도 통과할 수 없는 테스트였다. 새 테스트는 조사 라운드에서 새 `requestId` 로 한도까지 쏴 429·`Retry-After`·타 플레이어 무영향·창 이동 후 회복을 검증한다.

### 25.2 일시정지 중 서버 장기 중단 정책
- 결정: 복구(`recover_rooms`) 시 일시정지 방은 **`paused_at = 지금`** 으로 재설정해 `pause_max_sec` 을 재시작 시점부터 다시 세고, `paused_remaining_ms` 는 최소 `restart_grace_sec` 로 올린다(진행 중 방의 `ends_at` 보호와 같다). 이벤트 `restart_pause_extended`.
- 근거: (1) 구 동작은 중단이 `pause_max_sec` 보다 길면 첫 tick 에 자동 재개되어, 아무도 돌아오기 전에 타이머가 흐른다. (2) 중단은 플레이어·방장 탓이 아니다. (3) 영구 유지는 방장이 돌아오지 않으면 방이 멈추는 문제를 되살린다(상한이 재시작부터 다시 세므로 최악의 경우에도 `pause_max_sec` 뒤 자동 재개). 새 상태·스키마 변경 없음.
- 테스트: `tests/game/test_recovery.py`(단위), `tests/realserver`(kill -9 후 재시작, 구 정책이면 0.2초 안에 재개).

### 25.3 그 밖의 변경
- **개인 정보 ID 비노출**: `role.privateUpdates[].id` 와 `assets/pu/<key>` 의 key 는 방별 불투명 ref(`u`+HMAC 16hex). 원본 ID 로는 열리지 않는다(`services/refs.py`).
- **닉네임 동형 문자**: `nick_key` 가 NFKC → (대문자 유사 문자 접기, casefold 전) → casefold → 소문자 유사 문자 접기 순으로 키릴·그리스·라틴 확장의 라틴 유사 문자를 접는다(대문자 `В Т М Н Β Τ Ζ Η Ν Υ` 도 포함, 부정확한 `ς→c`·`ґ→r` 매핑은 제거). 한글은 접지 않는다. `nick_key` 는 라틴 내부 혼동(l/I/1, 0/O)을 접지 않으며, 이는 Phase 5 의 보조 키(§26.3)가 본다. 키릴·그리스 단독 이름(`Ольга`, `Σοφία`)은 허용.
- **공개 포스터**: `GET /api/scenarios/{id}` (목록과 같은 DTO), `GET /api/scenarios/{id}/poster`(`assets/public/` 의 이미지 파일만, 인증 불필요, `Cache-Control: public, max-age=3600`, 없으면 404). DTO 에 `hasPoster`(경로 없음).
- **용의자 초상화**: `state.players[].portrait`(시작 후, 초상화가 있을 때만) 와 `assets/portrait/<ref>`(방별 불투명 ref, 시작 후 방 참가자만, 균일 404·no-store·nosniff).
- 설정 환경변수 추가: `PAUSE_MAX_SEC`, `RESTART_GRACE_SEC`, `TICKER_INTERVAL_MS`, `GAME_WRITE_LIMIT_PER_MIN` (실서버 테스트와 운영 조정용).

- **경로 제어 문자**: `/api` 경로에 개행 등 제어 문자가 있으면(예: `/assets/victim%0a`) 라우팅 전에 `404 not_found`(앱의 일반 404 와 같은 본문). Starlette 라우트 정규식의 `$` 가 끝 개행을 무시하던 별칭을 막는다. 키·ref 정규식은 `\Z` 로 엄격히.

### 25.3a 만료·삭제된 방과 인증 오류의 구분 (Phase 5 확인, 코드 변경 없음)
- `GET /api/rooms/{code}/state`: 없는 방·정리(purge)된 방·다른 방 토큰·잘못된 토큰은 **모두 `401 unauthorized`**(방 존재 여부를 숨기려 404 를 쓰지 않는다). WS 는 닫기 코드 `4401`(인증 실패)/`4001`(폐기).
- 클라이언트는 저장된 토큰으로 401 을 받으면 공개 조회 `GET /api/rooms/{code}/preview` 를 **1회** 호출해 구분한다.
  - `404 room_not_found` → 방이 만료·삭제됨.
  - `200` → 방은 있고 이 기기의 입장 정보가 무효(복구 코드 사용, 다른 탭에서 로비 퇴장 등).
  - `429`·5xx·네트워크 오류 → 판단 불가(일반 안내). 404 조회는 IP 당 실패 제한에 센다: 10분 안의 실패가 30회를 **초과**하면 차단하므로 31번째까지는 404, 32번째 요청부터 429 다(`security/throttle.py`, Phase 2 계약과 같음).
- 정리 시점: 로비는 마지막 변경 후 6시간 **또는** 생성 후 12시간, `FINISHED`/`ABORTED` 는 마지막 변경 후 24시간이 지나면 대상이 된다. `RUNNING`/`RESULT` 는 정리하지 않는다. 정리는 타이머가 아니라 **누군가 새 방을 만들 때** 실행되므로 대상이 된 방도 그때까지는 `200` 이다. 정리 전의 종료·중단 방은 `200` 과 `status` 로 알린다.
- 테스트: `tests/api/test_phase5.py::test_401_is_distinguishable_with_one_preview_call`.

### 25.4 실서버 E2E (`backend/tests/realserver/`)
서브프로세스 uvicorn(`--ws-max-size 4096`, 임시 DB, 빈 포트, `SCENARIO_DIR`=합성 시나리오의 5초/600초 변형) + httpx + `websockets`(uvicorn[standard] 가 이미 설치, 새 의존성 없음). 4/5/6인·동률 재투표 게임 동시 진행, 실제 ticker 타이머 만료, 전원 동의·취소·stale, 장소 조사 한도, 증거·이미지 접근, 재접속·소켓 한도·잘못된 토큰·초과 프레임, 폴링 폴백, 일시정지, kill 후 재시작 복구(진행·일시정지·타이머 유예), 같은 IP 6인 WS·플레이어별 429, 응답·푸시 센티널/원본 ID 누출 검사. 실행 약 2분.

## 26. Phase 5 — 통합 검증에서의 백엔드 변경

### 26.1 시나리오 파일이 바뀐 방 (D-11)
- 제목은 공개 정보이므로 `state.room.scenarioTitle` 은 고정 해시와 관계없이 패키지가 있으면 현재 제목을 쓴다(`preview` 와 동일). 패키지가 없거나 검증에 실패하면 id.
- 역할·증거·라운드 등 **내용**은 지금처럼 고정 해시가 같을 때만 읽는다.
- 해시가 바뀐 **로비** 방: 재시작해도 `LOBBY` 로 남고 입장·준비는 되며, 시작은 `409 scenario_changed`("새 방을 만들어 주세요")로 거절된다. `canStart` 는 인원·준비만 본다(버튼을 눌러야 이유가 안내된다). 파일을 되돌리면 시작할 수 있다. §21 의 "시작 시 ABORTED" 서술은 시나리오·인원 구성이 **없어진** 경우에만 해당한다.

### 26.2 헬스 체크·로그
- `GET /api/health`: DB 의 `rooms` 테이블을 읽어 보고 `200 {"ok":true}`, 실패하면 `503 {"error":{"code":"unavailable",...}}`. 인증 없음, 버전·경로·방 수 없음. `HEAD` 는 지원하지 않는다. 읽기만 확인하므로 디스크 가득 참 같은 **쓰기** 불능은 잡지 못한다.
- `LOG_LEVEL`(기본 `INFO`): 앱 로거 `crimefile` 에만 적용한다. 접근 로그·서버 로그는 uvicorn 옵션이 정한다.
- **배포 기본: `uvicorn ... --no-access-log --log-level warning`**. 접근 로그와 INFO 의 WebSocket 접속 줄에는 방 코드가 든 경로가 남는다.
- 처리되지 않은 `/api` 예외는 종류와 파일:줄만 기록하고 다시 던지지 않는다(예외 메시지에 입력값·시나리오 내용이 들어갈 수 있다).
- uvicorn `--log-level debug|trace` 에서 websockets 가 남기던 WS 프레임 줄(인증 토큰 일부·상태 내용)은 앱이 버린다. 필터는 라이브러리의 로그 형식(`< `/`> ` 로 시작)에 의존하므로 운영에서 `debug`·`trace` 를 쓰지 않는다.
- 접근 로그를 켜면 클라이언트 IP, 방 코드가 든 경로, 방별 불투명 asset ref 가 남는다(토큰은 헤더·WS 프레임이라 남지 않는다). 접근 기록은 프록시가 방 코드를 가려 남긴다(`docs/DEPLOYMENT_NOTES.md`).

### 26.3 닉네임 혼동 문자
- 방 안 **중복 판정에만** 보조 키 `nick_skeleton` 을 추가했다: 대문자 `I`·소문자 `l`·숫자 `1`·`|`(키릴/그리스 대문자 I 포함)를 하나로, 숫자 `0` 과 문자 `O` 를 하나로 접는다. 저장·표시 값, 스키마, 복구(좌석 번호 기준)는 그대로이고 이미 저장된 이름에는 영향이 없다.
- 닮은 글자로만 된 이름(`l1I`, `O0`)은 접지 않는다. 소문자 `i`, 대문자 `L` 은 모양이 달라 넣지 않는다.
- **남는 한계(의도)**: `rn`/`m`, `vv`/`w` 같은 여러 글자 조합(정상 이름 오탐 위험), 소형 대문자·IPA 등 표 밖의 문자, 닮은 글자로만 된 이름끼리(`lol`/`IoI`), 한글 자모·문자와 라틴의 닮음(`ㅇㅇ`/`oo`), 띄어쓰기 차이(`Bob`/`B ob`), 끝의 문장부호. 화면의 좌석 번호 병기가 마지막 구분 수단이다.

### 26.4 일시 장애와 재시도
- DB 잠금(대기 5초 초과)은 `503 server_busy` + `Retry-After: 1`. 이전에는 500 이었다. 복구(`/recover`)는 잠금을 "틀린 코드"(400, 실패 횟수 누적)로 처리하던 것을 503 으로 바꿨다.
- WS 상태 생성이 실패하면 0.5·1·2초 뒤 다시 시도한다(이전에는 그 갱신이 사라졌다).
- **같은 `requestId` 재전송은 5xx·네트워크 오류 뒤에 안전하다**(커밋 전 실패면 실행, 커밋 후 실패면 `duplicate:true`; 멱등 기록은 DB 에 있어 재시작 후에도 유효, 24시간 보관). 예외: 로비 `leave` 가 반영된 뒤의 재전송은 `401`(= 이미 나감). `me/recovery-code` 가 반영된 뒤의 재전송은 코드를 다시 주지 않는다(새 `requestId` 로 재발급). `/recover` 는 `requestId` 없이 같은 코드를 120초 안에 다시 보낸다. 개인 보드 쓰기는 값 자체로 멱등이다.
- **새 `requestId`** 로 다시 보내면 `POST /rooms` 는 방이 하나 더 생기고, `join` 은 앞 요청이 이미 반영된 경우 `409 nickname_taken` 이 된다. 따라서 자동·수동 재시도는 처음의 `requestId` 를 유지해야 한다.

### 26.5 이미지 파일 검증 (C-1)
- 검증기는 자산 API 가 서빙하는 형식(`scenario/assets.py:IMAGE_TYPES`, 포스터 API 와 공용)만 허용하고, 파일 내용의 서명·0바이트·잘림(PNG IEND, JPEG 스캔 뒤 EOI, WebP RIFF 길이)·크기(5 MiB 초과 경고, 25 MiB 초과 오류)를 본다. §19 의 "상한 별도 협의" 항목은 이 값으로 정해졌다.
- 표준 라이브러리만 쓰며 디코딩하지 않는다. 끝 표식이 있는데 중간 데이터가 깨진 파일, 매우 큰 해상도(압축률이 높아 용량은 작은 경우)는 잡지 못한다.
- 검사는 시나리오 로드 시에만 한다. 로드 뒤에 파일을 바꾸면 다시 검사하지 않는다.

### 26.6 동시 방 부하와 권장 규모
- **원인**: 6인 방 10개(`syn-bulk`)에서 쓰기 p99 5.5초·503 `server_busy` 가 났다. 계측하면 트랜잭션 본문은 p50 9ms·p95 24ms, 커밋 p50 3ms 로 짧고(상태 생성은 트랜잭션 밖) 대기만 p99 3.8초였다. SQLite 의 busy 대기가 잠들었다 다시 시도하는 방식이라 몰릴 때 일부 요청이 계속 밀린 것이다.
- **조치**: 프로세스 안의 쓰기 잠금(`AppContext.writer`)으로 `BEGIN IMMEDIATE`~`COMMIT` 을 한 줄로 세운다. 트랜잭션 내용·권한 검사·알림 순서는 같고, 다른 프로세스의 잠금은 지금처럼 SQLite 가 기다린다(이 경우 최악 대기는 앞 쓰기 대기 + DB 대기). **단일 프로세스 전제**다.
- **결과**(같은 개발 PC, 논리 CPU 6, Caddy 경유, `tools/ops/measure_resources.py`, 10방 60명 전원 완주):

| 시나리오 | 쓰기 p50 / p95 / p99 (전 → 후) | 503 |
|---|---|---|
| `syn-bulk` | 149 / 2503 / 5565ms → 371 / 706 / 791ms | 16 → 0 |
| `syn-hires` | 80 / 351 / 2218ms → 90 / 343 / 412ms | 0 → 0 |

  꼬리 지연이 줄고 중앙값은 `syn-bulk` 에서 늘었다(모두가 차례대로 기다린다).
- `syn-hires` 의 409(`not_ready_stage`·`stale_round`)는 서버 결함이 아니다. 부하 생성기가 이미지를 모두 받은 뒤 "완료"를 보내, 15초짜리 첫 라운드가 타이머로 넘어간 뒤 도착했다.
- **권장: 동시에 진행하는 6인 방 5개(30명) 이하.** 10개는 위 PC 에서 오류 없이 완주했지만 앱 CPU 평균이 코어 하나에 가깝고(`syn-bulk` 95%) 파이썬 프로세스 하나라 코어를 늘려도 크게 늘지 않는다. 1 vCPU 저가 서버에서는 측정하지 않았다. 시험 라운드가 실제보다 훨씬 짧아 부하는 더 몰린 조건이다.
- 남은 비용은 변경마다 방 전원의 상태를 다시 만드는 것(장문 시나리오는 프레임당 약 200KB)이다. 줄이려면 상태 분할·캐시 같은 구조 변경이 필요해 Phase 5 에서는 하지 않았다.

## 27. Phase 6 — 신규 시나리오 정책 (사용자 승인)

API·DTO 는 `docs/PHASE6_CONTRACT.md` 가 기준이다.

- **27.1 조사 요청의 라운드 고정.** `investigate` 는 `roundIndex` 가 필수이고, 현재 라운드와 다르면 단계 검사보다 먼저 `409 stale_round`. 멱등 확인은 그보다 앞이라 이미 처리된 요청의 재전송은 duplicate 로 응답한다. 조사 라운드가 연달아 있어도 지연 요청이 다음 라운드 기회를 쓰지 않는다.
- **27.2 사건 기록.** `state.caseFile` 은 시작 후에만, 현재 라운드까지의 `mcText` 와 공개 라운드에 도달한 `caseRecords` 만 담는다.
- **27.3 종료 후 공개.** 새 상태를 만들지 않고 `FINISHED` 를 유일한 조건으로 쓴다(`RESULT` 단계·재투표·중단에서는 없음). 데이터는 `views/reveal.py`, 이미지 권한은 `services/asset_access.py` 가 같은 조건(`FINISHED` + `revealAllEvidenceAfterGame`)을 쓴다. 역할 대본과 `tags` 는 공개하지 않고 작가가 따로 쓴 필드만 보낸다.
- **27.4 호환성.** 새 필드는 기본값이 해시에서 빠져 기존 시나리오의 해시가 그대로다. 쓰지 않으면 `truth` 에 새 키가 없다.
- **27.5 남는 한계.** 종료 후 전체 기록은 상태 응답에 포함되어 증거가 많은 시나리오는 응답이 커진다. 장소 상세 이미지의 조건(조사한 사람만)은 바꾸지 않았다. 사건 기록의 `publicSynopsis`·`rules` 는 시나리오 해시에 들어 있지 않아, 진행 중에 이 둘만 고치고 서버를 재시작하면 새 문구가 보인다(둘 다 공개 정보. 해시에 넣으면 기존 해시가 바뀌므로 그대로 둔다). **게임 중에는 시나리오 파일을 고치지 않는다.**

## 28. Phase 7 — 4인용 플레이 UX (사용자 승인)

- **28.1 원인.** 실제 시험에서 진행 방법·현재 할 일·긴 글이 문제였다. 안내는 라운드 종류별 고정 문구로 화면에 두고(시나리오 내용을 가리키지 않음), 대본은 선택 필드로 나눠 담는다.
- **28.2 접근 권한.** 역할의 새 필드는 `me/role` 에만 있다. 증거 메모는 본인만 읽고 열람 가능한 증거에만 쓸 수 있으며 종료 후에는 쓰지 못한다. 범인과 무고한 사람의 역할 화면은 같은 구성이다.
- **28.3 브리핑·규칙 고정.** `rooms.briefing_snapshot`·`rules_snapshot` 을 시작 때 저장한다. 비어 있는 옛 방은 파일 값을 쓴다. §27.5 의 해당 한계는 해소됐다. 제목·장소 설명 등 해시 안의 값은 지금처럼 해시로 고정된다.
- **28.4 이미지 캐시.** 화면은 메모리에만 두며 응답은 계속 `private, no-store` 다. 토큰·방이 바뀌거나 나가거나 종료·중단되면 비운다.
- **28.6 사건 현장 라운드.** `scene` 라운드를 새로 둔다. 그림은 기존 라운드 이미지 접근 규칙(그 라운드에 도달해야 열림)을 그대로 쓰고, 상태에는 `images.scene` 으로 한 번 더 알려 다시 보기에 쓴다. 증거 획득 규칙은 바뀌지 않는다.
- **28.7 타이포그래피.** 역할별 글꼴 5종을 자체 호스팅한다(`styles/fonts.css`, 고지 `public/licenses/`). unicode-range 조각이라 쓰인 글자만 받는다. D2Coding 은 예약 글꼴 이름 때문에 서브셋을 `CF Record Mono` 로 만든다(`tools/build_mono_font.py`). CSP 때문에 글꼴을 data: 로 넣지 않는다.
- **28.5 남는 한계.** 대화 기능과 최종 변론 전용 단계는 없다(최종 변론은 토론 라운드). 서버에 LLM 은 없다.
