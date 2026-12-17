# Phase 5 콘텐츠 호환성 검증

합성 콘텐츠와 EP.00 만 사용했다. 본편과 `private_scenarios/` 는 열람하지 않았다.

## 1. 생성기

저장소 루트에서 실행한다. 출력 폴더는 저장소 밖이어야 한다.

```powershell
backend\.venv\Scripts\python tools\synthetic\generate.py <출력폴더> [--timer short|normal|slow] [--only syn-hires ...] [--broken] [--no-browser]
```

- `--short` 는 `--timer short`(라운드 5초, 투표 15초, 결과 단계 1초). `slow` 는 r-brief 5초, 나머지 600초(수동 화면 점검용).
- 브라우저 QA: 출력 폴더를 `SCENARIO_DIR` 로 지정해 서버를 띄운다.
- JPG/WebP 는 로컬 Chrome/Edge headless canvas(`CHROME_PATH` 로 지정 가능), PNG 는 zlib 로 만든다. 새 패키지는 설치하지 않았다.

| 시나리오 | 내용 (모두 4·5·6인) |
|---|---|
| `syn-defense` | 최종 토론 뒤 `r-defense`(최종 변론) |
| `syn-noimage` | 이미지 필드·assets 폴더 없음, evidence 모드 + location 모드 |
| `syn-hires` | 이미지 34개 118 MiB, JPG/PNG/WebP, 긴 변 2000~4032px, 가로·세로·정사각 |
| `syn-bulk` | variant 당 증거 42개, 개인 대본 필드 3000자 이상, 개인 정보 5건 |
| `broken/<사례>/` | `--broken`: 누락, 대소문자 불일치, 잘린 파일, 가짜 내용, 0바이트, .gif, .svg, 40 MiB 초과 |

측정 (`--short` 출력 필요):

```powershell
backend\.venv\Scripts\python tools\synthetic\measure.py <출력폴더> --scenario syn-hires --port 8230 --json <파일>
```

## 2. 자동 테스트 결과

`backend/tests/content/` : 29건. C-1 수정 전에는 23 통과 / 6 xfail 이었고, 수정 후에는 xfail 표시를 제거했다. 최신 수치는 전체 회귀 보고(`reports/phase5/summary.json`)를 따른다.

| 항목 | 4·5·6인 |
|---|---|
| 검증기 통과 (4개 시나리오) | 오류 0. 경고는 의도한 것뿐: `syn-bulk` 의 `LINT_LONG_TEXT`, `syn-hires` 의 `ASSET_LARGE` |
| 최종 변론 전체 게임 | 3/3 통과 (+ 타이머 만료 진행 1건) |
| 이미지 없음 전체 게임 | 3/3 |
| 다수 증거·장문 전체 게임 | 3/3 |
| 고해상도 이미지 전체 게임 (바이트 일치·헤더·401·종료 전 404) | 3/3 |
| EP.00 전체 게임 | 3/3 |
| 누락·대소문자 참조: 검증기 거부 + 서버 목록 제외 | 2/2 |
| 로드 후 파일 삭제: 404, 게임 완주 | 1/1 |

API 게임은 in-process TestClient + 수동 시계다. 투표 결과는 4인 검거, 5인 동률 후 검거, 6인 범인 승리.

## 3. 측정 (6인, 로컬 PC 루프백, uvicorn 1프로세스, 각 5회 중앙값)

| 이미지 | 크기 | 응답 시간(중앙값) |
|---|---|---|
| JPG/WebP (2000~4032px) | 0.85~2.6 MiB | 9~20 ms |
| PNG (2000~4000px) | 6.1~19.2 MiB | 23~67 ms |
| 6명 동시에 가장 큰 파일(19.2 MiB) | - | 가장 느린 요청 182 ms |

- 한 참가자가 볼 수 있는 이미지를 한 번씩 모두 받으면 최대 109.7 MiB. 20 Mbps 라면 약 46초(계산값, 실측 아님).
- 합성 이미지는 잡음을 넣은 그림이라 실제 사진과 압축률이 다를 수 있다.

| JSON 응답 (`syn-bulk` 6인 종료 시점) | 크기 | 시간(중앙값) |
|---|---|---|
| `GET state` | 약 207 KiB | 13 ms |
| `GET me/role` | 약 54 KiB | 6 ms |

`syn-hires` 의 state 는 약 17 KiB.

## 4. 발견 결함

### C-1 검증기가 쓸 수 없는 이미지를 통과시킨다 (Backend) — 수정됨

수정: 허용 확장자·파일 서명·0바이트·잘림 검사, 5 MiB 초과 경고, 25 MiB 초과 오류 (`app/scenario/assets.py`). 아래는 수정 전 발견 기록이다.

`validator_ok=True`, 경고 0 인데 4인 게임에서 해당 증거 이미지를 요청하면 다음과 같다.

| 사례 | API 응답 | 플레이어 영향 |
|---|---|---|
| 앞 1/3 만 남은 PNG | 200 image/png | 그림이 깨짐 |
| 이름만 .png 인 HTML 문자열 | 200 image/png | 표시 실패 |
| 0바이트 | 200 image/png, 0바이트 | 표시 실패 |
| `.gif`, `.svg` 참조 | 404 | 작성자는 통과로 알지만 게임에서 항상 실패 |
| 40 MiB 초과 | 200, 42 MB 전송 | 모바일 데이터·로딩 시간 |

재현: `generate.py <폴더> --broken` 후 `python -m app.scenario.validate <폴더>\broken\ext-gif`. 자동 재현은 `tests/content/test_broken_assets.py` 의 xfail 6건(strict: 고치면 XPASS 로 실패하므로 표시를 뗀다).

제안: 확장자 허용 목록(.png/.jpg/.jpeg/.webp), 파일 앞부분 서명과 확장자 일치, 0바이트 거부, 파일 크기 상한, 가능하면 끝 표식(PNG IEND, JPEG EOI, RIFF 길이) 확인. 상한 값은 정해진 적이 없다(`docs/DESIGN.md` 에도 미정으로 기록). 예: 파일당 5 MiB 오류.

## 5. 참고 (결함으로 단정하지 않음)

- 방 이미지는 `Cache-Control: private, no-store` 이고 프런트도 `cache: 'no-store'` 라 화면을 다시 열 때마다 새로 받는다. 큰 이미지 시나리오에서는 비용이 크다. 본편 제작 지침에 긴 변 2048px 안팎의 JPG/WebP 를 권장하는 것이 좋다.
- 장문 시나리오의 state(약 207 KiB)는 변경 때마다 전원에게 간다. 프록시의 응답 압축은 HTTP 에만 적용되며 WebSocket 압축 여부는 확인하지 않았다.
- 최종 변론은 전용 라운드 유형이 없어 `discussion` 으로 만든다(발언 순서 제어 없음). 검증기는 이 라운드를 "최종 토론"으로 보므로 `mandatoryRevealBy` 를 변론 라운드로 지정할 수 있고, 그 증거는 투표 시작 때 공개된다.

## 6. 미검증

- 브라우저에서의 표시(큰 이미지 디코딩, 메모리, 확대, 레이아웃, 장문 스크롤)와 실기기.
- 실제 무선망 전송 시간, 서버 메모리·CPU(Deploy 담당 측정), 여러 방 동시 이미지 부하.
- 손상 이미지를 받은 프런트의 화면 동작.
- Linux 에서의 대소문자 불일치 처리.
- 실제 본편 시나리오.
