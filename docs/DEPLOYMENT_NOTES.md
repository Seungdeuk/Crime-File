# 배포 노트 (DEPLOYMENT NOTES)

Docker 는 필요하지 않다. 백엔드는 **프로세스 하나**로 실행한다. 실제 설정 파일은 `deploy/`, 설치·업데이트·롤백·로컬 검증 결과·비용은 [PHASE5_DEPLOYMENT.md](PHASE5_DEPLOYMENT.md) 에 있다. 이 문서는 그 설정의 근거를 설명한다. 어떤 클라우드 작업도 수행하지 않았다.

## 1. 단일 프로세스 가정

- WebSocket 연결 레지스트리·방장 이양 타이머·요청 제한기·복구 코드 스로틀은 모두 **프로세스 메모리**에 있다. `--workers 2` 이상, 또는 같은 DB 를 쓰는 서버 두 대는 지원하지 않는다 (제한이 나뉘고, 실시간 알림이 다른 프로세스의 소켓에 닿지 않는다).
- 방 상태의 진실은 SQLite 에 있다. 프로세스를 재시작해도 방은 이어지고(진행 중 방은 `restart_grace_sec` 만큼 시간이 늘어난다), 클라이언트는 폴링/재접속으로 돌아온다. 재시작 직후 방장이 돌아오지 않으면 첫 접속자부터 `HOST_GRACE_SEC`(기본 60초) 뒤 방장이 자동 이양된다.
- 확장이 필요하면 허브·제한기를 공유 저장소(Redis 등)로 옮기는 설계 변경이 먼저다. 그 전에는 한 프로세스를 키우는 쪽(수직 확장)만 쓴다.

## 2. 실행 플래그

```sh
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 \
    --workers 1 --ws-max-size 4096 --no-proxy-headers --no-access-log --log-level warning
```

| 플래그 | 이유 |
| --- | --- |
| `--ws-max-size 4096` | 앱은 첫 메시지·수신 프레임을 1 KiB 로 제한하지만, 거대한 프레임이 메모리에 올라오기 전에 ASGI 서버가 끊게 한다 (WS 한도 문서: `realtime/hub.py`). |
| `--no-proxy-headers` | uvicorn 의 `--proxy-headers`(기본 켜짐)는 신뢰하는 IP(`--forwarded-allow-ips`, 기본 127.0.0.1)에서 온 `X-Forwarded-For` 로 `request.client` 를 바꾼다. 앱은 `X-Forwarded-For` 를 **직접** 처리(아래 §3)하므로 uvicorn 이 먼저 바꾸면 이중 처리·불일치가 생긴다. 앱이 직접 처리하는 동안은 끈다. |
| `--host 127.0.0.1` | 앱 포트를 공개 인터페이스에 열지 않는다 (§3 의 "직접 노출 금지"). 프록시가 같은 호스트에 있을 때. |
| `--no-access-log`, `--log-level warning` | uvicorn 의 접근 로그와 INFO 의 WebSocket 접속 줄에는 방 코드가 든 경로가 남는다. 접근 기록은 프록시가 방 코드를 가린 채 남긴다. 앱 자체 로그 레벨은 `LOG_LEVEL`(기본 INFO)로 따로 조절한다. `--log-level debug` 는 쓰지 않는다. |
| `--workers 1` | 환경변수 `WEB_CONCURRENCY` 가 있어도 워커가 늘지 않게 고정한다. §1. |

정적 프런트엔드(`frontend` 의 `npm run build` 결과)는 프록시가 서빙하거나 별도 정적 호스팅에 둔다. 그 경우 `PUBLIC_BASE_URL` 과 `CORS_ORIGINS` 를 프런트 오리진으로 맞춘다.

## 3. X-Forwarded-For 신뢰 경계와 프록시 정책

앱은 IP 로 **제한**(방 생성 10분당 60회, 없는 방 코드 추측 10분당 30회, 복구 실패, 소켓 수)을 건다. IP 가 위조되면 제한을 피하거나, 남의 IP 를 대신 잠글 수 있으므로 `X-Forwarded-For`(XFF)를 언제 믿을지가 보안 경계다. 구현은 `backend/app/api/deps.py` 의 `client_ip` 이고 HTTP 와 WebSocket 이 같은 함수를 쓴다.

### 설정

| 설정 | 동작 |
| --- | --- |
| `TRUSTED_PROXY=0` (기본) | XFF 를 **무시**하고 소켓 상대 주소만 쓴다. 앱이 인터넷에 직접 노출된 경우(개발·단독 실행). |
| `TRUSTED_PROXY=1` | 앞단에 **신뢰하는 리버스 프록시가 있다**고 선언한다. XFF 를 쉼표로 나눈 값의 **가장 오른쪽** 값을 클라이언트 IP 로 쓴다. 왼쪽 값은 클라이언트가 넣은 것일 수 있어 전부 무시한다. |
| `TRUSTED_PROXY_HOPS` (기본 1) | 신뢰하는 프록시가 **2단 이상**일 때(CDN → 프록시 → 앱) 오른쪽에서 몇 번째 값을 클라이언트로 볼지. 예: `2` 이면 오른쪽에서 두 번째. `TRUSTED_PROXY=1` 일 때만 의미가 있다. 값이 기대한 개수보다 적으면(설정 오류) 위조 가능한 값을 믿지 않고 소켓 상대 주소(프록시)로 되돌아간다. |

`TRUSTED_PROXY_HOPS` 는 `settings.py` 가 환경변수로 읽고 `client_ip` 가 사용한다.

### 프록시가 지켜야 할 것 (모두 필수)

1. **덧붙이거나 덮어쓴다.** 프록시는 접속한 상대의 주소를 XFF 에 **덧붙이거나**(기본 동작이 덧붙임인 서버가 많다) **덮어써야** 한다. 클라이언트가 보낸 XFF 를 그대로 전달만 하면, 클라이언트가 가장 오른쪽 값까지 정할 수 있어 제한을 우회한다.
2. **앱 포트를 직접 노출하지 않는다.** 방화벽·`--host 127.0.0.1`·사설 네트워크로 앱에는 **프록시만** 닿게 한다. `TRUSTED_PROXY=1` 인 채 앱 포트가 인터넷에 열려 있으면 누구나 `X-Forwarded-For: 임의값` 으로 자기 IP 를 바꿀 수 있다 (제한 우회, 남의 IP 잠금).
3. **프록시 단 수가 `TRUSTED_PROXY_HOPS` 와 같다.** 단 수가 다르면 클라이언트 값 대신 프록시/CDN 주소가 키가 되어 모든 사용자가 한 IP 로 합쳐지거나, 반대로 위조 가능한 값이 키가 된다.
4. WebSocket 업그레이드 요청에도 같은 헤더가 붙어야 한다 (대부분의 프록시는 자동).

### CDN·2단 프록시

CDN 이 클라이언트 주소를 XFF 에 쓰고(`client`), 그 뒤의 리버스 프록시가 CDN 주소를 덧붙이면(`client, cdn`) 앱이 보는 XFF 는 값이 둘이므로 `TRUSTED_PROXY_HOPS=2`. CDN 이 XFF 대신 전용 헤더(예: `CF-Connecting-IP`)를 주는 경우, 프록시에서 그 값을 XFF 로 **덮어써서**(`header_up X-Forwarded-For {http.request.header.CF-Connecting-IP}`) 1단으로 만드는 편이 안전하다. 이 때 CDN 이 아닌 곳에서 프록시에 직접 접속하지 못하게 CDN 의 IP 대역만 허용한다.

### 같은 공인 IP 의 여러 사용자 (가정·카페·학교 NAT)

제한은 IP 단위이므로 같은 NAT 의 사람들은 한도를 나눠 쓴다. 정당한 사용을 막지 않도록 정한 값과 실제 한계:

| 항목 | 값 | 6인 방 기준 |
| --- | --- | --- |
| IP 당 전체 WebSocket | 60 | 6인 방 5개가 전원 재접속(소켓 2배)까지, 정상 상태는 10개 방 |
| IP 당 인증 전 WebSocket | 20 | 서버 재시작 직후 같은 NAT 의 18명이 동시에 붙어도 거절 없음 |
| 방당 / 플레이어당 WebSocket | 12 / 5 | 6인 방 전원 재접속 중복(12)까지 |
| 방 생성 | 10분당 60회, 동시에 열린 로비 50개 | 한 모임이 방 하나 |
| 없는 방 코드 조회·입장 실패 | 10분당 30회 (10분 안의 실패가 30회를 넘으면 해당 IP 전체 429. 실측: 32번째 요청부터) | 같은 NAT 이 틀린 코드를 합쳐 30번 넘게 치는 일은 드물다 |
| 복구 코드 실패 | IP 당 10분 30회, (방, 좌석, IP) 당 5회부터 백오프 | 같은 NAT 의 누군가 실패를 많이 만들면 그 IP 의 복구 시도가 잠시 막힌다 (브루트포스 방어의 대가) |

실무 한계: 같은 공인 IP 에서 **6인 방 5개(30명)** 가 전부 동시에 재접속해도 소켓 한도(60)에 걸리지 않는다. 6인 방 3개(18명)는 여유가 크다. 검증은 `backend/tests/platform/test_same_ip_six_players.py`.

위는 접속 한도이고 성능 한계는 따로다. 성능 기준 권장은 **6인 방 5개 이하**다(개발 PC 측정: 큰 합성 시나리오 10방에서 앱이 코어 하나를 평균 95% 사용, 쓰기 p99 약 0.9초. 수치는 `docs/PHASE5_DEPLOYMENT.md` §6).

## 4. 비밀과 서버 키 (SERVER_SECRET)

- `SERVER_SECRET`: **32자 이상**의 무작위 문자열(`python -c "import secrets;print(secrets.token_urlsafe(48))"`). 환경변수로만 주입하고 저장소·로그·이미지에 넣지 않는다. 개발용 `CRIMEFILE_DEV=1` 에서만 임시 키를 쓴다.
- 이 키로 만들어지는 것: 복구 코드 해시, 생성/입장 재전송용 결정적 토큰, 복구 재전송 창의 결정적 토큰(§6), 플레이어 ID 파생. **키를 바꾸면** 기존 복구 코드가 모두 무효가 되고 생성/입장 재전송이 같은 토큰을 다시 만들지 못한다. 키를 돌려야 하면 활성 방이 없을 때 한다.
- 키 분실 시: 복구 코드가 모두 무효. 방과 플레이어 토큰 자체는 DB 에 있어 유지된다.

## 5. 백업

- 데이터는 SQLite 파일 하나(`DB_PATH`, 기본 `backend/data/crimefile.db`, WAL 모드)다. 정답·역할은 DB 에 저장되지 않는다(시나리오 파일이 진실). 시나리오 폴더(`SCENARIO_DIR` 의 비공개 본편)는 별도로 백업한다. 이 저장소에 커밋하지 않는다.
- 백업: `python tools/ops/backup_db.py --db <DB> --out <백업 폴더> --keep 14`. 앱 실행 중에도 일관된 복사본을 만들고 무결성 검사를 통과한 뒤에만 오래된 백업을 지운다. 실행 중인 `.db` 파일만 복사하면 `-wal` 의 최근 변경이 빠진다.
- 복구: 앱을 멈추고 **앱과 같은 사용자로** 실행한다(root 로 실행하면 DB 가 root 소유가 되어 앱이 쓰지 못한다). Linux: `sudo -u crimefile /opt/crimefile/current/venv/bin/python /opt/crimefile/current/tools/ops/restore_db.py --backup <백업 파일> --db /var/lib/crimefile/crimefile.db`. 이전 파일은 `.pre-restore-<시각>` 으로 남는다. 대상 DB 가 없으면 거부하며 새로 만들 때는 `--allow-missing`. 시작 시 시나리오 해시가 다른 진행 중 방은 중단된다.
- 백업 파일은 저장소 위생 검사의 금지 형식이다. 저장소 밖에 둔다. 방 데이터는 일시적(로비 6시간 무활동·생성 12시간, 종료 방 24시간 뒤 정리)이므로 백업 주기는 길어도 된다.

## 6. 복구 코드 재전송 창 (Recovery code replay window)

문제: 복구 코드를 쓴 직후 새 토큰을 담은 응답이 유실되면(모바일 네트워크), 코드는 1회용이라 사용자가 좌석을 잃을 수 있다.

동작 (`security/recovery.py`, 계약 §5.3):

- 복구에 성공하면 같은 트랜잭션에서 방금 쓴 코드의 해시와 시각을 `players.recovery_used_hash/recovery_used_at` 에 남긴다. 새 토큰은 `HMAC(SERVER_SECRET, "recov|<player_id>|<발급 후 token_version>")` 로 **결정적**으로 만든다(생성/입장용 `tokens.derive_token` 과는 별개).
- 같은 좌석에서 **같은 코드**가 **120초 이내**(경계 포함)에 다시 오고 그 사이 `token_version` 과 토큰 해시가 그대로이면 같은 토큰을 다시 돌려준다. 이 재전송은 **아무것도 쓰지 않는다**: `token_version` 을 올리지 않고, 방금 돌려준 토큰과 그 토큰의 소켓을 폐기하지 않으며, `recovered` 이벤트도 남기지 않는다. 동시에 들어온 같은 코드 요청도 한 번만 버전을 올리고 나머지는 재전송으로 처리된다(`BEGIN IMMEDIATE` 로 직렬화).
- 그 외에는 모두 균일한 `400 invalid_recovery`: 120초 경과, 다른 코드, 다른 좌석, 다른 방, 그 사이 다른 복구로 버전이 바뀐 경우, 새 코드를 발급한 뒤(발급이 재전송 기록을 지운다), 강퇴된 좌석. 코드는 여전히 사실상 1회용이다.
- 스로틀(IP·방·좌석 실패 횟수, 백오프)과 응답 균일성은 그대로다. 재전송 성공은 실패로 세지 않는다. 같은 IP 가 백오프 중이면 정당한 재전송도 429 이므로 클라이언트는 `Retry-After` 뒤에 다시 시도한다.
- 로그·이벤트에 코드·토큰은 남지 않는다.

## 7. 리버스 프록시 (Caddy)

설정 원본은 `deploy/site.caddy`(공통), `deploy/Caddyfile`(공인 도메인), `deploy/Caddyfile.lan`(내부 인증서)이다. 여기에 사본을 두지 않는다.

| 항목 | 설정 | 이유 |
| --- | --- | --- |
| XFF | `header_up X-Forwarded-For {remote_host}` | 클라이언트가 보낸 값을 버린다 (`TRUSTED_PROXY=1`, 1단). Caddy 2.11 은 기본으로도 덮어써서 시작할 때 "Unnecessary header_up" 경고가 나온다. 버전에 기대지 않으려고 남겼다. |
| CSP | `default-src 'self'; img-src 'self' blob:; connect-src 'self' wss://<접속 호스트>; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'` | 게임 이미지는 인증 헤더가 필요해 `blob:` 로 표시한다. `wss:` 를 명시하는 것은 `'self'` 를 WebSocket 에 적용하지 않는 구형 브라우저 때문이다. |
| 그 밖의 헤더 | HSTS(`Caddyfile` 만 1년, `.lan` 은 `max-age=0`), `Referrer-Policy no-referrer`, `nosniff`, `X-Frame-Options DENY` | 오류 응답(404·502)에도 붙는다. |
| SPA | `/assets/*` 는 없으면 404, 나머지는 `index.html` | 배포 직후 옛 파일을 찾는 브라우저에 HTML 을 JS 로 주지 않는다. |
| 접근 로그 | 하루 또는 10MiB 마다 순환, 순환 파일 14개·14일까지. 방 코드·요청 헤더 제거, IP 는 /24·/48 | 접속이 많으면 보존 일수가 줄고, 접속이 없으면 정리가 늦다. |

CDN 을 앞에 둔다면 §3 "CDN·2단 프록시" 를 먼저 읽는다. TLS 는 프록시가 종단하고 앱은 127.0.0.1 에서 평문으로 받는다. 앱이 직접 붙이는 `/api` 헤더(`nosniff`, `no-store`)는 그대로다.

## 8. 출시 전 점검표

- [ ] `SERVER_SECRET` 설정(32자 이상), 코드·저장소에 없음
- [ ] 앱 포트가 프록시에서만 닿는다 (`--host 127.0.0.1` 또는 방화벽), `TRUSTED_PROXY` 와 프록시 단 수 일치
- [ ] `--ws-max-size 4096 --no-proxy-headers --no-access-log --log-level warning`, `--workers 1`
- [ ] `PUBLIC_BASE_URL`·`CORS_ORIGINS` 가 실제 프런트 오리진
- [ ] DB 와 비공개 시나리오가 저장소 밖, 백업 절차 확인
- [ ] 프록시에 보안 헤더(CSP·Referrer-Policy·nosniff) 설정
- [ ] 로컬 pre-commit 훅 설치 (`docs/HYGIENE.md`), CI `hygiene` 필수 상태 검사

## Phase 4 운영 메모
- 게임 쓰기 속도 제한은 **플레이어 단위**(분당 `GAME_WRITE_LIMIT_PER_MIN`, 기본 90)라 NAT 뒤 여러 방이 함께 써도 영향이 없다. 429 는 `Retry-After` 를 따른다. 보드 쓰기 분당 60 은 별도 버킷이다.
- 일시정지 중 서버를 재시작하면 일시정지 상한(`PAUSE_MAX_SEC`, 기본 300)이 재시작 시점부터 다시 센다 (DESIGN §25.2).
- 공개 포스터 `/api/scenarios/{id}/poster` 는 `Cache-Control: public, max-age=3600` 이다. 리버스 프록시에서 캐시해도 된다(다른 `/api` 응답은 `no-store`).
- 환경변수: `PAUSE_MAX_SEC`, `RESTART_GRACE_SEC`, `TICKER_INTERVAL_MS`, `GAME_WRITE_LIMIT_PER_MIN`, `LOG_LEVEL`. 전체 목록은 `deploy/.env.example`.
