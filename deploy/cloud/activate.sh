#!/bin/bash
# 검증된 릴리스 폴더에서 실행한다. 실패한 릴리스와 이전 버전은 삭제하지 않는다.
set -euo pipefail
umask 022
test "$(id -u)" = 0
base=/opt/crimefile
cd "$(dirname "$0")/.."
exec 9>/run/lock/crimefile-release
flock -n 9
source /etc/crimefile/edge.env
before=$(readlink -e "$base/current" || true)
if [[ ${1:-} == rollback ]]; then
    target=$(readlink -e "$base/previous")
    [[ $target == "$base/releases/"* ]]
else
    sha256sum --quiet -c SHA256SUMS
    id=$(sha256sum SHA256SUMS | cut -c1-16)
    target="$base/releases/$id"
    if [[ ! -e $target ]]; then
        mkdir "$target"
        cp -R backend site ops wheels requirements.txt SHA256SUMS "$target/"
        (cd "$target" && sha256sum --quiet -c SHA256SUMS)
        python3 -m venv "$target/venv"
        "$target/venv/bin/pip" install --disable-pip-version-check --no-index --no-deps --require-hashes --find-links="$target/wheels" -r "$target/requirements.txt"
        "$target/venv/bin/pip" check
        chmod -R go-w,a+rX "$target"
    fi
fi
(cd "$target" && sha256sum --quiet -c SHA256SUMS)
check() {
    runuser -u crimefile -- env CF_IP="$CF_IP" "$target/venv/bin/python" -I -B "$target/ops/launch.py" --check
}
switch_to() {
    ln -s "$1" "$base/.$2.$$"
    mv -Tf "$base/.$2.$$" "$base/$2"
}
healthy() {
    for _ in {1..30}; do
        if curl --noproxy '*' -fsS --max-time 2 -H "Host: $CF_IP" -H 'X-Forwarded-Proto: https' http://127.0.0.1:8000/api/health 2>/dev/null |
            python3 -c 'import sys,json;sys.exit(json.load(sys.stdin).get("ok") is not True)' 2>/dev/null; then
            return 0
        fi
        sleep 1
    done
    return 1
}
check
if [[ -n $before ]]; then
    if [[ $before == "$target" ]]; then
        systemctl start crimefile
        healthy
        exit
    fi
    systemctl start crimefile-backup.service
    systemctl stop crimefile
fi
recover() {
    trap - ERR
    if [[ -n $before ]]; then
        systemctl stop crimefile
        switch_to "$before" current
        systemctl start crimefile
        healthy
        echo '이전 코드로 복귀했습니다.' >&2
    else
        systemctl stop crimefile || true
    fi
    exit 1
}
trap recover ERR
check
switch_to "$target" current
systemctl start crimefile
healthy
if [[ -n $before ]]; then switch_to "$before" previous; fi
trap - ERR
echo "활성 릴리스 ${target##*/}"
