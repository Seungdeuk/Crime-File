# CRIME FILE Ubuntu VM 대안

현재 v1.0은 Cloud Run과 PostgreSQL을 사용한다. 이 폴더는 독립적인 Ubuntu VM과 SQLite를 위한 별도 구성이다. 여기의 백업 도구를 운영 PostgreSQL에 사용하지 않는다. [현재 운영 절차](../../docs/V1_OPERATIONS.md)를 먼저 확인한다.

2026년 12월 17일 기준 신규 전용 Oracle Cloud Ubuntu VM 한 대를 대상으로 한다. 가입·비용 확인·서버 생성·인증서 약관 동의는 실제 운영자와 진행한다. 이 안내의 주소 표기는 예시이며 실제 배포 성공 여부는 마지막 점검에서 확인한다.

## 1. 서버 선택과 비용

[Oracle Always Free 한도](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)는 홈 리전의 A1 전체에 월 1,500 OCPU시간과 9,000GB시간, 부트 포함 블록 스토리지 합계 200GB를 제공한다. 다른 VM이 없는 계정에서 **VM.Standard.A1.Flex 1 OCPU, 메모리 4GB, 기본 성능 부트 볼륨 50GB, Ubuntu 24.04 ARM64** 한 대를 권장한다. 31일 내내 켜면 744 OCPU시간과 2,976GB시간이다. 콘솔에서 선택 이미지와 부트 볼륨, IPv4, 네트워크를 포함해 무료 적용과 예상 비용 0을 확인할 때만 진행한다. 결제 계정 전환, 예약 용량, 부가 백업 정책, 로드밸런서, 유료 이미지와 DNS를 사용하지 않는다. 체험 크레딧으로만 0이 되는 자원은 제외한다.

[Oracle 가입 안내](https://www.oracle.com/cloud/free/faq/)에 따라 본인이 인증한다. A1이 부족하면 홈 리전의 다른 가용 도메인을 확인하거나 기다린다. 7일간 저사용 조건을 충족한 무료 VM은 회수될 수 있다. 상시 접속을 보장하는 상품은 아니다. 별도 승인 후의 대안은 [DigitalOcean 1GiB 월 6달러](https://www.digitalocean.com/pricing/droplets)와 [Lightsail Linux 공인 IPv4 1GB 월 7달러](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-bundles.html)다. 세금·초과 사용료·추가 백업은 별도일 수 있다. x86으로 옮기면 이 ARM64 패키지의 휠을 다시 준비해야 한다.

## 2. 계정 준비 후 최초 1회

- [인스턴스 만들기](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/launchinginstance.htm)에서 인터넷 게이트웨이에 연결된 공용 서브넷을 사용한다. 라우팅과 보안 목록, NSG의 합산 허용 규칙을 확인한다. 최초에는 TCP 22를 관리자의 현재 공인 IP 한 개에만 허용한다. IPv6는 사용하지 않는다. 콘솔에서 만든 SSH 키의 개인키는 Windows 사용자 전용 위치에 보관한다. 본인이 만든 키를 쓰면 공개키만 등록한다. 채팅·Git·서버에 개인키를 올리지 않는다.
- [공인 IPv4 안내](https://docs.oracle.com/en-us/iaas/Content/Network/Tasks/managingpublicIPs.htm)에 따르면 인스턴스의 임시 공인 IP도 중지·시작 시 그대로 유지된다. VM 교체 이후에도 고정하려면 비용이 없다고 확인된 예약 공인 IPv4를 최초 인증서 발급 전에 연결한다. 주소가 바뀌면 HTTPS와 기존 초대 링크에 영향을 준다.
- Windows에서 `ssh -i <개인키> ubuntu@<공인IP>`로 접속한다. 콘솔의 호스트 키 지문과 대조한다. 가상 서버 안에서 `sudo sshd -T`로 공개키 인증 활성화, 비밀번호·키보드 대화형 인증과 root 직접 로그인 비활성화를 확인한다. 설정 변경 전 두 번째 SSH 세션을 확보한다.
- [OCI Ubuntu 방화벽 주의사항](https://docs.oracle.com/en-us/iaas/Content/Compute/known-issues.htm)에 따라 UFW나 iptables 초기화를 사용하지 않는다. 기존 iSCSI·메타데이터·SSH 관련 규칙을 보존한다. 기존 `/etc/iptables/rules.v4`를 새 이름으로 백업한 뒤 INPUT의 최종 거부 규칙 앞에만 TCP 80·443 허용을 추가한다. `sudo iptables-restore --test /etc/iptables/rules.v4` 확인 후 적용하고 두 번째 SSH 연결을 다시 확인한다. 외부에는 8000·2019·DB 포트를 열지 않는다.

## 3. 파일 전송과 최초 설치

Windows PowerShell의 프로젝트 루트에서 실행한다. 최초 출시 파일은 이미 별도로 만들어 두었다. 이후 빌드에는 `deploy\cloud\Prepare-Cloud.ps1`을 사용한다. npm 의존성이 없는 PC는 frontend에서 먼저 `npm.cmd ci`를 실행한다. 서버에는 Node.js가 필요하지 않다.

```powershell
$root = Join-Path $env:LOCALAPPDATA 'CrimeFile'
$vm = Read-Host '공인 IPv4'
$key = Read-Host '개인키 파일 경로'
$release = Read-Host '배포 tar.gz 절대 경로'
$backup = Read-Host '선택한 백업 tar.gz 절대 경로'
Get-FileHash -LiteralPath $release,$backup
ssh -i $key "ubuntu@$vm" 'umask 077 && mkdir -m 700 ~/cf-initial'
scp -i $key $release "ubuntu@${vm}:cf-initial/release.tar.gz"
scp -i $key $backup "ubuntu@${vm}:cf-initial/data.tar.gz"
```

첫 이전 직전 로컬에서 추가 플레이했다면 먼저 로컬 게임 진행을 마치고 최신 스냅샷을 새로 만든다. 백업은 서버 키가 포함된 **암호화되지 않은** 비공개 파일이다. 로그인 사용자 전용 폴더와 암호화 저장 장치에 보관하고 SSH로만 전송한다.

```powershell
$live = Join-Path $root 'QuickTunnel\play'
backend\.venv\Scripts\python.exe -I -B deploy/cloud/backup.py create --db "$live\rooms.db" --scenarios private_scenarios --secret "$live\server_secret.txt" --dest "$root\CloudBackups"
```

이후 명령은 원격 Ubuntu 안에서 실행한다. 원본 두 파일의 SHA-256을 각각 Windows 결과와 대조한다. 불일치 시 중지한다. 기존 서비스를 쓰는 VM에는 설치하지 않는다. 전용 서버에만 적용하는 journal 제한은 시스템 전체에 영향을 준다.

```bash
cd ~/cf-initial
sha256sum release.tar.gz data.tar.gz
mkdir -m 700 unpack
tar --no-same-owner -xzf release.tar.gz -C unpack
cd unpack
sha256sum --quiet -c SHA256SUMS
read -rp '공인 IPv4 ' ip
sudo bash ops/install.sh "$ip" ../data.tar.gz
```

설치 후 OCI 수신 규칙에 TCP 80·443을 추가한다. 80은 인증서 확인과 HTTPS 전환용이다. 설치 도중 실패했다면 기존 폴더를 지우거나 중복 설치하지 말고 실패 지점부터 확인한다. [Let's Encrypt IP 인증서 안내](https://letsencrypt.org/2026/03/11/shorter-certs-certbot)에 따라 Certbot에서 약관을 직접 확인한다. IP 인증서는 약 6일간 유효하며 갱신 타이머가 매일 두 번 확인한다.

```bash
sudo bash /opt/crimefile/current/ops/edge.sh issue
sudo systemctl is-active caddy crimefile crimefile-backup.timer crimefile-renew.timer
sudo systemctl list-timers 'crimefile-*'
curl --fail "https://$ip/api/health"
curl --fail "https://$ip/api/config"
```

브라우저의 주소는 `https://<공인IPv4>/`이다. 인증서 경고가 뜨면 접속을 중단한다. 처음 배포할 때는 합성 시험 환경과 비공개 운영 백업을 분리한다. 원래 로컬 접속과 주소가 달라 휴대폰의 저장된 세션이 자동으로 옮겨지지 않는다.

## 4. 시작·종료와 장애 점검

- 시작은 `sudo systemctl start crimefile`, 중지는 `sudo systemctl stop crimefile`, 앱 재시작은 `sudo systemctl restart crimefile`이다. 앱 중지 중에도 인증서 갱신을 위해 Caddy와 타이머는 유지한다. VM을 장기간 중지하면 다시 켤 때 인증서 유효기간을 점검한다.
- `sudo systemctl status crimefile caddy`, `sudo journalctl -u crimefile -u crimefile-backup -u crimefile-renew --since today`, `df -h /`, `sudo du -sh /opt/crimefile/releases /var/backups/crimefile`로 상태를 확인한다. 운영 로그를 그대로 공유하지 않는다. 릴리스는 자동 삭제하지 않는다.
- 키·DB·시나리오가 없거나 진행 중인 방의 해시가 다르면 시작하지 않는다. 원래 조합을 복원한다. 실행기는 루프백의 단일 Uvicorn과 Caddy만 사용한다. IMDS를 포함해 불필요한 외부 프록시 경로를 추가하지 않는다.
- 서비스가 활성화된 상태에서 재부팅 후 다시 연결하여 위 네 유닛을 확인한다. 기존 방의 역할·조사 기록과 재접속을 확인한다. 관리자 PC를 종료한 뒤 LTE·5G 실기기에서 첫 화면과 기존 초대 링크, QR, 네 명의 실시간 상태를 검증한다.

## 5. 업데이트와 롤백

Windows에서 `deploy\cloud\Prepare-Cloud.ps1`로 새 버전을 생성한다. 새 비공개 전송 폴더를 만들고 **코드 압축만** SSH로 옮겨 SHA-256을 대조하고 새 디렉터리에 푼다. 플레이 중인 방이 없는 시점을 고른다.

```bash
sudo bash ops/activate.sh
readlink -e /opt/crimefile/current
sudo systemctl status crimefile
# 직전 코드 복귀가 필요할 때만 실행
sudo bash /opt/crimefile/current/ops/activate.sh rollback
```

릴리스 전환 전에 기존 데이터 백업과 진행 방 호환성을 확인한다. 새 앱의 로컬 상태 확인에 실패하면 이전 코드로 복귀를 시도한다. DB를 과거 시점으로 되돌리는 작업은 별도다. DB 구조가 바뀌면 복구 호환성부터 검토한다. 앱 업데이트는 systemd·Caddy·방화벽 설정을 덮어쓰지 않는다. 해당 파일을 변경한 버전이라면 별도 비교와 반영이 필요하다.

## 6. 백업과 복구

`sudo systemctl start crimefile-backup.service`로 즉시 백업한다. 매일 서버 시각 04시 30분부터 10분 이내에도 실행한다. `/var/backups/crimefile/`에 자동·수동 합산 최근 14개를 유지한다. 서버 손실에 대비해 검증된 복사본을 별도 암호화 저장소에도 보관한다. 현재 서버 안의 자동 백업만으로 VM 회수에 대비할 수 없다.

아래 복구는 선택한 백업 시점의 새 폴더를 만든다. 현재 데이터는 보존한다. 복원 전 최신 상태를 별도로 보관하고, 복원 중에는 외부 참가를 중지한다.

```bash
sudo systemctl start crimefile-backup.service
sudo systemctl stop crimefile-backup.timer crimefile
read -rp '복구할 백업 절대경로 ' snapshot
next=$(sudo mktemp -d /var/lib/crimefile-recovery.XXXXXXXX)
sudo python3 -I -B /opt/crimefile/current/ops/backup.py restore --archive "$snapshot" --dest "$next/new"
sudo install -d -m 0700 -o crimefile -g crimefile "$next/new/db"
sudo mv "$next/new/rooms.db" "$next/new/db/rooms.db"
sudo chown crimefile:crimefile "$next/new/db/rooms.db"
sudo chmod 0600 "$next/new/db/rooms.db"
sudo chgrp crimefile "$next/new" "$next/new/server_secret.txt"
sudo chmod 0750 "$next/new"
sudo chmod 0640 "$next/new/server_secret.txt"
sudo chgrp -R crimefile "$next/new/scenarios"
sudo chmod -R u=rwX,g=rX,o= "$next/new/scenarios"
sudo mv /var/lib/crimefile "$next/previous" && sudo mv "$next/new" /var/lib/crimefile
sudo systemctl start crimefile crimefile-backup.timer
```

한 줄이라도 실패하면 다음 명령을 진행하지 않는다. 앱 기동 실패 시 앱을 중지하고 실패본은 별도 이름으로 보존한 뒤 `$next/previous` 폴더를 원래 위치에 되돌린다. 백업 보존 한도로 기존 스냅샷이 순환되므로 장기 보존할 백업은 복구 전에 별도로 복사한다.

## 7. 새 에피소드 등록

기존 에피소드를 덮어쓰지 않는다. 운영자가 승인한 완성 패키지 하나를 비공개 전송 폴더에 준비한다. 내부 링크와 원본 ZIP, 검수 보고서, 숨김 파일은 제외한다. 당장 진행 중인 방이 없을 때 기존 데이터를 백업하고, 고유한 새 폴더로 등록한다. `episode-new`는 실제 새 패키지의 고유 폴더명으로 바꾼다. 아래 괄호를 포함해 한 번에 실행한다.

```bash
(
set -euo pipefail
test -f ./episode-new/scenario.json
unexpected=$(find ./episode-new ! -type f ! -type d -print -quit)
test -z "$unexpected"
sudo systemctl start crimefile-backup.service
sudo mkdir -m 0700 /var/lib/crimefile/scenarios/episode-new
sudo cp -R --no-preserve=ownership ./episode-new/. /var/lib/crimefile/scenarios/episode-new/
sudo chgrp -R crimefile /var/lib/crimefile/scenarios/episode-new
sudo chmod -R u=rwX,g=rX,o= /var/lib/crimefile/scenarios/episode-new
sudo bash -c 'source /etc/crimefile/edge.env && runuser -u crimefile -- env CF_IP="$CF_IP" /opt/crimefile/current/venv/bin/python -I -B /opt/crimefile/current/ops/launch.py --check'
sudo systemctl restart crimefile
sudo systemctl start crimefile-backup.service
)
```

검사 실패 시 재시작하지 않는다. 새 폴더만 등록 경로 밖 보관 폴더로 이동하고 이전 구성으로 점검한다. 비공개 자료, 키, 운영 DB와 압축본은 Git에 올리지 않는다.
