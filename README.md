# CRIME FILE

[![비 내리는 밤, 책상 위에 놓인 CRIME FILE 사건철](docs/showcase/cover.webp)](https://crime-file-1023211384634.asia-northeast3.run.app/)

**같은 사건을 보지만, 각자 아는 사실은 다릅니다.** 4~6명이 한자리에 모여 각자의 스마트폰으로 역할을 맡고, 현장을 조사하고, 토론을 거쳐 투표하는 추리 게임입니다. 에피소드마다 지원 인원이 다릅니다.

[서비스 열기](https://crime-file-1023211384634.asia-northeast3.run.app/) · [로컬 실행](#로컬에서-시작하기) · [검증 기록](docs/RELEASE_CHECKS.md) · [운영 매뉴얼](docs/V1_OPERATIONS.md)

## 운영 현황과 기술 성과

운영 중인 네 에피소드는 4인 또는 5인용입니다. 음성·이미지 증거는 서버가 획득·공유 상태를 확인한 뒤 제공합니다. 조사 종료에 전원이 동의하면 다음 단계로 넘어가며 추가 조사 시 동의가 취소됩니다.

- **게임 서비스** · React → FastAPI REST·WebSocket → PostgreSQL. 게임 진행에 LLM을 호출하지 않습니다.
- **로컬 분석** · 일회용 인증과 가명 처리, 5방 미만 집단 제외, 집계 실패 시 이전 결과 유지. 분석 DB 잠금 중 합성 5인 게임의 조사와 단계 전환을 확인했습니다. 운영 관리자 서비스와 행동 수집은 꺼져 있습니다.

### 시나리오 검증 실험

규칙 검사와 Codex의 의미 검토가 서로 다른 오류를 찾아내는지 확인했습니다. 공통 합성 사례 20건에 포함된 오류 16건을 같은 기준으로 채점했습니다.

| 검증 방식 | 탐지한 오류 | F1 |
| --- | ---: | ---: |
| 확장 규칙 | 8 / 16 | 66.67% |
| Codex 의미 검토 | 15 / 16 | 96.77% |
| 두 결과를 중복 제거 후 결합 | 16 / 16 | 100% |

두 방식 모두 발견한 오류는 7건, 규칙만 발견한 오류는 1건, 의미 검토만 발견한 오류는 8건이었습니다. 동일한 참조 ID 때문에 의미 검토에서 한 건은 판단을 보류했습니다.

**해석 범위** · 100%는 이 합성 사례 20건에서만 얻은 결과입니다. 정답지 접근을 파일 권한으로 격리하지 않아 엄격한 블라인드 실험으로 볼 수 없습니다. 기존 평가 80건과 합성 단문 8건은 별도 실험이며 성능을 합산하지 않았습니다.

### 로컬 분석 도구

아래 개발 환경 설치 후 저장소 루트에서 Windows 기준 `tools\local_admin\Open-Dashboard.cmd`로 합성 대시보드를 엽니다. 통계 파일에는 집계값만 있습니다. 평가 입력 전체와 정답지는 배포하지 않습니다. 합성 예시로 판정 형식과 병합 동작을 확인하려면 `backend\.venv\Scripts\python.exe tools/semantic/test_review.py`를 실행합니다. `tools/local_eval/evaluate.py`의 score는 유형·필드 쌍을 중복 제거해 채점합니다. 실제 API 실험은 하지 않았습니다. 운영 준비 모듈은 별도 환경에서만 사용하며 게임 이미지에 포함하지 않습니다.

## 플레이 경험

아래 화면은 v1.2의 예시입니다. 공개 저장소에서는 예제 시나리오로 실행할 수 있으며, 운영 에피소드의 원고와 비공개 미디어는 포함하지 않습니다.

<p align="center">
  <img src="docs/showcase/v12-catalog.png" width="30%" alt="사건 선택과 코드 참가">
  <img src="docs/showcase/v12-intro.png" width="30%" alt="사건 소개와 방 만들기">
  <img src="docs/showcase/v12-places.png" width="30%" alt="두 열로 배치된 여섯 장소">
</p>

같은 방에 접속해도 각자 볼 수 있는 단서가 다릅니다. FastAPI가 현재 단계와 참가자 권한을 확인해 화면에 필요한 정보만 반환합니다. 포스터는 공개 경로에서, 조사 이미지는 참가자 인증을 거쳐 불러옵니다.

1. **방과 역할** — QR 또는 링크로 참가합니다. 각자 자기 역할과 비밀만 읽습니다. 방장도 다른 사람의 역할을 열람할 수 없습니다.
2. **조사와 토론** — 이미지 카드를 눌러 장소를 선택하고 그림이나 목록으로 사물을 조사합니다. 제한된 기회 안에서 퍼즐을 풉니다. 공개할 증거를 골라 공유합니다. 개인 메모는 다른 참가자와 분리됩니다.
3. **진술과 투표** — 범인만 거짓말할 수 있습니다. 다른 참가자는 먼저 밝히지 않은 비밀도 직접 질문을 받으면 사실대로 답합니다. 최종 투표를 마치면 서버가 정한 순서에 따라 결과가 공개됩니다.

### 단서에서 투표까지

<p align="center">
  <img src="docs/showcase/v12-board.png" width="30%" alt="개인·공유·중요 표시와 단서 필터">
  <img src="docs/showcase/v12-timeline.png" width="30%" alt="단서의 시각과 원문 연결">
  <img src="docs/showcase/v12-vote.png" width="30%" alt="후보 카드와 하단 투표 영역">
</p>

공개 홍보용 포스터와 합성 자료를 사용한 Chrome 390×844 화면입니다. 투표 예시는 사진이 없는 인물의 대체 표시도 보여 줍니다. 공개된 이름이 자료에 직접 언급된 경우만 인물 카드와 연결합니다. 인물별 기록은 [기존 개인 메모](docs/V12_MEMOS.md)에 저장합니다. 중요도는 플레이어가 직접 표시합니다.


## 시스템 구조

React · TypeScript · Vite / FastAPI · Pydantic v2 / PostgreSQL 17 · psycopg / Docker · Cloud Run

~~~mermaid
flowchart LR
    U["스마트폰 4~6대"] -->|HTTPS| A
    U <-->|WSS| W
    subgraph R["Cloud Run · 단일 프로세스"]
      A["React 정적 파일 · FastAPI"]
      W["WebSocket 연결 관리"]
      V["참가자별 응답과 이미지 권한"]
      E["게임 엔진 · 서버 시계"]
      A --> V
      W --> V
      V <--> E
    end
    E <-->|트랜잭션| D[("Neon PostgreSQL")]
    V -->|읽기 전용| B["비공개 시나리오 저장소"]
    S["Secret Manager"] --> R
~~~

### 설계에서 해결한 문제

| 문제 | 설계와 확인 방법 |
|---|---|
| 같은 방에 공개 상태와 개인 상태가 공존한다 | HTTP와 소켓에서 같은 [참가자별 뷰](backend/app/views)를 사용합니다. [이미지 권한 검사](backend/app/services/asset_access.py)를 파일 읽기보다 먼저 수행합니다. 합성 표식으로 응답·소켓·화면을 검사합니다. |
| 두 사람이 동시에 조사하거나 투표한다 | PostgreSQL의 [방 행 잠금](backend/app/db/postgres.py)으로 같은 방의 쓰기 순서를 정합니다. 트랜잭션 안에서 현재 단계와 요청을 다시 검사합니다. [경합 테스트](backend/tests/postgres/test_races.py)로 상태를 확인합니다. |
| 스마트폰이 잠들거나 연결이 바뀐다 | [클라이언트](frontend/src/hooks/useRoomState.ts)는 연결이 끊기면 주기적 조회를 병행하고 재접속을 시도합니다. 서버가 보관한 상태와 시각으로 돌아옵니다. 기기를 바꿀 때는 개인 복구 코드가 필요합니다. |
| 저장소를 바꾸면서 진행 순서를 지켜야 한다 | SQLite 스냅샷을 보존하고 시험 이전을 롤백한 뒤 13개 게임 테이블의 값과 순번을 대조합니다. [이전·복구 절차](docs/POSTGRESQL.md)는 앱 계정과 이전 계정을 분리합니다. |

### 저장소 안내

| 위치 | 담당 범위 |
|---|---|
| `frontend/src` | Vite 앱. `screens` 화면, `components` 기능별 UI, `ui` 공통 표현, `api` 통신, `hooks` 상태 연결 |
| `backend/app/api`, `views` | HTTP 요청, 검증, 참여자별 응답 |
| `backend/app/services`, `engine` | 트랜잭션과 게임 규칙. 순수 엔진은 DB에 의존하지 않는다 |
| `backend/app/db` | SQLite 스키마·업그레이드, PostgreSQL 연결·스키마·데이터 이전 |
| `backend/app/realtime`, `ticker.py` | 소켓, 접속 상태, 타이머 복구 |
| `backend/app/auth.py`, `security` | 토큰·복구·재시도·요청 제한 |
| `backend/app/scenario`, `backend/scenarios` | 로더·스키마·검증기와 공개 허용 예시 |
| `backend/tests`, `frontend/src/**/*.test.*`, `tools/browser_e2e` | 합성 자료, 회귀 검사, 브라우저 재현 도구 |
| `compose.yaml`, `deploy/postgres` | 로컬 Docker 개발 및 PostgreSQL 검사 |
| `deploy/windows`, `deploy/systemd`, `deploy/cloud` | Windows 예비 운영과 독립 Linux VM용 실행 경로 |
| `tools`, `docs` | 작성 키트, 저장소 검사, 설계·계약·운영 문서 |

[설계](docs/DESIGN.md)와 [시나리오 가이드](docs/SCENARIO_GUIDE.md), [스키마 변경 이력](docs/SCHEMA_CHANGELOG.md), [Git 위생 정책](docs/HYGIENE.md)을 함께 참고한다. 과거 단계 문서의 번호가 현재 DB 작업의 번호와 겹치므로 제목으로 구분한다.

## 로컬에서 시작하기

Windows PowerShell, Python 3.12, Node.js 26 기준이다. 루트에서 시작한다. 기존 가상환경이 있으면 생성 단계는 생략한다. 아래 구성은 합성 자료와 별도 연습용 SQLite 파일을 사용한다.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,postgres]"
$env:CRIMEFILE_DEV = "1"
$env:SCENARIO_DIR = (Resolve-Path tests\fixtures\scenarios).Path
$env:DB_PATH = (Join-Path $env:LOCALAPPDATA "CrimeFile\practice\local.db")
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

SQLite 연습에는 `DATABASE_URL`이 없는 새 터미널을 사용한다. 별도 터미널에서 다음을 실행하고 [로컬 화면](http://localhost:5173)을 연다. 종료는 각 터미널에서 Ctrl+C를 누른다.

```powershell
cd frontend
npm ci
npm run dev
```

| 환경변수 | 동작 |
|---|---|
| `DB_PATH`, `DATABASE_URL` | URL 미설정 시 SQLite. URL이 있으면 PostgreSQL만 사용한다. 빈 값, 잘못된 주소, 연결 실패 시 중단한다 |
| `DB_AUTO_INIT`, `DB_POOL_MAX` | 개발 초기화 기본 1, 운영은 0. 풀 최대 기본 6, 허용 1~16 |
| `DIRECT_DATABASE_URL` | 이전 프로세스 전용 직접 연결. 웹 서비스에 제공하지 않는다 |
| `SERVER_SECRET` | 운영은 32자 이상 고정 키를 외부에서 주입한다. 개발용 임시 키는 서버 재시작 시 기존 토큰이 무효화된다 |
| `SCENARIO_DIR` | 각 패키지의 상위 폴더. 설정하면 지정된 경로만 검색한다. 여러 경로는 Windows에서 세미콜론, Linux에서 콜론으로 구분한다 |
| `PUBLIC_BASE_URL`, `CORS_ORIGINS` | 브라우저 접속 원점과 허용 원점. 초대 링크는 전자를 사용한다 |

본편은 저장소 밖에 두고 읽기 전용으로 제공한다. 정적 파일이나 프런트엔드 환경변수에 넣지 않는다. 시나리오를 추가할 때는 [작성 가이드](docs/SCENARIO_GUIDE.md)를 따르고 진행 중인 방이 참조하는 버전을 그대로 유지한다.

## Docker 개발 환경

Docker Desktop의 Linux 컨테이너를 사용한다. 루트에서 전용 키 폴더를 한 번 만든다. 재실행 시 같은 경로를 지정하고 생성 명령은 생략한다.

```powershell
$env:CF_DEV_SECRETS_DIR = Join-Path $env:LOCALAPPDATA "CrimeFile\dev-secrets"
backend\.venv\Scripts\python.exe deploy/postgres/dev_env.py
docker compose config --quiet
docker compose up --build --wait -d
docker compose ps
```

[개발 서버](http://127.0.0.1:18080)에서 합성 에피소드만 제공한다. PostgreSQL 17과 pgvector 0.8.7은 루프백 55432 포트에서 동작한다. 키는 Git 외부의 전용 폴더에서 파일로 마운트한다. 볼륨이 이미 있다면 기존 키를 보존한다. 종료는 `docker compose down`으로 한다. 볼륨 삭제 옵션은 사용하지 않는다.

## 테스트

v1.2의 Windows 프런트엔드 검사는 40개 파일 455건을 통과했습니다. 변경과 관련된 백엔드 검사는 316건이 통과했고, PostgreSQL이 없어 보류한 1건은 격리된 PostgreSQL에서 동시성 검사 3건과 함께 통과했습니다. [실행 환경과 검증 범위](docs/V12_UX.md) 및 [v1.1 기록](docs/V11_PLAYTEST.md)을 구분해 보세요.

루트에서 아래 명령을 실행한다. PostgreSQL 도구는 매번 별도 Docker 인스턴스를 만들고 종료한다. 운영 DB 주소는 테스트에 쓰지 않는다.

```powershell
backend\.venv\Scripts\python.exe deploy/postgres/test_pg.py --e2e
backend\.venv\Scripts\python.exe tools/check_repo_hygiene.py --history
cd backend
.\.venv\Scripts\python.exe -m pytest -ra
.\.venv\Scripts\python.exe -m app.scenario.schema --check
.\.venv\Scripts\python.exe -m app.scenario.validate scenarios
cd ..\frontend
npm run test
npm run lint
npm run build
cd ..
backend\.venv\Scripts\python.exe tools/audit_secrets.py --history --dist
```

일반 pytest에서 PG 전용 검사는 격리 주소가 없으면 건너뛴다. Caddy 설정 검사는 PATH나 `CADDY_BIN`이 필요하다. 기본 린터는 Oxlint다. [실제 브라우저 검사 안내](tools/browser_e2e/README.md)를 별도로 관리한다.

## PostgreSQL 이전과 클라우드 배포

[이전·복구 절차](docs/POSTGRESQL.md)를 따라 먼저 시험 이전을 실행한다. Compose 개발 구성은 FastAPI와 Caddy를 분리한다. 운영용 이미지는 React 빌드를 FastAPI에서 제공하며 시나리오와 비밀값은 런타임에 주입한다.

```powershell
docker build --target production -f deploy/postgres/Dockerfile -t crime-file:v1 .
```

단일 서비스는 `PORT`(기본 8080), `PUBLIC_BASE_URL`(HTTPS), 외부 읽기 전용 `SCENARIO_DIR`, `DATABASE_URL` 및 `SERVER_SECRET`이 필요하다. 두 비밀값은 각각 `_FILE`을 붙인 환경변수로 마운트 경로를 지정할 수도 있다. 이전용 주소와 SQLite 경로는 운영 컨테이너에 전달하지 않는다. 유효한 시나리오가 없거나 진행 중인 방에 필요한 버전이 없으면 시작이 중단된다.

배포를 진행할 때는 다음 순서를 따른다.

1. 대상 프로젝트와 리전을 고정하고 생성할 자원과 예상 비용을 확인하고 승인을 받는다.
2. 빌드 허용 목록으로 단일 서비스용 이미지를 만들고, React 빌드만 FastAPI에서 제공한다. 단일 워커로 `0.0.0.0:$PORT`에서 실행하고 비공개 자료는 별도 읽기 전용 저장소를 사용한다. 현재 Compose 이미지를 그대로 배포하지 않는다.
3. 직접 연결로 시험 이전·백업·본이전을 진행한다. 운영 계정에는 게임에 필요한 권한만 부여한다. Secret Manager의 풀링 URL과 기존 서버 키만 런타임에 연결한다.
4. 검증한 이미지의 다이제스트를 기준으로 Cloud Run에 새 리비전을 만들고 HTTPS 원점을 설정한다. 초기 인스턴스 범위는 0~1이다. 장시간 소켓 재접속과 타이머, 휴면 복귀, 초대 링크와 QR, 사용자별 권한을 배포 후 검증한다.
5. 업데이트할 때도 같은 검사를 하고 트래픽을 전환한다. 장애 시 DB 호환성을 먼저 확인하고 검증된 정상 운영 리비전이 있을 때만 트래픽을 복구한다. 저장소 루트를 통째로 업로드하지 않는다.

## 운영 한계와 다음 단계

- 실시간 접속 목록은 프로세스 메모리에 있습니다. 현재 운영은 단일 인스턴스를 전제로 하며 수평 확장 전에는 인스턴스 간 동기화가 필요합니다.
- 장시간 연결 만료, 휴면 후 첫 접속과 실제 스마트폰의 네트워크 전환은 [현장 체크리스트](docs/WEEKEND_QA.md)로 확인합니다. 클라우드와 예비 PC의 진행 상황은 자동 동기화되지 않습니다.
- GitHub Actions는 검사만 수행합니다. 배포에는 별도 검증과 승인이 필요합니다. 공개 저장소에는 본편 패키지와 운영 데이터가 없습니다.
- 주말 피드백을 바탕으로 관측 지표, 부하 기준선, API와 DB 최적화, 복구 훈련, 승인형 배포 자동화, 비용 분석, 정량적 성과 기록 순으로 진행합니다. [후속 계획](docs/V1_OPERATIONS.md#주말-이후-순서)을 참고하세요.
