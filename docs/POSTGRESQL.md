# PostgreSQL 이전과 복구

## 저장 계층

SQLite v3는 기존 파일과 테스트의 기본값이다. `app/db/migrate.py`는 SQLite 자체를 업그레이드하고 `app/db/import_sqlite.py`는 SQLite v3를 비어 있는 PostgreSQL로 복사한다. 앱은 `DATABASE_URL` 유무로 시작할 때 저장소를 한 번 결정한다. 변경 중 장애가 나면 같은 요청 ID로 재시도한다. 서버가 임의로 다른 DB에 쓰거나 트랜잭션을 다시 실행하지 않는다.

게임 테이블 13개를 유지하고 PostgreSQL에는 버전과 DDL 해시를 보관하는 `crimefile_schema`가 추가된다. 밀리초와 일련번호는 BIGINT를 쓴다. 조사 장소, 퍼즐 진행, 공개 증거의 동시각 순서는 원본 rowid를 명시적으로 옮긴다. 삭제된 최대 ID가 있는 AUTOINCREMENT 테이블도 이전 직후 번호가 역행하지 않도록 다음 값을 조정한다. 새 스키마 변경은 기존 v1 파일을 수정하지 말고 별도 버전으로 설계한다.

게임 쓰기는 다음 순서를 따른다.

- SQLite는 기존 쓰기 잠금 및 BEGIN IMMEDIATE를 쓴다.
- PostgreSQL은 공통 공유 잠금과 대상 방의 행 잠금을 잡은 뒤 요청 ID, 권한, 진행 상태를 확인한다. 방 코드 입장과 ID 기반 변경이 같은 행을 잠근다. 커밋한 뒤에만 소켓에 변경을 알린다.
- 방 생성 시 전체 상한·정리를 처리하고 시작 시 복구할 때는 별도 배타 잠금을 쓴다. 전체 테이블 잠금은 오프라인 이전에서만 쓴다. 소켓 허브와 접속자 정보는 프로세스 로컬이라 워커 1개를 유지한다.
- 애플리케이션 풀은 최소 0개, 기본 최대 6개다. 빌릴 때 연결을 확인하며 끊긴 유휴 연결을 교체한다. 트랜잭션 풀러와의 호환을 위해 자동 prepared statement를 끈다.

## 전환 체크리스트

1. 승인한 대상 DB와 원본 파일을 구분한다. 실제 운영 DB에서는 회귀·부하 테스트를 하지 않는다. 저장소 밖의 보호된 경로에 원본 DB, 시나리오와 이미지, 기존 서버 키를 각각 보존한다. 키를 바꾸면 기존 세션과 복구 정보가 무효화될 수 있다.
2. 원본 서버 쓰기를 중지한다. 기존 방이 참조하는 시나리오 버전과 내용을 유지한다. 새 카탈로그가 누락된 상태에서 서버를 시작하면 기존 방이 중단될 수 있다.
3. 직접 연결을 이전 전용 프로세스에만 주입한다. 원격은 TLS가 필요하다. 서버 인증서를 검증하는 `sslmode=verify-full`과 신뢰할 CA를 권장한다. 연결 문자열을 명령행, 셸 기록, 채팅, 저장소에 쓰지 않는다. 다음은 PowerShell에서 입력을 가려 시험 이전을 수행하는 예다. 현재 폴더는 `backend`다.

```powershell
$source = Read-Host "쓰기 중지한 SQLite 파일의 전체 경로"
$backup = Read-Host "저장소 밖의 개인 백업 폴더"
$direct = Read-Host "이전 전용 직접 연결 URL" -AsSecureString
try {
    $env:DIRECT_DATABASE_URL = [Net.NetworkCredential]::new("", $direct).Password
    .\.venv\Scripts\python.exe -m app.db.import_sqlite --source $source --dry-run
    if ($LASTEXITCODE) { throw "시험 이전 실패" }
} finally {
    Remove-Item Env:DIRECT_DATABASE_URL -ErrorAction SilentlyContinue
    $direct.Dispose()
}
```

4. 시험 이전은 WAL을 포함한 임시 스냅샷에서 무결성과 외래키를 확인하고, 대상 DDL·데이터·번호를 모두 롤백한다. 테이블별 행 수와 컬럼별 값을 대조한다. 풀러 주소와 이미 게임 데이터가 있는 DB는 거부한다.
5. 승인된 실제 이전은 위 블록에서 `--dry-run`을 `--backup-dir $backup`으로 바꿔 실행한다. 이전 도구는 검증된 단일 SQLite 파일을 먼저 보관한다. 전송 중 원본이 바뀌면 롤백한다. 성공한 뒤 반복 실행해도 기존 게임 데이터에 덧붙이지 않는다.
6. 전용 운영 역할을 만든 뒤 소유자가 [런타임 권한 예시](../deploy/postgres/runtime_grants.sql)를 검토하고 적용한다. DB CONNECT와 public USAGE, 게임 DML, 버전 조회 권한을 확인한다. 역할 소유권, 상속 권한, PUBLIC에 준 CREATE 권한도 확인한다. 이 스크립트 자체가 기존 과도한 권한을 회수하지는 않는다.
7. 운영 서비스는 `DB_AUTO_INIT=0`과 풀링용 `DATABASE_URL`, 기존 `SERVER_SECRET`, 동일한 시나리오 경로로 시작한다. `DIRECT_DATABASE_URL`은 전달하지 않는다. 접속과 기존 세션 복원을 확인한 후 트래픽을 연다. SQLite용 백업 스크립트는 PostgreSQL을 백업하지 않는다.

## 실패 시 복구

- 검증 또는 복사 중 실패하면 트랜잭션이 롤백된다. 네트워크 단절로 커밋 여부가 불명확하면 먼저 대상의 버전과 테이블별 건수를 확인한다. 데이터를 지우거나 자동 재이전하지 않는다.
- 전환 후 새 쓰기가 없으면 서비스를 중지하고 원본 또는 복구용 경로에 새로 복사한 검증 백업을 사용한다. PostgreSQL 환경변수를 빼고 기존 키·시나리오·SQLite 경로로 다시 시작한다. 이전 파일의 WAL·SHM을 복원한 파일과 섞지 않는다.
- 전환 후 새 쓰기가 있으면 이전 SQLite로 즉시 돌아갈 경우 그 이후의 게임이 유실된다. 쓰기를 막고 최신 PostgreSQL 백업을 별도 DB로 복원해 검증한 후 전환한다. 운영 전 공급자의 복원 보존 기간과 별도 암호화 백업 정책, 복원 훈련이 필요하다.
