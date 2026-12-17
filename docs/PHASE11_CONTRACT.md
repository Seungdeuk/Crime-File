# Phase 11 계약 — 에피소드 선택, 관계도·행적, 투명 핫스팟, 시각 표기

서버(`backend/`, `docs/`, `tools/`)와 화면(`frontend/`)이 함께 지키는 약속이다. 모든 새 시나리오 필드는 **선택**이며, 쓰지 않은 기존 시나리오의 해시와 검증 결과는 바뀌지 않는다. 저장소에는 가짜(합성) 내용만 넣는다.

## 1. 새 선택 필드
| 위치 | 필드 | 공개 범위 | 뜻 |
|---|---|---|---|
| `Scenario` | `version: str` | 공개 목록 | 작가가 적는 판 번호 (예: `1.0`). 방 고정은 지금처럼 내용 해시로 한다 |
| `Scenario` | `victim: {name, intro?}` | 게임 시작 후 모두 | 관계도 가운데에 놓는 피해자 |
| `Character`, `CharacterPatch` | `victimTie: str` | 게임 시작 후 모두 | 피해자와의 **공개** 관계 한 줄 (짧게). 비공개인 `relationToVictim` 과 별개 |
| `Relation` | `label: str` | 관계의 `public` 을 따른다 | 선 위에 쓰는 짧은 설명 |
| `RoleTimelineEntry` | `met: [characterId]` | 본인 | 그때 만난 인물 (cast 안, 자기 자신 제외. 검증한다) |

## 2. 에피소드 목록
`GET /api/scenarios` 항목: 지금 필드 + `version: str|null`, `availability: "available"|"coming_soon"`. `coming_soon` 은 `difficulty`, `estimatedMinutes` 가 `null` 일 수 있고 `supportedPlayers`, `props`, `rules`, `genres` 는 빈 목록일 수 있다. 에피소드 번호, id 순.

- **제작 예정 카드:** 시나리오 루트의 `<id>/announcement.json` (`scenario.json` 이 없는 폴더). `id`, `episode`, `title`, `publicSynopsis` 필수, `genres`, `difficulty`, `estimatedMinutes`, `supportedPlayers`, `poster`(`public/…`) 선택. 모르는 필드는 거절한다. `scenario.json` 이 생기면 `announcement.json` 은 무시한다. 잘못된 파일은 목록에서 빠진다.
- 검증에 실패한 시나리오는 지금처럼 목록에서 빠지고 방을 만들 수 없다.
- 개발용(`episode == 0`)은 목록에서 뺀다. 환경 변수 `SHOW_DEV_EPISODES=1` 이면 보인다. 상세 조회와 방 생성은 지금처럼 id 로 가능하다.
- `POST /api/rooms` 에 제작 예정 id 를 보내면 409 `episode_unavailable`. 지원하지 않는 인원은 지금처럼 400.
- 목록·상세·포스터 응답에는 위 공개 메타데이터만 담는다.
- 초대 링크·방 코드(`/r/CODE`) 흐름은 바뀌지 않는다.
- **목록 화면:** 폰 2열, 태블릿 3열, 데스크톱 4열. 포스터 2:3, 카드 전체가 누르는 영역, 카드·제목 영역 높이 통일. 카드에는 포스터·번호·제목·인원·예상 시간·난이도만(소개와 방 생성은 선택한 뒤). 제작 예정은 잠금과 `COMING SOON`. 그림을 읽는 동안 같은 크기의 스켈레톤. 상세에서 돌아오면 스크롤 위치 유지. 참가 코드 입장은 목록과 따로 둔다.

## 3. 상태·역할 응답
- `StateDTO.victim: {name, intro?} | 없음` — 게임이 시작된 뒤에만. 초상화는 지금의 `images.victimPortrait` 를 쓴다.
- `PlayerDTO.victimTie?` — 게임 시작 뒤. `publicRelations[]` 에 `label?`.
- `RoleCardDTO.relations[].label?`, `timeline[].met?` (characterId 목록). 지금처럼 본인 토큰의 `/me/role` 로만 나간다.

## 4. 관계도
- **전체 관계도**(인물 탭): 가운데 피해자, 참가자는 좌석 순으로 같은 간격. 선은 `victimTie` 와 `public` 관계만. 모든 인물·선은 같은 모양이다.
- **개인 관계도**(내 역할 > 관계): 나를 중심으로 `/me/role` 의 관계와 `relationToVictim`. 비공개 관계는 "나만 봄" 표시(붉은 위험색 금지). 역할 카드의 가림 안에서만 그린다.
- 인물을 누르면 상세. 그림 대신 읽을 수 있는 목록을 함께 둔다. `victim` 이 없으면 "피해자"로, 초상화가 없으면 이름 첫 글자로 그린다.

## 5. 행적 타임라인
`timeline` 이 있으면 세로 타임라인(시각·장소·행동·관련 인물, 눌러 펼침). `met` 이 없으면 본문에 나온 출연자 이름(전체 이름 또는 성을 뺀 이름)으로 표시한다. 원문 보기는 그대로 둔다. `timeline` 이 없으면 `whereabouts` 원문.

## 6. 핫스팟
- 장소 그림 위에는 아무 표시(테두리·이름·확인함·잠김)도 그리지 않는다. 누를 때의 강조, 비활성 점선도 없다. 평면도의 방 버튼과 방문 표시는 그대로.
- 아래 "살펴볼 곳" 목록은 기본 화면에서 없앤다. **"글로 조사하기"** 전환(기기에 저장)을 켜면 지금의 목록이 나온다. 그림을 불러오지 못하면 자동으로 목록을 보인다.
- 누름 → 확인 시트 → 확정할 때만 요청·차감 (지금 흐름). 빈 곳, 끌기, 두 손가락 확대는 아무것도 하지 않는다. 확인한 물건은 다시 눌러 무료로 연다.
- 겹친 영역은 작은 것이 위. 남은 횟수가 없으면 누를 때 알려 준다.
- 발견했지만 못 푼 퍼즐은 지금의 "내 잠긴 것"과 증거함에서 연다.

## 7. 시각 표기
- 화면의 문장 속 `HH:mm:ss` 는 `HH:mm` 으로 보인다. 원문은 서버·파일에 그대로 둔다. 초가 있던 글 묶음에는 **"초 단위 보기"** 전환을 둔다(어느 카드든 같은 방식, 특정 카드를 강조하지 않는다).
- 타이머의 `m:ss` 와 "N초 후" 안내는 그대로.
- 시각·시간대가 줄 중간에서 끊기지 않게 한다. 실제 시계 시각(복구 코드 만료 등)도 시:분까지만.
