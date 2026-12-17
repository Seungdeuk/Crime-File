# CRIME FILE

4~6명이 각자 스마트폰으로 참여하는 대면 추리 게임이다. 방을 만들고 초대 링크나 QR 코드로 모인 뒤 역할 확인, 조사, 토론, 투표, 결과 공개를 진행한다. 개인 메모와 증거 보드, 이미지·핫스폿 조사, 퍼즐, 재접속을 지원한다.

## 현재 구조

React와 TypeScript로 만든 화면이 FastAPI에 HTTP 요청을 보내고 WebSocket으로 변경을 받는다. 서버가 시간과 상태 전이를 관리한다. API와 소켓은 같은 사용자별 뷰를 사용하고 비공개 이미지 요청은 서버가 권한을 확인한다. 방장에게도 같은 기준을 적용한다.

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
| `deploy/windows`, `deploy/systemd`, `deploy/cloud` | 기존 Windows·Linux VM 실행 경로. VM용 구성 일부는 로컬 작업본에만 있다 |
| `tools`, `docs` | 작성 키트, 저장소 검사, 설계·계약·운영 문서 |
| `archive/prototype` | 로컬에 보존한 초기 Node.js 버전. 현행 서비스 실행과 배포에서 제외 |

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

루트에서 아래 명령을 실행한다. PostgreSQL 도구는 매번 별도 Docker 인스턴스를 만들고 종료한다. 운영 DB 주소는 테스트에 쓰지 않는다.

```powershell
backend\.venv\Scripts\python.exe deploy/postgres/test_pg.py --e2e
backend\.venv\Scripts\python.exe tools/check_repo_hygiene.py --history
cd backend
.\.venv\Scripts\python.exe -m pytest -ra
.\.venv\Scripts\python.exe -m app.scenario.schema --check
cd ..\frontend
npm run test
npm run lint
npm run build
cd ..
backend\.venv\Scripts\python.exe tools/audit_secrets.py --history --dist
```

일반 pytest에서 PG 전용 검사는 격리 주소가 없으면 건너뛴다. Caddy 설정 검사는 PATH나 `CADDY_BIN`이 필요하다. 기본 린터는 Oxlint다. [실제 브라우저 검사 안내](tools/browser_e2e/README.md)를 별도로 관리한다.

## PostgreSQL 이전과 클라우드 운영 준비

[이전·복구 절차](docs/POSTGRESQL.md)를 따라 먼저 시험 이전을 실행한다. Compose 개발 구성은 FastAPI와 Caddy를 분리한다. 운영용 이미지는 React 빌드를 FastAPI에서 제공하며 시나리오와 비밀값은 런타임에 주입한다.

```powershell
docker build --target production -f deploy/postgres/Dockerfile -t crime-file:v1 .
```

단일 서비스는 `PORT`(기본 8080), `PUBLIC_BASE_URL`(HTTPS), 외부 읽기 전용 `SCENARIO_DIR`, `DATABASE_URL` 및 `SERVER_SECRET`이 필요하다. 두 비밀값은 각각 `_FILE`을 붙인 환경변수로 마운트 경로를 지정할 수도 있다. 이전용 주소와 SQLite 경로는 운영 컨테이너에 전달하지 않는다. 유효한 시나리오가 없거나 진행 중인 방에 필요한 버전이 없으면 시작이 중단된다.

배포를 진행할 때는 다음 순서를 따른다.

1. `crime-file-app` 프로젝트와 서울 리전만 대상으로 생성할 자원과 예상 비용을 확인하고 승인을 받는다.
2. 빌드 허용 목록으로 단일 서비스용 이미지를 만들고, React 빌드만 FastAPI에서 제공한다. 단일 워커로 `0.0.0.0:$PORT`에서 실행하고 비공개 자료는 별도 읽기 전용 저장소를 사용한다. 현재 Compose 이미지를 그대로 배포하지 않는다.
3. 직접 연결로 시험 이전·백업·본이전을 진행한다. 운영 계정에는 게임에 필요한 권한만 부여한다. Secret Manager의 풀링 URL과 기존 서버 키만 런타임에 연결한다.
4. 검증한 이미지의 다이제스트를 기준으로 Cloud Run에 새 리비전을 만들고 HTTPS 원점을 설정한다. 초기 인스턴스 범위는 0~1이다. 장시간 소켓 재접속과 타이머, 휴면 복귀, 초대 링크와 QR, 사용자별 권한을 배포 후 검증한다.
5. 업데이트할 때도 같은 검사를 하고 트래픽을 전환한다. 장애 시 DB 호환성을 먼저 확인하고 이전 리비전으로 복구한다. 저장소 루트를 통째로 업로드하지 않는다.

## 운영 로드맵

v1.0은 실제 4인 게임 진행, 재접속, 정보 보호, 백업과 장애 시 복구에 집중한다. 첫 주말 실사용 이후 다음 순서로 진행한다.

1. 동시 접속자와 방 수를 늘리며 부하를 측정한다.
2. API 응답 시간과 PostgreSQL 쿼리를 개선한다.
3. 서버 중단과 네트워크 장애에 대한 복구 훈련을 진행한다.
4. GitHub Actions 기반 테스트와 배포를 자동화한다.
5. 비공개 정보가 남지 않도록 로그·메트릭·장애 알림을 구성한다.
6. Cloud Run 실제 사용량과 비용을 분석한다.
7. 플레이 피드백을 바탕으로 사용성을 개선한다.

AI 관련 기능은 현 개발 계획에서 제외한다. 향후 실사용에서 구체적인 필요가 확인될 때 재검토한다.
