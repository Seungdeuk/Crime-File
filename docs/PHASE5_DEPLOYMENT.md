# Phase 5 배포 준비

단일 서버, 저비용 기준이다. 실제 클라우드 리소스 생성·결제·배포는 하지 않았다. 아래 검증은 모두 개발 PC 의 루프백에서 한 것이고, 실제 서버(Linux)·공인 도메인·실제 휴대폰에서는 확인하지 않았다. 설정의 근거는 [DEPLOYMENT_NOTES.md](DEPLOYMENT_NOTES.md).

## 1. 구성

```
브라우저 ── HTTPS/WSS ── Caddy ── (/api) ── uvicorn 1프로세스 127.0.0.1:8000 ── SQLite
                           └── 그 밖: frontend 빌드 파일 (SPA fallback)
```

| 파일 | 내용 |
| --- | --- |
| `deploy/site.caddy` | 보안 헤더·XFF 덮어쓰기·SPA fallback·접근 로그 순환 (아래 두 파일이 import) |
| `deploy/Caddyfile` | 공인 도메인, 인증서 자동 발급 |
| `deploy/Caddyfile.lan` | 도메인 없이 내부 CA. 시스템 신뢰 저장소를 바꾸지 않는다 |
| `deploy/systemd/` | 앱 유닛, 일일 백업 유닛·타이머, caddy 환경변수 drop-in |
| `deploy/journald/crimefile.conf` | 앱 로그(journal) 크기·기간 제한 |
| `deploy/windows/Start-CrimeFile.ps1` | Windows 실행 대안 (앱 로그 5MB x 5 순환) |
| `deploy/.env.example` | 환경변수 이름 목록 (값 없음) |
| `deploy/requirements.lock` | 의존성 버전 고정 (pip 제약 파일) |
| `tools/ops/backup_db.py`, `restore_db.py` | 온라인 백업(무결성 검사·보존 개수), 복구 |
| `tools/ops/verify_local.py`, `measure_resources.py` | 로컬 검증, 자원 측정 |

## 2. Linux 설치 (실행해 보지 않음)

Debian/Ubuntu 계열, Python 3.11 이상, systemd 를 가정한다. 프런트는 개발 PC 에서 빌드해 올리므로 서버에 Node 는 필요 없다. 아래 블록은 모두 **bash** 이고, 한 줄이라도 실패하면 멈추도록 파일로 저장해 `sudo bash <파일>` 로 실행한다. `CHANGE_ME` 는 실행 전에 바꾼다.

배치:

```
/opt/crimefile/releases/<버전>/{backend,deploy,tools,web,venv}
/opt/crimefile/current -> releases/<버전>
/etc/crimefile/crimefile.env   (root:crimefile 0640, SERVER_SECRET 포함)
/etc/crimefile/caddy.env       (root:caddy 0640, 비밀 없음)
/var/lib/crimefile/{crimefile.db,backups,scenarios}
```

### 개발 PC 에서 묶음 만들기

Git Bash, 저장소 루트에서. 결과물은 저장소 밖에 만든다.

```bash
set -e
V=$(git rev-parse --short HEAD)
mkdir -p /tmp/cf-$V
git archive HEAD backend deploy tools | tar -x -C /tmp/cf-$V
(cd frontend && npm ci && npm run build)
cp -r frontend/dist /tmp/cf-$V/web
tar -czf /tmp/cf-$V.tgz -C /tmp cf-$V      # 서버의 작업 폴더로 복사한다
echo $V
```

### 처음 한 번: 패키지

Caddy 는 **공식 저장소**에서 2.11 이상을 설치한다(배포판 기본 저장소의 판은 낮을 수 있고, 이 설정은 2.11.9 에서만 확인했다). 명령은 <https://caddyserver.com/docs/install> 의 Debian/Ubuntu 절이다(2026-12-08 확인).

```bash
set -e
apt-get update
apt-get install -y python3 python3-venv debian-keyring debian-archive-keyring apt-transport-https curl gnupg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
apt-get update
apt-get install -y caddy
caddy version      # v2.11 이상인지 확인
```

### 설치 1: 파일 배치

묶음(`cf-<버전>.tgz`)이 있는 폴더에서.

```bash
set -e
V=CHANGE_ME            # 묶음을 만들 때 출력된 버전
R=/opt/crimefile/releases/$V
id crimefile >/dev/null 2>&1 || useradd --system --home /var/lib/crimefile --shell /usr/sbin/nologin crimefile
mkdir -p /opt/crimefile/releases /etc/crimefile
install -d -o crimefile -g crimefile -m 0750 /var/lib/crimefile
install -d -o caddy -g caddy -m 0750 /var/log/caddy
tar --no-same-owner -xzf cf-$V.tgz -C /opt/crimefile/releases   # 릴리스는 root 소유
mv /opt/crimefile/releases/cf-$V $R
python3 -m venv $R/venv
$R/venv/bin/pip install -c $R/deploy/requirements.lock -e $R/backend
(cd $R/backend && $R/venv/bin/python -m app.scenario.validate scenarios)
ln -sfn $R /opt/crimefile/current
install -m 0640 -o root -g crimefile $R/deploy/.env.example /etc/crimefile/crimefile.env
install -m 0640 -o root -g caddy /dev/null /etc/crimefile/caddy.env
```

`deploy/requirements.lock` 은 개발 PC 에 설치된 의존성 버전을 고정한 제약 파일이다. Linux 에서만 쓰는 uvloop 는 고정되어 있지 않다.

그다음 두 파일을 편집한다.

- `/etc/crimefile/crimefile.env`: `SERVER_SECRET`, `PUBLIC_BASE_URL=https://<도메인>`, `DB_PATH=/var/lib/crimefile/crimefile.db`, `TRUSTED_PROXY=1`. 비공개 본편을 쓰면 `SCENARIO_DIR=/opt/crimefile/current/backend/scenarios:/var/lib/crimefile/scenarios`. `CF_*` 줄은 지운다.
- `/etc/crimefile/caddy.env`: 세 줄. `CF_DOMAIN=<도메인>`, `CF_WEB_ROOT=/opt/crimefile/current/web`, `CF_LOG_DIR=/var/log/caddy`.

### 설치 2: 서비스 등록과 시작

```bash
set -e
R=/opt/crimefile/current
cp $R/deploy/Caddyfile $R/deploy/site.caddy /etc/caddy/
cp $R/deploy/systemd/crimefile.service $R/deploy/systemd/crimefile-backup.service $R/deploy/systemd/crimefile-backup.timer /etc/systemd/system/
mkdir -p /etc/systemd/system/caddy.service.d /etc/systemd/journald.conf.d
cp $R/deploy/systemd/caddy.service.d/crimefile.conf /etc/systemd/system/caddy.service.d/
cp $R/deploy/journald/crimefile.conf /etc/systemd/journald.conf.d/
# 재시작 전에 설정 검사. root 로 검사하면 로그 파일이 root 소유로 생겨 caddy 가 쓰지 못하므로 caddy 사용자로 한다
sudo -H -u caddy sh -c 'set -a; . /etc/crimefile/caddy.env; caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile'
systemctl daemon-reload
systemctl restart systemd-journald
systemctl enable --now crimefile crimefile-backup.timer
curl -fsS --retry 15 --retry-delay 1 --retry-connrefused http://127.0.0.1:8000/api/health
systemctl enable caddy
systemctl restart caddy
curl -fsS --retry 15 --retry-delay 2 --retry-connrefused https://CHANGE_ME_DOMAIN/api/health
```

방화벽은 TCP 80·443(HTTP/3 을 쓰면 UDP 443)만 연다. 8000 은 열지 않는다. DNS A 레코드가 서버를 가리켜야 인증서가 발급된다.

### 비공개 시나리오 올리기

저장소·묶음에는 넣지 않고 서버에 직접 올린다. 개발 PC 에서 서버의 **본인 홈**으로 복사한다(`/tmp` 처럼 다른 사용자가 읽을 수 있는 곳은 쓰지 않는다).

```bash
ssh <관리자>@<서버> 'mkdir -m 700 -p ~/scn-upload'
scp -r <시나리오 폴더> <관리자>@<서버>:scn-upload/
```

서버에서. 앱은 읽기만 하면 되므로 root 소유, `crimefile` 그룹 읽기로 둔다.

```bash
set -e
SRC=/home/CHANGE_ME/scn-upload
install -d -o root -g crimefile -m 0750 /var/lib/crimefile/scenarios
cp -r $SRC/. /var/lib/crimefile/scenarios/
chown -R root:crimefile /var/lib/crimefile/scenarios
chmod -R u=rwX,g=rX,o= /var/lib/crimefile/scenarios
rm -rf $SRC
cd /opt/crimefile/current/backend
sudo -u crimefile ../venv/bin/python -m app.scenario.validate scenarios /var/lib/crimefile/scenarios
```

검증을 통과하면 `crimefile.env` 의 `SCENARIO_DIR` 를 확인하고 `systemctl restart crimefile` 로 반영한다.

### 배포 전 시나리오 검증 (설치·업데이트 때 필수)

시나리오를 올리거나 바꾼 뒤에는 서버를 (재)시작하기 **전에** 검증한다. 오류가 있는 시나리오는 목록에서 빠지고, 그 시나리오를 쓰던 방은 재시작할 때 중단된다. 이미지는 5 MiB 를 넘으면 경고, 25 MiB 를 넘으면 오류이고, 파일 서명·잘림·확장자도 검사한다. 종료 코드가 0 이 아니면 `current` 를 바꾸거나 재시작하지 않는다. 경고는 고칠 수 있으면 고친다(큰 이미지는 그대로 전송량이 된다, §6).

### 업데이트

진행 중인 방은 재시작 뒤 이어지지만, 시나리오 파일이 바뀌면 그 시나리오의 진행 중 방은 중단된다. 게임이 없는 시간에 한다.

```bash
set -e
V=CHANGE_ME            # 새 버전
R=/opt/crimefile/releases/$V
OLD=$(readlink -f /opt/crimefile/current)
sudo -u crimefile $OLD/venv/bin/python $OLD/tools/ops/backup_db.py --db /var/lib/crimefile/crimefile.db --out /var/lib/crimefile/backups --keep 14
tar --no-same-owner -xzf cf-$V.tgz -C /opt/crimefile/releases   # 릴리스는 root 소유
mv /opt/crimefile/releases/cf-$V $R
python3 -m venv $R/venv
$R/venv/bin/pip install -c $R/deploy/requirements.lock -e $R/backend
DIRS=scenarios
[ -d /var/lib/crimefile/scenarios ] && DIRS="$DIRS /var/lib/crimefile/scenarios"
(cd $R/backend && sudo -u crimefile ../venv/bin/python -m app.scenario.validate $DIRS)   # 실패하면 여기서 멈춘다
cp -a /etc/crimefile /etc/crimefile.before-$V      # 롤백용 설정 사본
echo $OLD > /opt/crimefile/previous
ln -sfn $R /opt/crimefile/current
systemctl restart crimefile
curl -fsS --retry 15 --retry-delay 1 --retry-connrefused http://127.0.0.1:8000/api/health
```

릴리스의 `deploy/` 에서 Caddy·systemd·journald 파일이 바뀌었으면 "설치 2" 블록의 `cp` 줄들과 `caddy validate` 를 다시 실행한 뒤 `systemctl daemon-reload`, `systemctl reload caddy`(앱 유닛이 바뀌었으면 `systemctl restart crimefile`). 이전 릴리스는 한두 개 남긴다. 옛 해시 이름의 정적 파일을 찾는 브라우저는 404 를 받고, 새로고침하면 새 `index.html` 을 받는다.

### 롤백

코드와 함께 `/etc` 에 복사한 설정도 이전 릴리스의 것으로 되돌린다. `V` 는 되돌리려는 **새** 버전(설정 사본 이름)이다.

```bash
set -e
V=CHANGE_ME
OLD=$(cat /opt/crimefile/previous)
ln -sfn $OLD /opt/crimefile/current
cp -a /etc/crimefile.before-$V/. /etc/crimefile/        # 업데이트 때 env 를 바꾸지 않았으면 생략해도 된다
cp $OLD/deploy/Caddyfile $OLD/deploy/site.caddy /etc/caddy/
cp $OLD/deploy/systemd/crimefile.service $OLD/deploy/systemd/crimefile-backup.service $OLD/deploy/systemd/crimefile-backup.timer /etc/systemd/system/
cp $OLD/deploy/systemd/caddy.service.d/crimefile.conf /etc/systemd/system/caddy.service.d/
cp $OLD/deploy/journald/crimefile.conf /etc/systemd/journald.conf.d/
sudo -H -u caddy sh -c 'set -a; . /etc/crimefile/caddy.env; caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile'
systemctl daemon-reload
systemctl restart systemd-journald crimefile
curl -fsS --retry 15 --retry-delay 1 --retry-connrefused http://127.0.0.1:8000/api/health
systemctl reload caddy
```

DB 마이그레이션은 컬럼 추가뿐이라 코드만 되돌리면 대개 충분하다. DB 도 되돌려야 하면(백업 이후의 방은 사라진다):

```bash
set -e
systemctl stop crimefile
sudo -u crimefile /opt/crimefile/current/venv/bin/python /opt/crimefile/current/tools/ops/restore_db.py \
  --backup /var/lib/crimefile/backups/CHANGE_ME --db /var/lib/crimefile/crimefile.db
systemctl start crimefile
```

복구 전 DB 는 `crimefile.db.pre-restore-<시각>` 으로 남고, 그 파일을 `--backup` 으로 주면 되돌릴 수 있다(옆의 `-wal` 까지 함께 둔다). 대상 DB 가 없는 새 서버에 복구할 때는 `--allow-missing` 을 붙인다. 백업은 같은 디스크에 쌓인다. 서버 자체를 잃는 경우에 대비하려면 다른 곳으로 따로 복사한다. `SERVER_SECRET` 도 별도로 보관한다.

### 감시와 로그

- 상태 확인은 `GET /api/health` 만 지원한다(HEAD 불가). 정상 200 `{"ok":true}`, DB 를 읽지 못하면 503. 감시 도구의 타임아웃은 **15초 이상**으로 둔다(외부 DB 잠금에 쓰기가 몰리면 응답이 8.5~13.5초까지 늘어나는 것이 재현되었다).
- uvicorn 은 `--log-level warning`(debug·trace 금지), 앱 로그는 `LOG_LEVEL`.
- Caddy 접근 로그: 방 코드를 가리고 IP 를 대역(/24·/48)으로 줄인다. 하루 또는 10MiB 마다 새 파일로 넘기고, 넘긴 파일은 14개·14일까지 남긴다. 접속이 많아 하루에 여러 번 넘어가면 보존 일수는 14일보다 짧아진다. 정리는 새 파일로 넘길 때 하므로 접속이 없으면 더 오래 남을 수 있다. 로그 폴더는 관리자와 caddy 만 읽는다.
- journal(앱 로그·Caddy 오류 로그): 200MB 또는 14일. 파일을 하루 단위로 나눠 지우므로 하루 정도 오차가 있고, 서버 전체 journal 에 적용된다. Caddy 오류 로그에는 가리지 않은 IP·경로가 남는다.

## 3. Windows 에서 실행

Caddy 실행 파일이 필요하다 (<https://caddyserver.com/download>, 저장소에는 넣지 않는다). 시스템 설정은 바꾸지 않는다.

```powershell
cd C:\dev\CrimeFile\frontend; npm.cmd run build
cd C:\dev\CrimeFile\backend; .venv\Scripts\python.exe -m app.scenario.validate   # 필수. 오류가 있으면 실행하지 않는다
cd C:\dev\CrimeFile
powershell -ExecutionPolicy Bypass -File .\deploy\windows\Start-CrimeFile.ps1 -CaddyPath C:\tools\caddy.exe
# https://localhost:8443  (내부 CA 라 브라우저 경고가 뜬다)
```

Windows 의 기본 실행 정책에서는 `npm` 이 막힐 수 있어(`npm.ps1`) `npm.cmd` 로 적었다. 종료는 Ctrl+C 로 한다. 창을 그냥 닫으면 python·caddy 가 남을 수 있고, 다음 실행 때 포트를 쓰는 PID 를 알려 주며 멈춘다.

`-Domain` 모드에서는 `-Bind` 가 무시되고 Caddy 가 모든 인터페이스의 80·443 에서 듣는다. 이 스크립트는 두 모드 모두 Caddy 관리 API 를 끈다. Linux 서버는 `systemctl reload caddy` 가 관리 API 를 쓰므로 localhost(2019)에만 열어 둔다.

데이터는 `%LOCALAPPDATA%\CrimeFile` 에 생긴다(DB, `server_secret.txt`, 로그, Caddy 내부 CA). 로그온 없이 계속 돌리는 서비스 등록은 다루지 않는다. 공인 도메인은 `-Domain <도메인>` 을 주면 `deploy/Caddyfile` 을 쓰지만 시험하지 않았다.

## 4. 같은 Wi-Fi 휴대폰 시험 (사용자가 직접 실행)

두 방식이 있다. 처음에는 **4-A(HTTP, 인증서 설치 없음)** 를 권장한다. HTTPS·WSS·보안 헤더까지 휴대폰에서 확인하려면 4-B 를 쓴다. 두 방식 모두 집처럼 믿을 수 있는 "개인" 네트워크에서만, 시험하는 동안만 켠다. HTTP 는 같은 망에서 내용을 엿볼 수 있다.

### 4-0. 사전 준비 (처음 한 번, 코드를 새로 받은 뒤에도)

PC 에 Python 3.11 이상과 Node.js 가 있어야 한다. 아래 명령은 PowerShell 에 한 줄씩 붙여 넣고 Enter 를 누른다(시작 버튼 → "PowerShell" 검색). "**관리자** PowerShell" 이라고 적힌 곳만 "관리자 권한으로 실행"으로 연다. 폴더가 `C:\dev\CrimeFile` 이 아니면 경로를 바꾼다.

1. 서버 부품이 설치돼 있는지 확인한다. `ok` 가 나오면 3으로 간다.
   ```powershell
   cd C:\dev\CrimeFile\backend
   ```
   ```powershell
   .venv\Scripts\python.exe -c "import fastapi, uvicorn, websockets; print('ok')"
   ```
2. `ok` 가 안 나오면 설치한다(인터넷 필요). `.venv` 폴더가 이미 있으면 첫 줄은 건너뛴다.
   ```powershell
   python -m venv .venv
   ```
   ```powershell
   .venv\Scripts\python.exe -m pip install -c ..\deploy\requirements.lock -e .
   ```
3. 시나리오를 검사한다. 오류가 나오면 시험하지 않고 개발 담당에게 알린다.
   ```powershell
   .venv\Scripts\python.exe -m app.scenario.validate
   ```
4. 화면 부품을 설치한다(인터넷 필요, 몇 분 걸릴 수 있다). 빨간 `ERR!` 없이 끝나면 된다.
   ```powershell
   cd C:\dev\CrimeFile\frontend
   ```
   ```powershell
   npm.cmd ci
   ```

### 4-A. 간단 방식 (HTTP)

빌드 결과만 여는 `vite preview` 를 쓴다(소스 파일은 열리지 않는다). 이 방식은 PC 의 `localhost` 에서 방 생성과 실시간 연결까지 확인했고, 휴대폰에서는 확인하지 않았다.

이 방식에서는 모든 기기가 백엔드에 한 IP(127.0.0.1)로 보여 조회 실패 제한(10분 30회)을 함께 쓴다. 누군가 방 코드를 계속 틀리면 전원의 조회·입장이 잠시 막힐 수 있다.

1. PC 의 Wi-Fi IPv4 를 확인하고 네트워크 프로필이 "개인"인지 본다.
   ```powershell
   Get-NetIPConfiguration | Where-Object IPv4DefaultGateway | ForEach-Object { $_.IPv4Address.IPAddress }
   ```
   ```powershell
   Get-NetConnectionProfile
   ```
2. 방화벽 허용 (**관리자** PowerShell, 같은 서브넷의 TCP 4173 만):
   ```powershell
   New-NetFirewallRule -DisplayName "CrimeFile LAN HTTP test" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 4173 -Profile Private -RemoteAddress LocalSubnet
   ```
3. 첫 번째 PowerShell 창(서버). `<IP>` 를 1에서 확인한 값으로 바꾼다. 서버를 껐다가 다시 켤 때는 같은 창에서 **마지막 uvicorn 줄만** 다시 실행한다. `SERVER_SECRET` 줄을 다시 실행하면 키가 바뀌어 복구 코드가 무효가 된다.
   ```powershell
   cd C:\dev\CrimeFile\backend
   ```
   ```powershell
   $env:SERVER_SECRET = .venv\Scripts\python.exe -c "import secrets;print(secrets.token_urlsafe(48))"
   ```
   ```powershell
   $env:PUBLIC_BASE_URL = "http://<IP>:4173"
   ```
   ```powershell
   .venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --port 8000 --workers 1 --ws-max-size 4096 --no-proxy-headers --no-access-log --log-level warning
   ```
4. 두 번째 PowerShell 창(화면). 처음 실행할 때 Node.js 에 대한 Windows 방화벽 창이 뜨면 **취소하지 않는다**. 취소하면 차단 규칙이 생기고, 차단 규칙은 2의 허용 규칙보다 우선한다. "개인 네트워크"만 선택해 허용하고, 끝난 뒤 6에서 지운다.
   ```powershell
   cd C:\dev\CrimeFile\frontend
   ```
   ```powershell
   npm.cmd run build
   ```
   ```powershell
   npm.cmd run preview -- --host --port 4173 --strictPort
   ```
5. PC 브라우저에서 `localhost` 가 아니라 `http://<IP>:4173` 으로 열어 방을 만들고, 휴대폰으로 QR 을 찍는다. 아래 체크리스트를 확인한다.
6. 끝나면 두 창에서 Ctrl+C, 방화벽 규칙 해제(관리자):
   ```powershell
   Remove-NetFirewallRule -DisplayName "CrimeFile LAN HTTP test"
   ```
   Node.js 에 생긴 규칙 확인. 접속이 안 되면 `Action` 이 `Block` 인 줄이 있는지 본다.
   ```powershell
   Get-NetFirewallApplicationFilter -Program (Get-Command node.exe).Source -ErrorAction SilentlyContinue | Get-NetFirewallRule | Format-Table Name, DisplayName, Direction, Action, Profile
   ```
   삭제(관리자). 위 표에서 이번 시험 때 생긴 규칙의 `Name` 만 넣는다.
   ```powershell
   Remove-NetFirewallRule -Name "<Name>"
   ```

### 4-B. HTTPS 방식 (Caddy)

1. PC 의 Wi-Fi IPv4 확인:
   ```powershell
   Get-NetIPConfiguration | Where-Object IPv4DefaultGateway | ForEach-Object { $_.IPv4Address.IPAddress }
   ```
2. 네트워크 프로필이 "개인"인지 확인한다: `Get-NetConnectionProfile`. 카페·학교 같은 공용 망에서는 하지 않는다.
3. 방화벽 허용 (**관리자** PowerShell, 같은 서브넷의 TCP 8443 만):
   ```powershell
   New-NetFirewallRule -DisplayName "CrimeFile LAN test" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -Profile Private -RemoteAddress LocalSubnet
   ```
   Caddy 를 처음 실행할 때 Windows 방화벽 창이 뜨면 **취소하지 않는다**. 취소하면 차단 규칙이 생기고, 차단 규칙은 위 허용 규칙보다 우선한다. "개인 네트워크"만 선택해 허용하고, 끝난 뒤 지운다. 규칙 확인(접속이 안 되면 `Action` 이 `Block` 인 줄이 있는지 본다):
   ```powershell
   Get-NetFirewallApplicationFilter -Program C:\tools\caddy.exe -ErrorAction SilentlyContinue | Get-NetFirewallRule | Format-Table Name, DisplayName, Direction, Action, Profile
   ```
   삭제(관리자). 위 표에서 지울 규칙의 `Name` 을 넣는다.
   ```powershell
   Remove-NetFirewallRule -Name "<Name>"
   ```
4. 화면 파일을 만든다. 코드를 새로 받았으면 다시 해야 한다(안 하면 예전 화면이 나오거나 실행되지 않는다).
   ```powershell
   cd C:\dev\CrimeFile\frontend
   ```
   ```powershell
   npm.cmd run build
   ```
5. 실행 (`<IP>` 는 1에서 확인한 값, `C:\tools\caddy.exe` 는 Caddy 를 둔 위치). QR 과 참가 링크의 `PUBLIC_BASE_URL` 은 스크립트가 `https://<IP>:8443` 으로 맞춘다.
   ```powershell
   cd C:\dev\CrimeFile
   powershell -ExecutionPolicy Bypass -File .\deploy\windows\Start-CrimeFile.ps1 -CaddyPath C:\tools\caddy.exe -LanHost <IP> -Bind 0.0.0.0
   ```
6. PC 브라우저에서도 `localhost` 가 아니라 `https://<IP>:8443` 으로 열어 방을 만들고, 휴대폰으로 QR 을 찍는다.
7. 인증서 경고: Android Chrome 은 "고급 → 안전하지 않음으로 이동", iOS Safari 는 "세부사항 보기 → 이 웹 사이트 방문".
8. 경고를 넘겨도 실시간 연결(WSS)이 안 되면(iOS 에서 흔하다) 화면에 주기적 갱신으로 표시된다. WSS 까지 시험하려면 `%LOCALAPPDATA%\CrimeFile\caddy-data\caddy\pki\authorities\local\root.crt` 를 휴대폰에 **임시로** 설치한다. `root.key` 는 절대 옮기지 않는다.
   - iOS: 파일을 열어 프로파일 설치 → 설정 > 일반 > 정보 > 인증서 신뢰 설정에서 켠다.
   - Android: 설정 > 보안 > 암호화 및 사용자 인증 정보 > 인증서 설치 > CA 인증서 (기기마다 메뉴 이름이 다르다).
9. 끝나면: Ctrl+C, 휴대폰의 인증서 삭제, 방화벽 규칙 해제(관리자), 필요 없으면 `%LOCALAPPDATA%\CrimeFile` 삭제. 3의 방화벽 창에서 생긴 caddy.exe 규칙도 확인해 지운다.
   ```powershell
   Remove-NetFirewallRule -DisplayName "CrimeFile LAN test"
   ```

### 체크리스트 (Android Chrome / iOS Safari 각각, 아직 아무것도 확인하지 않음)

"통과 기준"대로면 칸에 `O`, 아니면 `X` 를 적고 무엇이 보였는지 남긴다. 해 보지 않은 것은 비워 둔다. 휴대폰 메뉴 이름은 기종·버전마다 다를 수 있다. 게임 화면의 항목은 아래 "플레이 테스트"를 하면서 함께 본다.

#### 입장

| 항목 | 방법 | 통과 기준 | Android | iOS |
| --- | --- | --- | --- | --- |
| QR 인식 | 기본 카메라로 로비의 "초대 QR" 을 비춘다 | 참가 화면이 열리고 방 코드가 맞다 | [ ] | [ ] |
| 닉네임 입력 | 입력칸을 눌러 한글 닉네임을 쓴다 | 키보드가 올라와도 "참가" 를 누를 수 있고, 화면이 저절로 확대되어 남지 않는다 | [ ] | [ ] |
| 동시 입장 | 4~6대가 입장하고 모두 준비, 방장이 시작 | 모든 기기의 참가자 목록·준비 수가 같고, 몇 초 안에 함께 게임 화면으로 넘어간다 | [ ] | [ ] |
| 연결 표시 | 로비와 게임 화면 위쪽의 연결 표시를 읽는다 | "연결됨". "주기적 갱신" 이면 X 로 적고 방식(4-A/4-B)을 함께 적는다 | [ ] | [ ] |
| 복사 버튼 | "초대 링크 복사" 와 "코드 복사" 를 누르고 메모 앱에 붙여 넣는다 | "복사됨" 이 보이고 같은 내용이 붙는다. "복사 실패" 면 X | [ ] | [ ] |
| 카카오톡 등 인앱 브라우저 | 초대 링크를 채팅방에 보내고 채팅에서 바로 눌러 입장한다. 그 뒤 같은 링크를 Chrome/Safari 에서 연다 | 입장과 진행이 된다. 다른 브라우저에서는 **같은 좌석으로 이어지지 않고** 참가 화면이 나오는 것이 정상이다(입장 정보는 브라우저마다 따로 저장된다). 결과를 적고, 실제 게임은 "다른 브라우저로 열기" 로 Chrome/Safari 에서 입장한다 | [ ] | [ ] |
| 시크릿(비공개) 모드 | 시크릿 탭으로 입장해 새로고침한 뒤, 시크릿 탭을 모두 닫고 다시 연다 | 새로고침해도 좌석이 유지된다. 모두 닫으면 좌석 정보가 사라지는 것이 정상이며 복구 코드로 돌아올 수 있다 | [ ] | [ ] |

#### 화면과 조작

| 항목 | 방법 | 통과 기준 | Android | iOS |
| --- | --- | --- | --- | --- |
| 글자 크기 125~200% | Android Chrome: 오른쪽 위 점 3개 → 설정 → 접근성 → 텍스트 크기. iOS Safari: 주소창의 "가가"(또는 aA, 페이지 메뉴) → 글자 크게(+). 끝나면 100% 로 되돌린다 | 남은 시간이 계속 보이고, 탭·버튼을 누를 수 있고, 글자가 겹치거나 옆으로 잘리지 않는다 | [ ] | [ ] |
| 가로/세로 회전 | 자동 회전을 켜고 게임 화면, 이미지 확대 화면, 메모 입력 중에 돌렸다가 되돌린다 | 화면이 깨지지 않고, 가로에서도 내용을 스크롤해 볼 수 있고, 입력하던 글이 남아 있다 | [ ] | [ ] |
| 하단 버튼 | 화면을 맨 아래까지 내린다 | 마지막 버튼이 홈 표시줄·주소창에 가리지 않고 눌린다 | [ ] | [ ] |
| 역할 카드 "누르고 있는 동안 보기" | "내 역할" 탭(역할 확인 단계에는 "진행" 탭)에서 버튼을 3초 넘게 누른다 | 누르는 동안만 내용이 보이고, 손을 떼면 가려진다. 길게 눌러도 복사·공유 메뉴나 돋보기, 글자 선택이 뜨지 않는다 | [ ] | [ ] |
| 긴 역할 카드 읽기 | "계속 보기" 를 켜고 끝까지 읽은 뒤 "맨 위로", "가리기" 를 눌러 본다. 다시 켜고 다른 탭에 갔다 오고 화면도 한 번 껐다 켠다 | 끝까지 스크롤해 읽힌다. 두 버튼이 동작한다. 탭을 옮기거나 화면을 끄면 다시 가려진다 | [ ] | [ ] |
| 당겨서 새로고침 | 게임 화면 맨 위에서 아래로 끌어당긴다 | 새로고침돼도 같은 방·같은 좌석으로 돌아오고, 남은 시간이 다른 기기와 같고, 저장된 메모가 남아 있다. 역할 카드는 가려진 상태다 | [ ] | [ ] |
| 뒤로 가기: 이미지·시트 | 이미지를 크게 연 상태, 투표 확정 창을 연 상태에서 뒤로 가기 버튼·가장자리 쓸기를 한다 | **열린 이미지·창만 닫히고** 게임 화면에 남는다 | [ ] | [ ] |
| 뒤로 가기: 게임 화면 | 아무것도 열지 않은 게임 화면에서 뒤로 간다 | 홈으로 나가더라도 홈의 "이어하기" → "이 방으로 돌아가기" 로 같은 방·좌석에 돌아온다. QR·링크로 바로 들어온 경우에는 사이트를 벗어날 수 있으며, 같은 링크를 다시 열면 이어진다 | [ ] | [ ] |

#### 증거함과 이미지

EP.00 의 이미지는 아주 작은 시험용이라 로딩 시간과 데이터 사용량은 EP.00 으로 판단할 수 없다. 본편 이미지를 넣은 뒤 다시 본다.

| 항목 | 방법 | 통과 기준 | Android | iOS |
| --- | --- | --- | --- | --- |
| 이미지 확대 | 사진 증거(2차 조사에서 "레인" 을 고른 사람)를 눌러 두 손가락으로 확대·이동, 두 번 두드리기, "닫기" | 확대·이동이 되고 뒤의 화면이 함께 움직이지 않으며 닫으면 보던 자리다 | [ ] | [ ] |
| 증거함 메모 + 키보드 | "증거함" 탭의 "내 메모" 에 여러 줄을 쓴다 | 쓰는 줄이 키보드에 가리지 않고, 입력을 멈추면 "저장됨" 이 보인다. 남은 시간도 확인할 수 있다 | [ ] | [ ] |
| 큰 이미지 로딩 (본편 이미지) | 처음 여는 이미지가 다 보일 때까지 초를 잰다. 여러 장을 연달아 열고 탭을 오간다 | 몇 초 안에 보인다(걸린 시간을 적는다). 브라우저가 탭을 강제로 새로고침하거나 "페이지를 표시할 수 없음" 이 뜨지 않는다 | [ ] | [ ] |
| 데이터 사용량 (본편 이미지) | Android: 설정 → 앱 → Chrome → 데이터 사용량을 한 판 전후로 적는다. iOS 는 Wi-Fi 의 앱별 사용량 화면이 없어 "미측정" 으로 적는다 | 한 판에 늘어난 양을 적는다. 요금제에서 감당하기 어려우면 X (6절: 합성 고해상도 이미지는 1인 약 110MB) | [ ] | [ ] |

#### 끊김과 복귀

| 항목 | 방법 | 통과 기준 | Android | iOS |
| --- | --- | --- | --- | --- |
| 화면 끄기 | 전원 버튼으로 1분, 다음에는 10분 껐다 켠다 | 새로고침 없이 몇 초 안에 현재 단계로 갱신되고 남은 시간이 다른 기기와 같다 | [ ] | [ ] |
| 앱 전환 | 카카오톡 등 다른 앱을 1~2분 쓰고 돌아온다 | 위와 같다 | [ ] | [ ] |
| 전화·알림 끼어들기 | 게임 중 전화를 걸어 받고 끊는다. 알림 창을 내렸다 올린다 | 같은 화면으로 돌아와 갱신되고, 입력하던 메모가 남아 있다 | [ ] | [ ] |
| Wi-Fi 끊김 | 메모를 쓰다가 Wi-Fi 를 20초 끄고 다시 켠다 | 끊긴 동안 "재연결 중" 같은 안내가 보이고, 다시 켜면 이어지며 쓴 메모가 사라지지 않고 "저장됨" 이 된다 | [ ] | [ ] |
| 서버 재시작 | PC 의 서버 창에서 Ctrl+C, 10초 뒤 다시 실행(4-A 는 uvicorn 줄만, 4-B 는 실행 명령) | 새로고침 없이 다시 연결되고 같은 단계에서 이어진다 | [ ] | [ ] |
| 복구 코드 | 게임이 시작된 뒤 "내 역할" 탭 맨 아래 "접속 복구 코드" → "복구 코드 발급"(로비에는 없다). 코드와 좌석 번호(게임 화면 위쪽 닉네임 옆)를 적고, 다른 기기에서 홈의 "코드로 참가" 에 방 코드를 넣은 뒤 "접속 복구" 에 입력한다 | 새 기기에 같은 좌석·역할·증거가 보이고, 원래 기기에는 입장 정보가 유효하지 않다는 안내가 나온다. 코드는 한 번만 쓸 수 있다 | [ ] | [ ] |
| 바깥 망에서 접속 | 휴대폰 Wi-Fi 를 끄고(4G/5G) 같은 주소를 연다 | 열리지 **않는다** | [ ] | [ ] |

#### 투표와 결과

| 항목 | 방법 | 통과 기준 | Android | iOS |
| --- | --- | --- | --- | --- |
| 비밀 투표 | 대상을 고르고 "투표 확정" 창에서 확정한다 | 후보와 버튼이 모두 보이고, 확정 뒤 "투표 완료" 가 된다. 다른 사람의 선택은 보이지 않는다 | [ ] | [ ] |
| 동률 재투표 (선택) | 표를 같게 나눈다 | 재토론 뒤 동률 후보만으로 다시 투표한다 | [ ] | [ ] |
| 결과·진상 | 결과 공개를 기다리고, 진상을 끝까지 넘긴다(또는 "한 번에 모두 보기") | 모든 기기가 같은 결과를 보이고, 긴 글이 끝까지 읽히며 갑자기 맨 위로 튀지 않는다 | [ ] | [ ] |

### 플레이 테스트 (4~6명이 EP.00 한 판, 10~15분)

준비: 4-A 또는 4-B 로 켠 뒤, 사람마다 휴대폰 1대(방을 만든 기기도 참가자 1명이다). 가능하면 Android 와 iPhone 을 섞는다. 진행자 1명은 기록을 맡는다.

1. 방장이 "사라진 트로피" 와 인원(4·5·6)을 골라 방을 만들고 **방 코드를 적어 둔다**.
2. 나머지는 QR 로 입장한다. 모두 준비를 누르고 방장이 시작한다.
3. 아래 순서로 진행된다. 시간이 남으면 전원이 "다음 단계로 진행" 에 동의해 넘길 수 있는 단계가 있다.

   | 순서 | 단계 | 제한 시간 |
   | --- | --- | --- |
   | 1 | 역할 확인 (남에게 보이지 않게) | 60초 |
   | 2 | 사건 브리핑 | 45초 |
   | 3 | 자기소개 | 90초 |
   | 4 | 1차 조사 (2회) | 120초 |
   | 5 | 1차 토론 | 150초 |
   | 6 | 2차 조사 (2회) | 100초 |
   | 7 | 최종 토론 | 150초 |
   | 8 | 비밀 투표 | 60초 |
   | 9 | 결과 공개 (동률이면 재토론·재투표) | 자동 |

4. 첫 판은 **설명하지 않고** 지켜본다. 두 번째 판에서 위 체크리스트의 끊김·복귀 항목을 일부러 해 본다.
5. 기록할 것:
   - 날짜, 방식(4-A/4-B), 인원, 기기별 기종·OS·브라우저
   - 시작~종료 시각, 시간이 모자라거나 남은 단계
   - 설명 없이 못 한 행동, 잘못 누른 버튼, 질문이 나온 문구
   - 연결 표시가 "연결됨" 이 아니었던 때, 새로고침·튕김·오류 문구(그대로 옮겨 적는다)
   - 증거 글자·이미지가 읽기 어려웠던 곳, 기기마다 다르게 보인 것
   - 범인 지목 결과, 재투표 여부, "다시 하고 싶은가" 와 한 줄 소감

기록과 화면 캡처에는 PC 의 IP, 실명, 방 코드·복구 코드가 들어가지 않게 가리고, 저장소에 넣을 때는 한 번 더 확인한다. 결과를 채우기 전까지 이 절의 모든 항목은 **미검증**이다.

## 5. 로컬 검증 결과

2026-12-08, 최종 코드와 새 `npm.cmd run build` 결과. 개발 PC(Windows 10), Caddy 2.11.9 + uvicorn 1프로세스, `Caddyfile.lan`(127.0.0.1, 내부 CA, HSTS 만 운영 값으로 설정). curl 은 `--cacert`, WSS 클라이언트도 같은 CA 로 인증서를 검증했다. 재현:

```powershell
backend\.venv\Scripts\python.exe tools\ops\verify_local.py --caddy <caddy.exe> --work <임시 폴더>
backend\.venv\Scripts\python.exe tools\ops\browser_check.py --caddy <caddy.exe> --work <임시 폴더>
```

`verify_local.py` 21/21 통과:

| 항목 | 결과 |
| --- | --- |
| HTTPS 정적 프런트·SPA fallback·해시 파일 immutable 캐시 | 통과. 없는 `/assets/*` 는 404 |
| 보안 헤더 (문서·API·401·404·502) | HSTS, CSP, `no-referrer`, `nosniff`, `X-Frame-Options DENY` 가 한 번씩, `Server` 없음 |
| CA 를 주지 않은 curl | 거부 (exit 60) |
| 프록시 본문 한도 | 70KB 요청 413 |
| 비공개 파일 비노출 | 경로 순회 포함 166개 요청에서 누출 0. 200 응답 144개는 모두 `index.html` |
| 같은 IP 6인 | WSS 12개(전원 중복 접속) 모두 시작 상태 수신 |
| XFF 위조 | 매번 다른 XFF 를 보내도 XFF 없이 보낸 것과 같은 32번째 요청부터 429. 남의 IP 를 XFF 에 넣어도 그 IP 는 잠기지 않음 |
| WS 유휴 | 92초 유지(ping 3회), 이후 push 수신. 6분(362초) 유지는 이전 빌드에서 확인했고 이번에는 짧게 돌렸다 |
| 서버 강제 종료 후 재시작 | 중단 중 502, 같은 토큰으로 재접속해 같은 라운드. 종료부터 상태 수신까지 약 4초 |
| 온라인 백업 | 쓰기가 계속되는 중 5회 백업, 3개 보존 |
| 손상 → 복구 | 손상된 DB 로는 앱이 시작되지 않음, 복구 후 방·참가자 수 일치. 손상된 백업은 거부하고 DB 불변. 실행 중 복구 거부 |
| 로그 | 토큰·복구 코드·비밀키·방 코드 없음 |

`browser_check.py` (헤드리스 Chrome 임시 프로필, 인증서 오류 무시는 여기서만, 같은 새 빌드): CSP 위반 0, 콘솔 오류 0, 보안 컨텍스트, 로비 QR 표시, 게임 이미지(blob) 4개 디코딩·깨진 이미지 0, WSS 상태 프레임 21개, 주기적 갱신(폴백) 표시 없음, 인라인 스크립트 주입은 차단. 역할 확인부터 1차 토론까지의 화면만 거쳤다(투표·결과 화면은 거치지 않음). 모바일 크기 에뮬레이션이며 실제 휴대폰이 아니다.

그 밖에 `Start-CrimeFile.ps1` 을 공백 있는 데이터 경로로 실행해 HTTPS 응답·방 생성·종료 시 포트 해제를 확인했고, IP 주소(127.0.0.1)로 접속하는 경우의 인증서와 WSS 도 확인했다. `backend/tests/deploy` 는 백업·복구와 설정 필수 항목을 검사한다(Caddy 문법 검사는 `CADDY_BIN` 이 있을 때만).

## 6. 자원 측정

원자료: `reports/phase5/resources.json` (`tools/ops/measure_resources.py`). **개발 PC(6 논리 CPU, 루프백) 측정이며 서버나 무선망 성능이 아니다.** CPU 는 코어 1개 = 100% 이고 부하 생성기도 같은 PC 를 쓴다. 방마다 6명이 합성 시나리오 한 판을 끝까지 했고(라운드를 8~25초로 줄여 행동이 실제보다 훨씬 몰린다), 모든 경우에 전원이 종료 화면까지 갔으며 WS 조기 끊김은 없었다. 최종 코드로 다시 잰 값이고 다른 개발 작업 없이 측정했다(평소 쓰는 브라우저는 열려 있었다).

| 상황 | 앱 CPU 평균/1초 최대 | 앱 메모리 최대 | Caddy CPU 평균 / 메모리 최대 | 쓰기 p50/p95/p99 | 상태 조회 p95 | 이미지 p95 | HTTP 오류 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 유휴 (방 0) | 0.2% / 1.6% | 59.9MB | 0.0% / 34.9MB | - | - | - | - |
| 로비 10방(WS 60) 유휴 | 1.8% / 46.9% | 71.0MB | 1.2% / 45.0MB | - | - | - | - |
| syn-bulk 방 1 | 12.3% / 57.8% | 67.3MB | 4.8% / 46.6MB | 26/59/71ms | 43ms | - | 0 |
| syn-bulk 방 5 | 53.2% / 196.9% | 81.8MB | 13.4% / 60.1MB | 78/246/304ms | 105ms | - | 0 |
| syn-bulk 방 10 | 95.0% / 226.6% | 104.2MB | 23.0% / 75.4MB | 484/841/905ms | 147ms | - | 0 |
| syn-hires 방 1 | 11.0% / 62.5% | 66.2MB | 7.6% / 50.9MB | 26/57/71ms | 49ms | 113ms | 0 |
| syn-hires 방 5 | 46.8% / 153.1% | 99.0MB | 22.2% / 63.3MB | 47/114/177ms | 57ms | 790ms | 0 |
| syn-hires 방 10 | 73.3% / 218.8% | 97.4MB | 31.4% / 77.3MB | 118/415/593ms | 329ms | 6091ms | 409×38 |

- 메모리는 앱 59.9~104.2MB, Caddy 는 77.3MB 이하라 1GB 서버에 들어간다(OS 제외 측정).
- **권장 동시 방 수: 6인 방 5개 이하.** `syn-bulk`(Variant 당 증거 42개·장문) 10방에서 앱이 코어 하나를 거의 다 쓰고(평균 95%) 쓰기 p50 이 약 0.5초, p99 가 약 0.9초다. 오류는 없었지만 CPU 여유가 없다. 5방은 평균 53%, 쓰기 p99 0.3초다. 서버 CPU 가 이 PC 보다 느리면 더 낮게 잡는다.
- 이전 빌드의 측정에서는 `syn-bulk` 10방의 쓰기 p99 가 5.6초였고 503 `server_busy` 가 16건 있었다. 최종 코드에서는 0.9초, 0건이다. 각각 한 번씩 잰 값이라 차이의 원인은 따로 분리해 확인하지 않았다.
- `syn-hires` 10방의 409 38건은 `stale_round` 19건과 `not_ready_stage` 19건이다. 단계가 넘어간 뒤 도착한 행동이며, 줄여 놓은 라운드 시간 안에 이미지 다운로드가 밀린 영향으로 본다(추정).
- 전송량(1인 1판): 이미지 107.0~112.5MB(`syn-hires`: 이미지 34개 118.0MB). 6인 한 판이 약 670MB 다. 앱은 이미지를 `no-store` 로 내려 다시 열 때마다 또 받으므로 이 값은 하한이다. 루프백에서도 10방이면 이미지 p99 가 17초였다(이때 부하 생성기도 메모리 3.2GB·코어 하나 가까이를 써서 지연에 섞여 있다). **본편 이미지는 장당 수백 KB 로 줄이는 것이 좋다.**
- 상태 데이터(1인 1판, 압축 전, 시험용 5초 주기 조회 포함): `syn-bulk` 는 WS 약 5~6MB + JSON 응답 2.5~2.6MB, `syn-hires` 는 WS 0.7~0.8MB. 브라우저는 WS 압축을 협상할 수 있지만 실제 절감량은 재지 않았다.
- DB: 빈 상태 140KB, 한 판을 끝낸 10방(`syn-bulk`) 912KB (방당 약 77KB). 방은 정리되므로 디스크는 문제가 되지 않는다.

## 7. 운영 비용 (확인일 2026-12-08)

요금·무료 한도는 바뀐다. 세금·환율은 넣지 않았다. 가입·결제는 하지 않았고 콘솔의 실제 청구 조건은 확인하지 않았다.

| 선택지 | 월 비용 | 사양·한도 | 주의 | 출처 |
| --- | --- | --- | --- | --- |
| 집 PC + 같은 Wi-Fi (§4) | 0 | PC 사양 | PC 가 켜져 있어야 함, 인증서 경고. 전기료 미확인 | |
| Oracle Cloud Always Free | 0 | Arm A1 합계 2 OCPU/12GB(월 1,500 OCPU시간·9,000GB시간) 또는 AMD Micro 2대(각 1GB), 블록 200GB, 송신 10TB | 7일간 CPU·네트워크(A1 은 메모리도) 사용률이 20% 미만이면 회수될 수 있다. 이 앱은 대부분 유휴라 해당될 가능성이 높다. 인스턴스 확보 가능 여부 미확인 | <https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm> |
| Google Cloud 무료 등급 | 0 (외부 IPv4 요금은 미확인) | e2-micro 1대(us-west1·us-central1·us-east1), 표준 디스크 30GB, 송신 월 1GB | 미국 리전이라 지연이 크다. 1GB 는 고해상도 이미지 게임 한 판에도 모자랄 수 있다(§6) | <https://docs.cloud.google.com/free/docs/free-cloud-features> |
| AWS Lightsail | $5 / $7 / $12 | 0.5GB·20GB·1TB / 1GB·40GB·2TB / 2GB·60GB·3TB (공인 IPv4 포함) | 일부 리전은 전송량 절반 | <https://aws.amazon.com/lightsail/pricing/> |
| Hetzner CX23 / CAX11 | €5.99 / €6.49 (부가세 별도, IPv4 포함) | 2 vCPU·4GB·40GB·20TB | 확인 시점에 페이지가 두 상품을 "현재 이용 불가"로 표시. 유럽 리전 지연 | <https://www.hetzner.com/cloud/cost-optimized/> |
| 도메인: DuckDNS 하위 도메인 | 0 | `<이름>.duckdns.org` | 유료 도메인 가격은 미확인 | <https://www.duckdns.org/about.jsp> |
| 인증서: Let's Encrypt | 0 | Caddy 가 자동 발급·갱신 | 도메인 필요 | <https://letsencrypt.org/about/> |

권장: 가끔 하는 모임이면 집 PC(§4). 상시 공개가 필요하면 1GB 이상 인스턴스 하나(측정한 메모리 사용량은 §6)와 DuckDNS 로 시작하고, 이미지를 줄여 전송량을 낮춘다.

## 8. 미검증

- Linux 실서버: systemd 유닛·타이머·journald 설정, §2 의 설치·업데이트·롤백·업로드 명령, `requirements.lock` 을 쓴 설치, 리눅스용 Caddy 에서의 설정 동작
- 공인 도메인과 Let's Encrypt 발급, HTTP→HTTPS 리다이렉트, HTTP/3
- 실제 휴대폰(Android Chrome, iOS Safari), 무선망 지연·끊김, 방화벽 명령, LAN IP 로의 접속
- 몇 시간 단위의 장시간 운영, 로그 파일이 실제로 순환 크기에 도달하는 경우, 디스크 가득 참
- CDN·2단 프록시
