# Phase 5 계약 — 통합 검증과 배포 준비

브랜치 `phase5-integration` (기준 `e6d1bb3`). 목표는 **신규 기능이 아니라 안정성·사용성·배포 가능성·보안 검증**이다.

## 0. 모든 에이전트 공통 규칙

- 보고·문서는 한글.
- git commit / push / stash / reset / checkout 금지. 커밋은 Lead 만 한다.
- 실제 클라우드 리소스 생성·결제·배포·원격 접속 금지. 방화벽·시스템 인증서 저장소·작업 스케줄러·서비스 등록 등 **이 PC 의 시스템 설정 변경 금지** (스크립트·문서만 작성).
- 새 실행 파일 다운로드 금지. Caddy 는 Lead 가 사용자 허락을 받아 받아 둔 것(`<저장소 밖 임시 폴더>/caddy-bin/caddy.exe`, v2.11.9)만 쓴다. `caddy trust` 금지.
- 실제 본편(EP.01)과 `private_scenarios/` 는 열람·등록·출력하지 않는다. 테스트는 EP.00 과 합성 콘텐츠만.
- 루트의 프로토타입 파일(app.js 등)과 OneDrive 사본은 건드리지 않는다.
- 검증 기준·단언을 약화하지 않는다. 검증하지 못한 것은 "미검증"으로 적는다. 실기기 검증을 했다고 쓰지 않는다.
- 단일 프로세스 전제 유지(다중 워커 금지). Docker 불필요.
- 자기 소유가 아닌 파일은 수정하지 않는다. 필요하면 최종 보고에 "요청"으로 적는다.
- 전체 pytest(약 20분)는 Lead 가 돌린다. 에이전트는 관련 테스트만 돌린다.
- 서버를 띄웠으면 끝나기 전에 반드시 종료하고 임시 DB·프로필을 지운다.

## 1. 파일 소유권과 포트

| 에이전트 | 소유 | 포트 |
|---|---|---|
| Backend | `backend/app/**`, `backend/tests/**` (아래 `content/`, `deploy/` 제외), `docs/DESIGN.md` | 8210-8219 |
| Frontend | `frontend/**` | 5200-5209, 8220-8229 |
| Content | `tools/synthetic/**`, `backend/tests/content/**`, `docs/PHASE5_CONTENT.md` | 8230-8239 |
| Deploy | `deploy/**`, `tools/ops/**`, `backend/tests/deploy/**`, `docs/DEPLOYMENT_NOTES.md`, `docs/PHASE5_DEPLOYMENT.md` | 8240-8299, 8440-8449 |
| Lead | `docs/PHASE5_CONTRACT.md`, `tools/test_report.py`, `reports/`, 최종 문서 | — |

`frontend` 의 vite 프록시 대상은 Frontend 가 환경변수 `CF_API_TARGET`(기본 `http://localhost:8000`)으로 바꿀 수 있게 한다.

## 2. Wave 1 작업

### Backend
1. **D-11**: 로비 방의 시나리오 파일이 바뀐 뒤 재시작하면 제목 자리에 id 가 보인다. 원인: `views/state.py` 가 해시가 일치할 때만 패키지 제목을 읽는다. 제목은 비밀이 아니므로 패키지가 있으면 제목을 보여준다. 같은 원인의 다른 증상(해시가 바뀐 로비 방의 시작·미리보기 등)도 점검하고 회귀 테스트를 추가한다.
2. **방 만료 vs 인증 오류**: 서버의 균일한 401(방 존재 추측 방지)은 유지한다. Frontend 가 401 후 기존 `GET /api/rooms/{code}/preview`(404 `room_not_found`)를 1회 호출해 구분할 수 있는지 확인하고, 정리 시점·응답 코드를 DESIGN 에 기록한다. 필요 없으면 코드를 바꾸지 않는다.
3. **닉네임 위장 잔여 한계**: 라틴 내부 혼동(l/I/1, 0/O) 등을 검토한다. 방 내 중복 판정에만 적용하는 보수적 접기가 안전하면 구현(기존 저장 데이터·복구 흐름 호환 확인), 오탐 위험이 크면 근거를 적고 남긴다. 남는 한계를 DESIGN 에 기록.
4. **운영 준비**: 프록시·서비스 감시용의 비밀 없는 헬스 체크(`GET /api/health`, DB 접근 확인, 버전·경로·방 수 노출 금지)가 없으면 추가한다. 애플리케이션 로그에 토큰·복구 코드·역할·정답이 남지 않는지 점검하고 로그 레벨은 환경변수 `LOG_LEVEL` 로 조절 가능하게 한다.
5. **일시 장애**: 서버 재시작·DB 잠금(busy) 상황에서 쓰기 요청이 5xx 일 때 멱등 재시도가 안전한지 테스트로 확인한다.

### Frontend
1. **큰 글자 타이머**: 글자 125~200% 에서 헤더 고정이 풀려도 남은 시간(및 일시정지 상태)을 항상 확인할 수 있는 작은 고정 타이머를 둔다. 360x740 에서 화면 높이의 약 12% 이하, 콘텐츠·버튼을 가리지 않을 것, 스크린 리더가 매초 읽지 않을 것.
2. **일시 장애·복구 UX**: 서버 재시작, 502/503, 오프라인→온라인, 장애 중 행동 제출 실패 → 복구 후 자동 갱신과 입력(메모 등) 보존을 점검·보완. 오류 화면에서도 자동 재시도로 돌아올 수 있어야 한다.
3. **401 구분**: 저장된 토큰이 있는데 401 이면 preview 를 1회 확인해 "방이 만료/삭제됨"과 "이 기기의 입장 정보가 무효(복구 코드 사용)"를 구분해 안내한다. 반복 호출 금지(조회 실패 제한 30회/10분/IP).
4. **lint 경고 3건** 제거(규칙 끄기가 아니라 파일 분리).
5. `CF_API_TARGET` 지원. 프런트 빌드가 CSP `default-src 'self'; img-src 'self' blob:` 아래에서 동작하는지(인라인 스크립트·data: 사용 여부, 예: QR 이미지) 확인해 Deploy 에 필요한 지시문을 보고.

### Content
`tools/synthetic/` 에 **생성기**를 두고 산출물은 저장소 밖 임시 폴더에 만든다(공개 예시 allowlist 에 추가하지 않는다). 모두 4·5·6인 variant.
1. 최종 변론 라운드를 포함하는 시나리오
2. 이미지가 전혀 없는 시나리오
3. 실제 서비스 크기 고해상도 이미지(예: 2000~4000px, JPG/PNG/WebP, 가로·세로 비율 혼합) 시나리오. 손상 파일·누락 참조 처리도 확인
4. 다수 증거(variant 당 30개 이상)와 장문 개인 대본 시나리오
각각 검증기(`app.scenario`) 통과 + API 수준 4·5·6인 전체 게임 자동 테스트(`backend/tests/content/`). EP.00 의 4·5·6인(지원하는 인원) API 전체 게임도 포함. 이미지 응답 크기·시간을 측정해 기록. 검증기가 거부해야 할 것(용량 상한 등)이 통과하면 결함으로 보고.

### Deploy
단일 서버(저비용) 기준. `deploy/` 에 Caddyfile(HTTPS·WSS·CSP·Referrer-Policy·HSTS·nosniff·frame-ancestors·XFF 덮어쓰기·SPA fallback), systemd unit, Windows 용 실행 스크립트 대안, `.env.example`(값 없음), 로그 순환 설정, SQLite 백업/복구 스크립트(`tools/ops/`, 온라인 백업·무결성 검사·보존 개수), 설치·업데이트·롤백 절차.
검증(로컬, 받아 둔 Caddy 로): HTTPS 로 정적 프런트 + `/api` + WSS, 보안 헤더 실측, XFF 위조 무효, 같은 IP 6인, WS 장시간 유휴 유지, 서버 재시작 후 재연결, 백업→손상→복구, 비공개 시나리오 파일·DB·소스가 HTTP 로 내려받아지지 않음(경로 순회 포함).
리소스 측정(`tools/ops/`): 유휴, 방 1/5/10개(6인) 동시 플레이 부하에서 CPU·메모리·응답 지연·DB 크기·이미지 전송량. 결과는 기계 판독 가능한 JSON(`reports/phase5/resources.json`). 로컬 PC 측정임을 명시.
운영 비용: 무료/저비용 선택지의 **현재** 요금은 웹에서 확인해 출처 URL 과 확인 날짜를 적는다. 확인 못 한 값은 "미확인".
같은 Wi-Fi 휴대폰 테스트 절차(`docs/PHASE5_DEPLOYMENT.md`): 사용자가 직접 실행할 PowerShell 명령, 방화벽 허용·해제 방법(실행하지 말 것), `PUBLIC_BASE_URL`, QR, Android Chrome / iOS Safari 체크리스트.

## 3. Wave 2 (Wave 1 완료 후, 독립 검증 — 코드 수정 금지)
Integration QA · Security Review · Deployment Review · Mobile UX Review · Regression Review.

## 4. 테스트 보고
pytest 는 `--junitxml`, vitest 는 JSON reporter 로 `reports/phase5/` 에 저장하고 `tools/test_report.py` 로 집계한다.
