#!/bin/bash
# 신규 전용 Ubuntu VM 전용. 기존 Caddy 설정과 운영 디렉터리가 있으면 중단한다.
set -euo pipefail
test "$(id -u)" = 0
test "$#" = 2
ip=$1
archive=$(realpath -e "$2")
cd "$(dirname "$0")/.."
base=/opt/crimefile
data=/var/lib/crimefile
cfg=/etc/crimefile
source /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 && $(uname -m) == aarch64 ]]
python3 -c 'import sys,ipaddress; a=ipaddress.IPv4Address(sys.argv[1]);sys.exit(not a.is_global or a.is_multicast)' "$ip"
for item in "$base" "$data" "$cfg" /var/backups/crimefile /etc/caddy /etc/systemd/system/crimefile* /etc/systemd/system/caddy.service.d; do
    if [[ -e $item || -L $item ]]; then echo '기존 설정이 있어 새 설치를 중단합니다.' >&2; exit 1; fi
done
if id crimefile >/dev/null 2>&1 || command -v caddy >/dev/null; then exit 1; fi
sha256sum --quiet -c SHA256SUMS
# 패키지 설치 중에는 OCI 수신 규칙을 관리자 SSH로만 제한한다.
apt-get update
apt-get install -y --no-install-recommends python3-venv caddy curl ca-certificates openssl
systemctl stop caddy
useradd --system --home-dir /nonexistent --no-create-home --user-group --shell /usr/sbin/nologin crimefile
install -d -m 0755 "$base/releases" "$cfg" /var/lib/crimefile-acme /etc/systemd/system/caddy.service.d
install -d -m 0700 -o crimefile -g crimefile /var/backups/crimefile
python3 -m venv "$base/acme"
"$base/acme/bin/pip" install --only-binary=:all: 'certbot>=5.4,<6'
"$base/acme/bin/certbot" --version
python3 -I -B ops/backup.py restore --archive "$archive" --dest "$data"
install -d -m 0700 -o crimefile -g crimefile "$data/db"
mv "$data/rooms.db" "$data/db/rooms.db"
chown crimefile:crimefile "$data/db/rooms.db"
chmod 0600 "$data/db/rooms.db"
chgrp crimefile "$data" "$data/server_secret.txt"
chmod 0750 "$data"
chmod 0640 "$data/server_secret.txt"
chgrp -R crimefile "$data/scenarios"
chmod -R u=rwX,g=rX,o= "$data/scenarios"
printf 'CF_IP=%s\n' "$ip" > "$cfg/edge.env"
install -m 0644 ops/Caddyfile "$cfg/Caddyfile"
install -m 0644 /dev/null "$cfg/https.caddy"
install -m 0644 ops/caddy.conf /etc/systemd/system/caddy.service.d/crimefile.conf
install -m 0644 ops/crimefile*.service ops/crimefile*.timer /etc/systemd/system/
install -D -m 0644 ops/journal.conf /etc/systemd/journald.conf.d/crimefile.conf
systemctl daemon-reload
systemctl restart systemd-journald
bash ops/activate.sh
systemctl enable --now crimefile crimefile-backup.timer caddy
systemctl start crimefile-backup.service
echo 'HTTP 인증 준비 완료. 수신 규칙 확인 후 edge.sh issue를 실행하세요.'
