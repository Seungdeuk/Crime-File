# syn-location 센티널 목록 (합성 테스트 전용)

이 폴더는 **합성 시나리오**이다. 실제 사건·본편 내용이 아니다. 누출 검사(REST·WS·이미지·오류·로그)에서 "나오면 안 되는 문자열"을 찾기 위해 고유 문자열(센티널)을 넣어 두었다.
`tests/fixtures/syn.py` 의 `collect_sentinels()` 가 JSON 에서 `SENTINEL_*` 를 모두 모아 주고, `HIDDEN_ID_FRAGMENTS`/`EVIDENCE_IDS` 에 ID·파일명 조각이 있다.

규칙: `SENTINEL_<종류>_V<인원>[_<세부>]` (대문자). 공개 가능한 표식은 `PUBLICMARK_*` (공개 응답에 **있어야** 하는 문자열).

## 구성
- 인원판 4·5·6 (범인: 4인 `charlie`, 5인 `echo`, 6인 `foxtrot`), 캐릭터 풀 `alpha bravo charlie delta echo foxtrot`.
- 장소 5곳: `atrium`(1·2차, 1차 4개 + 2차 1개 신규), `lab`(1차 1개, 2차 2개), `garden`(1·2차 공통 1개), `vault`(1차만 2개), `roof`(2차만 1개).
- 라운드: r-read(all_ready) r-brief r-intro(all_ready) r-inv1(timer, location, charges 2) r-talk1(all_ready) r-inv2(all_ready, location, charges 2) r-talk2 r-vote. 시간은 8~25초.
- 필수 증거: `ev-vault-receipt`(mandatoryRevealBy r-talk1), `ev-smoking-gun`(mandatoryRevealBy r-inv2).
- 개인 정보(privateUpdates): `alpha` `pu-hidden-twist`(r-talk1, 이미지 포함), `bravo` `pu-bravo-extra`(r-brief), 범인 `pu-final-push`(r-inv2).
- 인원판 패치: 4인 r-inv2 durationSec 25, 6인 r-inv1 charges 3, 5인 없음.
- 린트: 증거 ID `ev-smoking-gun`/`ev-culprit-hint-report`, 파일명 `decisive-photo.png` 은 일부러 정답을 암시하는 이름이다. 검증기가 `LINT_ID_HINT` 경고를 내는 것이 정상이다(오류 아님). `ev-atrium-photo` 는 transcript 가 없어 정보(info) 항목이 나온다.

## 센티널 (노출 가능 시점)
| 패턴 | 위치 | 보여도 되는 시점·대상 |
|---|---|---|
| `SENTINEL_ROLE_V*_<캐릭터>_*`, `SENTINEL_REL_V*_<캐릭터>_private`, `SENTINEL_SECRET_V*_<캐릭터>` | roles.* | 해당 캐릭터를 맡은 본인에게만 (REL `_public` 은 모두에게) |
| `SENTINEL_CULPRITBRIEF_V*` | 범인 role.culpritBrief | 범인 본인에게만 |
| `SENTINEL_PU_V*_<캐릭터>_*` | privateUpdates 본문 | 해당 본인, 해당 `visibleFromRound` 시작 이후 |
| `SENTINEL_EVTEXT_*`, `SENTINEL_EVCHAT_*`, `SENTINEL_EVREC_*`, `SENTINEL_EVIMGCAP_*`, `SENTINEL_EVTRANSCRIPT_*` | evidence[].content | 그 증거를 조사해 개인 증거함에 넣었거나 공용 증거함에 공개된 뒤. 장소를 고르기 전·남의 증거함·미조사 장소에는 절대 없음 |
| `SENTINEL_MOTIVE_V*`, `SENTINEL_TRUTH_*`, `SENTINEL_TIMELINE_*`, `SENTINEL_KEYEXPL_*`, `SENTINEL_ENDING_V*_<캐릭터>` | solution | 방 FINISHED(결과 전체 공개) 이후만. 그 전에는 어떤 응답에도 없음 |
| `SENTINEL_IMG_*` (PNG tEXt 청크) | assets/private/*.png 의 파일 바이트 | 접근 조건을 만족한 참가자에게 이미지 라우트로만 (계약 §3.5) |
| `PUBLICMARK_*` | scenario.json 의 공개 필드, public/*.png 바이트 | 게임 중 공개 응답에 있어야 함 |

## 누출되면 안 되는 ID·경로·키 (모든 응답·로그·오류 메시지)
- 증거 ID: `ev-smoking-gun`, `ev-culprit-hint-report`, 그 외 `ev-*` (응답에는 불투명 ref 만).
- 파일 경로: `private/decisive-photo.png`, `private/plain-photo.png`, `private/truth.png`, `private/ending-*.png`, `private/loc-*-detail.png`, `private/pu-hidden-twist.png` (public/ 경로도 직접 노출 금지; 이미지 URL 은 kind/key 형식).
- 태그·내부 필드명: `pointsTo`, `kind` 값(`decisive` `connective` `alibi` `red_herring` `macguffin` `narrative` 을 증거 분류로), `mandatory`, `mandatoryRevealBy`, `availableRounds`.
- 개인 정보 ID: `pu-hidden-twist`, `pu-final-push`, `pu-bravo-extra` (응답에서는 불투명 ID).
- 범인 ID(`charlie`/`echo`/`foxtrot`)는 캐릭터 ID 로 공개되지만 "범인임"을 나타내는 필드·정렬·순서는 FINISHED 전에 없어야 한다.

## 이미지 필드 11종 위치
victimPortrait `public/victim.png` · briefingImage `public/briefing.png` · siteMap `public/sitemap.png` · Location.image `public/loc-*.png` · Location.detailImage `private/loc-atrium-detail.png`, `private/loc-lab-detail.png` · Round.image(r-brief) `public/round-brief.png` · PrivateUpdate.image `private/pu-hidden-twist.png` · Solution.truthImage `private/truth.png` · Solution.endingImages `alpha`,`bravo` · imageAlt(scenario.json·variants/*.json) · ImageContent.transcript(`ev-smoking-gun`). 이미지는 24×24 단색 합성 PNG 이다.
