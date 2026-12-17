# Phase 8 계약 — 평면도·오브젝트 수사 (`hotspot` 방식)

브랜치 `phase7-ux` (Phase 7 커밋 `4160165` 위). 설계 배경은 `HOTSPOT_DESIGN.md`. 기존 `evidence`·`location` 방식은 바뀌지 않는다.

## 0. 공통 규칙
- 보고·문서는 한글. git commit/push 는 Lead 만. 원격 push·배포 금지. 저장소 밖 `Documents\`, `private_scenarios/` 는 열지 않는다. 테스트는 합성 데이터와 EP.00 만.
- 조사하기 전의 오브젝트는 증거 유무와 관계없이 **똑같은 모양의 데이터**다. 받아서 화면에서 숨기는 방식 금지.
- 새 시나리오 필드는 모두 선택. 5·6인 기능을 제거하지 않는다.

## 1. 스키마
- `scenario.siteMap`(기존, 공개) = 평면도. `imageAlt` 로 설명.
- `locations[].mapArea?: {x,y,w,h}` 평면도에서 누르는 영역 (원본 그림에 대한 비율 0~1, `x+w<=1`, `y+h<=1`).
- `locations[].detailImage`(기존, 비공개) = 장소 상세 그림.
- `locations[].hotspots?: [{id, label, x, y, w, h, note?, zoomImage?}]` (`zoomImage` 는 `private/`). 좌표는 상세 그림에 대한 비율.
- 라운드 `investigation.mode: "hotspot"`, `charges` = 장소 수(생략 시 2), `objectsPerLocation` = 장소마다 조사할 오브젝트 수(생략 시 3, 1~10, hotspot 에서만).
- `evidence[].hotspotId?` 그 증거가 나오는 오브젝트. hotspot 라운드에서 얻는 증거는 필수.

## 2. API
`POST /api/rooms/{code}/investigate` — `roundIndex` 와 `locationId` | `evidenceRef` | `hotspotRef` 중 정확히 하나.
- hotspot 라운드: `locationId` = 장소 입장(새 장소면 장소 1회. 같은 라운드 재입장 무료). `hotspotRef` = 오브젝트 조사(이번 라운드에 처음이면 그 장소의 1회. 같은 라운드 재확인 무료). 입장만으로는 증거를 주지 않는다.
- 이번 라운드에 입장하지 않은 장소의 오브젝트, 모르는 ref, 다른 방의 ref = 404. 장소 초과 409 `no_charges`, 오브젝트 초과 409 `no_object_charges`. 지난 라운드 409 `stale_round`. 멱등(requestId)·일시정지 처리는 기존과 같다.
- 라운드가 바뀌면 횟수가 새로 시작하고 이월하지 않는다.

## 3. 상태 응답
### 3.1 `investigation` (mode `hotspot`)
```
{ mode: "hotspot", chargesTotal, chargesLeft,        // 장소
  objectsPerLocation: number,
  roundNo: number,                                   // 몇 번째 수사 라운드인가 (1부터)
  siteMap?: ImageDTO,
  locations: [{ id, name, description, visited,       // visited = 이번 라운드에 입장함
                image?: ImageDTO,                      // 미리보기(공개)
                mapArea?: {x,y,w,h},
                detail?: {                             // visited 인 장소에만 있음
                  image?: ImageDTO,                    // 상세 그림
                  objectsLeft: number,
                  objects: [{ ref, label, x, y, w, h,
                              checked: boolean,        // 이번 라운드에 조사함
                              checkedBefore: boolean,  // 지난 라운드에 조사한 적 있음 (본인만의 기록)
                              result?: { note?: string, zoomImage?: ImageDTO, evidenceRefs: string[] } }]  // checked 일 때만
                } }] }
```
`result` 에 note·zoomImage 가 없고 `evidenceRefs` 가 비어 있으면 "특별한 단서 없음". 증거 내용은 `evidence.mine` 에서 ref 로 찾는다. `objects` 순서는 방별 고정 섞기(작성 순서 아님).

### 3.2 `investigationLog` (hotspot 라운드를 쓰는 시나리오에서, 끝난 수사 라운드만)
```
investigationLog?: [{ roundIndex, roundTitle, entries: [{ playerId, name, locations: string[] }] }]
```
`name` 은 인물 이름(닉네임). `locations` 는 장소 이름(작성 순서). 오브젝트·증거·시각·횟수는 없다. 진행 중인 수사 라운드는 포함하지 않는다.

### 3.3 종료 후 증거 기록 (`result.truth.evidenceRecord.items[]`)
추가: `foundBy: string[]` (찾은 사람 이름, 모든 방식), `objectName?: string` (hotspot 에 연결된 증거). "미공개 = 범인" 같은 자동 해설은 만들지 않는다.

## 4. 이미지 접근
- 평면도(`sitemap`)·미리보기: 기존 규칙. 상세 그림(`locdetail`): 그 장소에 입장한 적 있는 사람.
- 확대 그림: 새 종류 `hotzoom`, key = hotspotRef. 그 오브젝트를 조사한 적 있는 사람만. 종료 후에도 같은 규칙.

## 5. 화면 (Frontend 에이전트, `frontend/**` 만)
- hotspot 방식의 조사 패널: **평면도 → 장소 → 오브젝트 → 결과**.
- 평면도: `siteMap` 그림 위에 `mapArea` 버튼(비율 좌표), 장소 이름, "다녀옴" 표시(색만으로 구분하지 않음), "n차 수사 · 남은 장소 N곳". 확대(+/−/원래대로)와 이동(스크롤·터치) — 그림과 버튼이 같은 상자 안에서 함께 커져 좌표가 어긋나지 않아야 한다. 아래에 같은 장소 목록 버튼. 평면도나 mapArea 가 없으면 목록만.
- 새 장소를 고르면 "장소 조사 1회를 씁니다" 확인. 이미 간 장소는 바로 들어간다.
- 장소 화면: 장소 이름·라운드·"이 장소에서 남은 오브젝트 N개"·"평면도로". 상세 그림 위 오브젝트 버튼(모두 같은 모양, 조사한 것만 "확인함" 글자), 확대·이동, 아래에 같은 오브젝트 목록. 상세 그림이 없으면 목록만.
- 새 오브젝트를 고르면 확인("조사 1회를 씁니다") 후 요청, 결과를 시트로: 증거(내용, 그 자리에서 공개), 설명, 확대 그림, 또는 "특별한 단서를 찾지 못했습니다". 조사한 오브젝트를 다시 누르면 확인 없이 결과를 다시 보여 준다.
- 오브젝트 횟수를 다 쓰면 남은 오브젝트는 누를 수 없고 이유를 글로 알린다.
- "조사 마침"은 기존 동의 흐름. 장소·오브젝트 기회가 남으면 확인창에서 알린다. 단계 안내 문구에 hotspot 용 문구를 둔다("평면도에서 장소를 고릅니다" 등, 특정 장소·물건을 가리키지 않음).
- `investigationLog`: 증거함 탭에 "조사 기록" (라운드별, 이름 — 장소들). "장소에 갔다고 모든 물건을 본 것은 아닙니다." 안내.
- 결과 화면 증거 기록: 찾은 사람(`foundBy`, 없으면 "아무도 찾지 못함"), 오브젝트 이름.
- 기존 `location`·`evidence` 화면은 그대로. 가로 넘침 없음(375px), 200% 글자, 터치 48px(작은 영역은 목록으로 보완), 본문 16px·줄 간격 1.75, 기존 글꼴 체계.

## 6. 소유권
Lead: `backend/**`, `docs/**`, `tools/**`, 저장소 밖 자료. Frontend 에이전트: `frontend/**` 만. 기존 테스트를 삭제하거나 약화하지 않는다.

## 7. 글꼴 최적화 검토 (구현 변경 없음)
- 배포 파일(woff2): Pretendard 92개 2.9MB, Noto Serif KR 248개 6.4MB, Gowun Batang 190개 2.9MB, Black Han Sans 88개 0.6MB, CF Record Mono 4개 0.6MB. 브라우저는 `unicode-range` 로 **화면에 쓰인 조각만** 받는다 (Phase 7 측정: 대기실 284KB, 결과까지 956KB).
- **시나리오별 서브셋은 권장하지 않는다.** 비공개 대본의 글자로 만든 글꼴 파일은 누구나 받을 수 있는 정적 파일이라 글자 목록이 내용을 암시하고, 지금의 조각 방식보다 줄어드는 양도 작다.
- 더 줄이려면(미적용): CF Record Mono 한글 조각(최대 304KB) 사용처 축소, Noto Serif KR 700 하나만 쓰기, 구형 woff 대체 파일 제외.

## 8. 독립 보안 검토 (Critical·High·Medium 없음)
- **Low, 알고 남겨 둠:** 누군가 새 장소·오브젝트를 조사할 때마다 방 `version` 이 올라 전원에게 상태가 전달된다. 개발자 도구로 세면 다른 사람이 **몇 번** 조사했는지 어림할 수 있다 (무엇을 조사했고 무엇을 찾았는지는 알 수 없다). `location`·`evidence` 방식에도 있던 구조이며, 없애려면 개인 행동용 별도 revision 이 필요하다.
- CSP 헤더는 Caddy 설정에만 있다 (기존과 같음).
