#!/bin/bash
# 최초 인증서 발급 시 Certbot에서 사용하는 약관을 운영자가 직접 확인한다.
set -euo pipefail
test "$(id -u)" = 0
cfg=/etc/crimefile
source "$cfg/edge.env"
export CF_IP
case ${1:-} in
    issue)
        /opt/crimefile/acme/bin/certbot certonly --webroot -w /var/lib/crimefile-acme \
            --preferred-profile shortlived --ip-address "$CF_IP" --cert-name "$CF_IP"
        ;;
    refresh) ;;
    *) exit 2 ;;
esac
live="/etc/letsencrypt/live/$CF_IP"
openssl x509 -in "$live/fullchain.pem" -noout -checkip "$CF_IP" | grep -Fq 'does match'
openssl x509 -in "$live/fullchain.pem" -checkend 3600 -noout
if ! cmp -s "$live/fullchain.pem" "$cfg/fullchain.pem" || ! cmp -s "$live/privkey.pem" "$cfg/privkey.pem" ||
    ! cmp -s /opt/crimefile/current/ops/https.caddy "$cfg/https.caddy" || [[ -e "$cfg/reload.pending" ]]; then
    touch "$cfg/reload.pending"
    for name in fullchain.pem privkey.pem; do
        install -o root -g caddy -m 0640 "$live/$name" "$cfg/$name.next"
        mv -f "$cfg/$name.next" "$cfg/$name"
    done
    install -m 0644 /opt/crimefile/current/ops/https.caddy "$cfg/https.caddy"
    runuser -u caddy -- env CF_IP="$CF_IP" caddy validate --config "$cfg/Caddyfile" --adapter caddyfile
    systemctl reload caddy
    curl --noproxy '*' -fsS --retry 4 --retry-all-errors --max-time 6 --connect-to "$CF_IP:443:127.0.0.1:443" "https://$CF_IP/api/health"
    unlink "$cfg/reload.pending"
fi
systemctl enable --now crimefile-renew.timer
