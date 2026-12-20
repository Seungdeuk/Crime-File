# 브라우저 E2E 도구

## 합성 게임 자동 검증

저장소 루트에서 실행한다. Windows, Node.js 26, Chrome, `backend/.venv`와 `frontend/node_modules`가 준비된 환경에서 검증했다. Chrome 경로는 `CHROME_PATH`로 지정할 수 있다. 각 명령은 별도 임시 폴더에 합성 시나리오, SQLite DB, Chrome 프로필, Vite 프로덕션 빌드를 만들며 루프백 주소에서만 서버를 실행한다. 기존 개발 서버나 아래의 상주 드라이버를 먼저 띄울 필요가 없다.

```powershell
node tools/browser_e2e/multiplayer_smoke.mjs
node tools/browser_e2e/puzzle_smoke.mjs
node tools/browser_e2e/recovery_smoke.mjs
```

| 명령 | 전용 포트 | 검사 범위 |
|---|---|---|
| `multiplayer_smoke.mjs` | 18711~18713 | 4·5·6인별 독립 Chrome 컨텍스트에서 참가자 전원이 UI로 방 생성·참가, 준비, 역할 열람, 동의, 조사, 공유, 투표와 엔딩을 진행한다. 4인은 동률 재투표, 5인은 범인 승리, 6인은 첫 조사 3회를 확인한다. 마지막에 인원수를 붙이면 해당 게임만 실행한다. |
| `puzzle_smoke.mjs` | 18721~18723 | 360×740, 390×844, 430×932 각각 Chrome 1명과 API 참가자 3명으로 장소 카드, 장소 내부 그림 확대·복원, 오브젝트, 전체화면, 터치 확대, 오답·정답, 보상과 타인 격리를 검사한다. |
| `recovery_smoke.mjs` | 18731~18733 | 390×844에서 WebSocket 차단, 폴링, 재연결, 시험 서버 종료와 같은 DB 재기동을 확인한다. 360·390·430px에서 탭 동결과 복귀, 뒤로가기, 이어하기, 새로고침 후 역할과 개인 기록을 비교한다. |

`mobile_smoke.mjs`는 각 검사에서 보이는 조작 요소의 너비와 높이 48px, 입력 글자 16px, 가로 넘침과 주요 텍스트 잘림을 점검한다. 출력의 화면과 조작 요소 수는 반복 측정을 포함한다. 같은 화면을 여러 번 검사해도 각각 집계된다. 공개 테스트에는 합성 패키지만 사용한다.

멀티플레이 검사는 화면 너비 360·390·430·768·1280·375px를 좌석별로 사용한다. 360px에서는 루트 글자 크기 200%에서 스크롤 뒤 타이머도 검사한다. 매 게임마다 합성 시나리오의 시간만 시험용으로 조정한다. 정보 노출 검사는 참가자별 DOM 표본, API JSON 본문과 수신 WebSocket 메시지의 합성 표식 및 결과 단계별 공개 필드를 대상으로 한다. 이미지 바이트의 권한 행렬은 백엔드 검사에서 별도로 확인한다.

전체 성공 여부는 각 명령의 종료 코드 0으로 판단한다. 화면 검사에는 가로 넘침과 입력란 글자 크기가 포함된다. 실제 휴대폰의 가상 키보드, QR 카메라 인식, 스크린리더, 손가락 조작감은 별도 기기에서 확인한다.

## Phase 4 개별 검증 도구

실제 Chrome(헤드리스)을 Chrome DevTools Protocol 로 직접 구동한다. **추가 npm 패키지 없음**(Node v26 내장 WebSocket/fetch 만 사용). 헤드리스 Chrome 은 모바일 *에뮬레이션*일 뿐 실제 모바일 기기가 아니다(실기기 절차는 `docs/PHASE4_QA.md` 참조). 합성 시나리오(`syn-location` 계열)와 EP.00 만 사용한다.

## 파일
| 파일 | 역할 |
|---|---|
| `cdp.mjs` | CDP 클라이언트, Chrome 실행, `Tab`(navigate/eval/click/type/key/viewport/shot/WS 차단/오프라인/reduced-motion/로그 수집), 컨텍스트 분리(다른 플레이어) |
| `driver.mjs` | 상주 드라이버. Chrome 을 띄우고 `127.0.0.1:9333` 에서 코드를 받아 실행(탭의 콘솔·네트워크·WS 로그가 호출 사이에 유지됨) |
| `run.mjs` | 드라이버에 스크립트를 보낸다 (`node run.mjs file.js` / `-e "코드"` / `--quit`) |
| `setup.js` | 도우미 등록: `store.snap`(4개 폭 측정+스크린샷), `store.scan`(스포일러 검사), `store.createRoom`, `store.consent` 등 |
| `audit.js` | 페이지 주입용 측정(가로 스크롤, 터치 영역<44px, 입력 글자<16px, WCAG 대비<4.5, 이름 없는 요소, 잘림) |
| `bot.py` | HTTP API 봇(입장·준비·조사·동의·투표). `--ctl` JSON 으로 실행 중 정책 변경 |
| `make_scenarios.py` | 합성 시나리오의 짧은 타이머 변형을 임시 폴더에 생성(`backend/tests/realserver/conftest.py` 재사용) |
| `play.js` | 브라우저 1명이 한 판을 끝까지 자동 진행(조사·동의·투표·결과 순회, 단계별 스포일러 검사) |
| 기타 `s*.js full*.js rec*.js conn*.js ...` | 이번 QA 에서 실제로 돌린 시나리오 스크립트(재현용) |

## 실행 순서
```powershell
# 0) 임시 시나리오 (타이머 변형) — 출력 폴더는 임의의 임시 위치
cd backend; .venv\Scripts\python.exe ..\tools\browser_e2e\make_scenarios.py $env:TEMP\cf-scen
# 1) 백엔드 (8000)
$env:CRIMEFILE_DEV='1'; $env:SCENARIO_DIR="$(Resolve-Path .\scenarios);$env:TEMP/cf-scen"; $env:DB_PATH="$env:TEMP/cf-qa.db"
$env:PUBLIC_BASE_URL='http://localhost:5173'; $env:RESTART_GRACE_SEC='2'
.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --port 8000 --ws-max-size 4096
# 2) 프런트 (5173, vite proxy 가 /api 를 8000 으로 전달)
cd frontend; npm run dev -- --port 5173 --strictPort
# 3) 드라이버 (다른 터미널)
cd tools\browser_e2e; node driver.mjs          # 창을 보려면 --headed
node run.mjs setup.js                           # 도우미 등록
node run.mjs -e "const t=await b.tab('host'); await t.viewport(390,844); await t.goto('http://localhost:5173/'); return await t.text()"
# 4) 봇 (사람 1~2명 + 봇): 방 코드는 브라우저에서 만든 코드
..\..\backend\.venv\Scripts\python.exe bot.py ABC123 --n 3 --ctl ctl.json   # ctl.json: {"consent":"always|never|after:5","vote":"culprit|split|<id>|never","invest":"all|none","votes":{"봇1@1":"alpha"}}
# 5) 종료: node run.mjs --quit  (Chrome 임시 프로필 삭제), 서버/vite 프로세스 종료, 임시 DB 삭제
```
스크립트에서 쓰는 변수: `b`(브라우저), `sleep`, `fs`, `store`(공용 상태). 같은 이름 탭은 재사용되고, `b.tab(name,{context})` 의 `context` 가 다르면 localStorage 가 분리된다(다른 사람). `b.closeTab(name)` 후 같은 context 로 다시 열면 "탭 닫고 재오픈".

## 한계
- CDP `Network.emulateNetworkConditions(offline)` 은 이미 열린 WebSocket 을 끊지 않는다 → 실제 WS 끊김은 서버 프로세스 종료로 시험했다.
- 터치 핀치는 `Input.dispatchTouchEvent` 로 시도 가능하나 헤드리스에서 제스처 인식이 보장되지 않는다.
- 전체 페이지 스크린샷(`captureBeyondViewport`)은 sticky 헤더가 중간에 겹쳐 찍히는 아티팩트가 있다(앱 결함 아님).
