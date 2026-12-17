# 브라우저 E2E 도구 (Phase 4 QA)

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
$env:CRIMEFILE_DEV='1'; $env:SCENARIO_DIR="C:/dev/CrimeFile/backend/scenarios;$env:TEMP/cf-scen"; $env:DB_PATH="$env:TEMP/cf-qa.db"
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
