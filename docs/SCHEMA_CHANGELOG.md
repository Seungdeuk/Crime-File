# 스키마 변경 이력 (SCHEMA_CHANGELOG)

`schemaVersion` 은 계속 **1** 입니다. 모든 변경은 **선택 필드 추가**이며, 필드가 없는 기존 시나리오(EP.00)는 그대로 유효하고 같은 검증 결과를 냅니다. 필수 필드 변경이나 기존 의미 변경이 필요해지면 `schemaVersion` 을 올리는 별도 검토를 합니다.

## 첫 대화 (v1 선택 필드)

역할에 `firstLine`, `publicAlibi`, `actionGuide`, `culpritTip`을 추가했습니다. 기존 자료의 기본값은 null이며 생략 시 이전 해시를 유지합니다. 구버전 검증기는 거부하므로 서버를 먼저 갱신합니다.

## 잠금 전 조사 기록 (v1 선택 필드)

기본적으로 퍼즐 물건에는 보상 증거만 둔다. 예외로 `previewEvidenceId`에 같은 물건의 비보상 증거 한 건을 지정할 수 있다. 최초 퍼즐 발견 라운드보다 이른 조사와 모든 발견 라운드에서 얻을 수 있어야 한다. 물건을 직접 조사할 때만 기존 획득 규칙으로 지급하며 퍼즐을 풀어야 얻는 정보는 넣지 않는다. 잘못된 연결은 `PUZZLE_PREVIEW_INVALID`로 거부한다. 생략하면 기존 검증 및 해시가 유지된다. 새 필드를 사용하려면 먼저 서버를 갱신한다.

> 구버전 검증기는 새 필드를 거부합니다 (`extra="forbid"`). 새 필드를 쓴 시나리오를 구버전 서버에 올리지 마세요.

## Phase 11 (2026-12, schemaVersion 1, 선택 필드 추가)

| 위치 | 필드 | 뜻 | 기본값 |
|---|---|---|---|
| `scenario.json` | `version` | 작가가 적는 판 번호 (목록에 표시, 해시에 미포함) | 없음 |
| `scenario.json` | `victim {name, intro?}` | 관계도 가운데의 피해자 (게임 시작 후 모두) | 없음 |
| `characters[]`, `characterPatches` | `victimTie` | 피해자와의 공개 관계 | 없음 |
| `roles.<id>.relations[]` | `label` | 관계도 선의 짧은 설명 (공개 범위는 `public`) | 없음 |
| `roles.<id>.timeline[]` | `met[]` | 그때 만난 인물 (본인만) | `[]` |
| `<id>/announcement.json` | (새 파일) | 제작 예정 카드. 가이드 §2.1 | – |

- 새 필드를 쓰지 않는 시나리오의 해시·검증 결과는 그대로입니다.
- 검증: 오류 `TIMELINE_MET_UNKNOWN`·`TIMELINE_MET_SELF`·`TIMELINE_MET_DUPLICATE`. 경고 `LINT_VICTIM_TIE_PARTIAL`·`LINT_PUBLIC_RELATION_UNEVEN`·`LINT_RELATION_LABEL_PARTIAL` (`victim`·`victimTie`·`label` 중 하나라도 쓴 시나리오만).
- 서버: `GET /api/scenarios` 에 `version`·`availability` 추가, 제작 예정 포함. 개발용(`episode: 0`)은 `SHOW_DEV_EPISODES=1` 일 때만 목록에 보입니다. 제작 예정 ID 로 방을 만들면 409 `episode_unavailable`. 상태에 `victim`·`players[].victimTie`·`publicRelations[].label`, 역할 카드에 `relations[].label`·`timeline[].met`. 서버와 프런트를 함께 배포합니다.
- 화면: 장소 그림 위의 핫스팟 표시를 없앴습니다. 가이드 §6.9, 설계 기준 §11.6.

## 퍼즐형 증거 (2026-12, schemaVersion 1, 선택 필드 추가)

| 위치 | 필드 | 뜻 | 기본값 |
|---|---|---|---|
| `variants/<인원>.json` | `puzzles[]` (`id`, `locationId`, `hotspotId`, `title`, `prompt`, `image?`, `input`, `answers`, `ignoreSpaces?`, `discoverRounds`, `solveRounds?`, `discussionAccess?`, `hints?`, `rewards`, `explanation`) | 오브젝트를 풀어야 얻는 증거 (`hotspot` 전용) | `[]` |

- `puzzles` 가 없는 시나리오의 해시·검증 결과·화면은 그대로입니다. 검증 코드는 가이드 §6.10.
- 서버: `POST /rooms/{code}/puzzles/{ref}/answer`·`hint`, 상태의 `puzzles[]`(본인이 발견한 것만), 종료 후 `result.truth.puzzles`. DB 에 `puzzle_progress` 표가 자동으로 생깁니다. 서버와 프런트를 함께 배포합니다.

## Phase 8 (2026-12, schemaVersion 1, 선택 필드 추가)

| 위치 | 필드 | 뜻 | 기본값 |
|---|---|---|---|
| `rounds[].investigation` | `mode: "hotspot"` | 평면도·오브젝트 수사 | `evidence` |
| `rounds[].investigation`, `roundPatches` | `objectsPerLocation` | 장소마다 조사할 오브젝트 수 (`hotspot` 전용) | `3` |
| `locations[]` | `mapArea {x,y,w,h}` | 평면도 위 영역 | 없음 |
| `locations[]` | `hotspots[]` (`id`, `label`, `x`, `y`, `w`, `h`, `note?`, `zoomImage?`) | 상세 그림의 오브젝트 | `[]` |
| `evidence[]` | `hotspotId` | 증거가 나오는 오브젝트 | 없음 |

- `evidence`·`location` 방식과 기존 시나리오의 해시·검증 결과는 그대로입니다.
- 검증: 오류 `AREA_OUT_OF_BOUNDS`·`DUP_HOTSPOT_ID`·`HOTSPOT_NO_*`·`EVIDENCE_HOTSPOT_UNKNOWN`·`EVIDENCE_HOTSPOT_MISSING`, 경고 `HOTSPOT_SMALL`·`HOTSPOT_OVERLAP`·`HOTSPOT_FEW_OBJECTS`·`LINT_HOTSPOT_HINT`.
- 서버 동작: `investigate` 요청에 `hotspotRef` 추가. 끝난 `hotspot` 수사 라운드의 장소 조사 기록이 모두에게 보입니다. 종료 후 증거 기록에 찾은 사람(`foundBy`)이 추가됐습니다(모든 방식). 서버와 프런트를 함께 배포합니다.

## Phase 7 (2026-12, schemaVersion 1, 선택 필드 추가)

| 위치 | 필드 | 뜻 | 기본값 |
|---|---|---|---|
| `roles.<id>` | `summary[]`, `timeline[]`(`time`, `place?`, `text`) | 핵심 요약, 개인 행적 | `[]` |
| `roles.<id>` | `heard[]`, `guesses[]`, `unknowns[]` | 들은 것·추측·모르는 것 | `[]` |
| `roles.<id>` | `answerGuide`, `fullScript[]` | 말하기 지침, 상세 원문 | `""`, `[]` |
| `evidence[]` | `presentation` (`document`·`receipt`·`photo`·`object`·`letter`) | 화면 모양 | 없음 |
| `rounds[]` | `type: "scene"` | 첫 수사 전 사건 현장 공개 라운드(`image`, `mcText`). 쓰지 않으면 지금과 같음 | – |

- 기존 시나리오의 해시·검증 결과는 그대로입니다.
- 검증: 경고 `LINT_ROLE_STRUCTURE_ASYMMETRIC`, 정보 `IMAGE_ABOVE_TARGET`.
- 서버 동작: 게임 시작 때 `publicSynopsis`·`rules` 를 방에 저장합니다. 증거별 개인 메모가 추가됐습니다. 서버와 프런트를 함께 배포합니다.

## Phase 6 (2026-12, schemaVersion 1, 선택 필드 추가)

| 위치 | 필드 | 뜻 | 기본값 |
|---|---|---|---|
| `options` | `revealAllEvidenceAfterGame` | 종료 후 전체 증거 공개 | `false` |
| `scenario.json`, `variants/N.json` | `caseRecords[]` (`id`, `title`, `paragraphs`, `visibleFromRound?`) | 게임 중 사건 기록에 보이는 공개 정보 | `[]` |
| `solution` | `evidenceNotes.<증거>` (`meaning`, `links`, `category`) | 종료 후 증거 해설 | `{}` |
| `solution` | `characterReveals.<캐릭터>` (`secrets`, `relationships`, `motive`, `notes`) | 종료 후 인물 해설 | `{}` |

- 기존 시나리오의 해시·검증 결과·화면 내용은 그대로입니다(EP.00 해시 불변).
- 검증: `LINT_NO_MANDATORY_EVIDENCE` 경고 → 정보. 정보 `LINT_MULTI_ROUND_EVIDENCE`, 경고 `LINT_NOTES_NOT_SHOWN`, 오류 `DUP_CASE_RECORD_ID`·`CASE_RECORD_UNKNOWN_ROUND`·`EVIDENCE_NOTE_*`·`CHARACTER_REVEAL_*` 추가.
- API 변경(시나리오 형식과 무관): `investigate` 요청에 `roundIndex` 필수. 서버와 프런트를 함께 배포해야 합니다.

## Phase 5 (2026-12, schemaVersion 1, 필드 변경 없음·검증 강화)

- 이미지 파일 검사 추가: 확장자는 png/jpg/jpeg/webp 만, 0바이트·확장자와 다른 서명·잘린 파일·25 MiB 초과는 **오류**, 5 MiB 초과는 경고 (`ASSET_*`). 이전에 통과하던 시나리오가 오류가 되면 목록에서 제외되고 그 시나리오의 방은 서버 재시작 때 중단되므로, **배포 전에 새 검증기로 시나리오를 검증**하세요.

## Phase 3 (2026-12, schemaVersion 1, 선택 필드 추가)

### 의미 설명 변경 (필드·값 변경 없음)
- `advance.mode: all_ready` 의 조기 진행 조건이 "접속 중인 참가자 전원"에서 "**착석한 참가자 전원**의 동의(접속이 끊긴 참가자는 자동 동의 아님, 동의 취소 가능)"로 명확해졌습니다. 시나리오 형식은 그대로이며 시간 상한은 항상 적용됩니다 (DESIGN §24).

### 새 필드
| 위치 | 필드 | 뜻 | 기본값 |
|---|---|---|---|
| `rounds[].investigation` | `mode` | `evidence`(카드 1장씩) / `location`(장소 단위) | 생략 = `evidence` |
| `locations[]` | `image` | 장소 미리보기 이미지 (`public/`). 이전부터 있던 필드이며 이제 게임 시작 후 참가자에게 표시 | 없음 |
| `locations[]` | `detailImage` | 장소 상세 이미지 (`private/`, 그 장소를 조사한 사람만) | 없음 |
| `rounds[]` | `image` | 라운드 시작 이미지 (`public/`) | 없음 |
| 최상위 `scenario.json` | `victimPortrait`, `briefingImage`, `siteMap` | 피해자 초상화·브리핑·현장 배치도 (`public/`) | 없음 |
| 최상위 `scenario.json` | `imageAlt` | 이 파일에 선언된 이미지의 대체 텍스트 (경로 → 텍스트) | `{}` |
| `variants/N.json` 최상위 | `imageAlt` | 이 파일에 선언된 이미지의 대체 텍스트 | `{}` |
| `roles.<id>.privateUpdates[]` | `image` | 개인 정보 이미지 (`private/`) | 없음 |
| `evidence[].content` (image) | `transcript` | 이미지 판독 텍스트 | 없음 |
| `solution` | `truthImage` | 진상 이미지 (`private/`, 게임 종료 후) | 없음 |
| `solution` | `endingImages` | 캐릭터별 엔딩 이미지 (`private/`, 키는 cast) | `{}` |
| `evidence[].tags` | `kind` | 제작·검수용 분류 (`decisive` `connective` `alibi` `red_herring` `macguffin` `narrative`). 서버 전용·엔진 미강제 | 없음 |

### 새 검증
- 오류: 새 이미지 경로 전부에 폴더 규칙(`public/` vs `private/`)·정규형·`..` 금지·대소문자 일치·존재 검사 (`ASSET_*`), `imageAlt` 키가 같은 파일에 선언된 이미지가 아님 (`IMAGE_ALT_UNKNOWN_PATH`), `endingImages` 키가 cast 에 없음 (`ENDING_IMAGE_UNKNOWN_CHARACTER`).
- 경고(`mode: "location"` 라운드만): `LOCATION_CHARGES_EXCEED_LOCATIONS`, `LOCATION_NO_EVIDENCE`. `mode` 가 없는 라운드는 영향 없음.
- 린트 경고: `LINT_MANDATORY_RED_HERRING`(필수 증거가 red_herring), `LINT_ID_HINT`(증거 ID·이미지 파일명에 `culprit` `decisive` 등).
- 정보(info, 기본 출력 안 함, `--info` 로 표시, 오류·경고 집계에 미포함): `IMAGE_NO_TRANSCRIPT`, `IMAGE_NO_ALT`, `LINT_KIND_PARTIAL`, `LINT_NO_DECISIVE`.
- `resolve_variant`: `ResolvedVariant.victimPortrait/briefingImage/siteMap` 은 공통 정의 값, `imageAlt` 는 공통 → Variant 순서 병합(Variant 우선).

### 시나리오 해시 변경 (DESIGN §21.3)
- 이전: `sha256(canonical JSON(model_dump(by_alias, exclude={"hash"})))` — 기본값 필드까지 포함해, 선택 필드를 모델에 추가하면 모든 시나리오 해시가 바뀜.
- 이후: `"h2:" + sha256(canonical JSON(model_dump(mode="json", by_alias=True, exclude={"hash"}, exclude_defaults=True)))`.
  - 새 선택 필드를 기본값과 함께 추가하거나 기본값을 명시해도 **기존 시나리오 해시는 불변**.
  - 내용(역할·증거·정답·라운드·이미지 경로·대체 텍스트)이 바뀌면 해시가 바뀜. 이미지 파일의 바이트는 포함하지 않음.
  - **규칙: 기존 필드의 기본값은 바꾸지 않는다.** 바꾸면 해시가 변경을 못 잡는다. 기본값을 바꾸고 싶으면 새 필드를 추가한다. `tests/test_schema_hash.py` 의 기본값 스냅숏이 이를 고정한다.
- EP.00 해시 변화 (이 변경으로 한 번만 바뀜. 이후 선택 필드가 추가되어도 유지):

| 인원 | 이전 (64자 hex) | 이후 (`h2:`) |
|---|---|---|
| 4 | `c9f5d76d4b58b54818ef7e290accfddaa8a4064a742fd8b9f2f55cb1e51e0274` | `h2:ed4b73e5dd84ba91b802df699f339ff38a76cce43adc6780e50274f1f72ff5c8` |
| 5 | `4b4ff9e1ae810f54a2f20b37778cd3cd782e4d9237cd05eac827791d7f89b8b9` | `h2:9747969717f99313e4f8e903fb6487f541ba92a6c5df77a631b0ab7ef9b8ac6f` |
| 6 | `9dccc48ccc9e8ddd97e6eaf1efdbcdb982a44f56f453274522200b4d2a629a7b` | `h2:1a7168b6b9fbf1ee7f730ba2f5e31e065543ffc90e5d27a7b0d3ccf0bee9180e` |

- 배포 영향: 구 해시(`h2:` 없음)의 LOBBY 방은 현재 해시로 재고정, RUNNING/RESULT 방은 중단 (계약 §2.2 `recover_rooms`).

### 문서·도구
- `docs/scenario.schema.json`, `docs/variant.schema.json`, `docs/SCENARIO_GUIDE.md` 필드표를 `python -m app.scenario.schema` 로 재생성 (열거형 표 추가).
- `SCENARIO_GUIDE.md` 에 location 모드 규칙(6.1), 이미지 규칙(6.2), 제작 가이드(11.5) 추가.
- `tools/build_authoring_kit.py` 로 `scenario-authoring-kit.zip` 생성.
- 합성 테스트 시나리오 `backend/tests/fixtures/scenarios/syn-location/` (센티널은 `SENTINELS.md`).

## Phase 1 (schemaVersion 1)
확정, 변경 없음.
