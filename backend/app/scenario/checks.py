"""참조 무결성·규칙 검증.

- check_scenario : 공통 정의(scenario.json)만 검사
- check_resolved : **병합이 끝난 ResolvedVariant** 를 대상으로 모든 교차 검증 수행

이 검증은 '구조적 오류'를 찾는 도구다. 범인이 증거로 풀리는지, 알리바이가 맞는지 같은
서사의 논리적 완성도는 보장하지 않는다.
"""
from typing import Sequence

from .answers import normalize
from .issues import Issue, error, warning
from .lint import info
from .models import (
    Area,
    InvestigationMode,
    SUPPORTED_PLAYER_COUNTS,
    ResolvedVariant,
    Round,
    RoundType,
    AdvanceMode,
    Scenario,
)
from .queries import final_discussion_index, round_index, vote_index


def _dups(ids: Sequence[str]) -> list[str]:
    seen, out = set(), []
    for i in ids:
        if i in seen and i not in out:
            out.append(i)
        seen.add(i)
    return out


def check_rounds(rounds: Sequence[Round], location_ids: set[str], prefix: str) -> list[Issue]:
    issues: list[Issue] = []
    for d in _dups([r.id for r in rounds]):
        issues.append(error("DUP_ROUND_ID", f"{prefix}:rounds", f"라운드 ID `{d}`가 중복됩니다."))
    votes = [i for i, r in enumerate(rounds) if r.type == RoundType.vote]
    if len(votes) != 1:
        issues.append(error("ROUND_VOTE_COUNT", f"{prefix}:rounds", f"`vote` 라운드는 정확히 1개여야 합니다 (현재 {len(votes)}개)."))
    elif votes[0] != len(rounds) - 1:
        issues.append(error("ROUND_VOTE_NOT_LAST", f"{prefix}:rounds", "`vote` 라운드는 마지막이어야 합니다."))
    for i, r in enumerate(rounds):
        p = f"{prefix}:rounds[{i}]({r.id})"
        if r.type == RoundType.investigation:
            if r.investigation is None:
                issues.append(error("ROUND_INVESTIGATION_REQUIRED", p, "investigation 라운드에는 `investigation` 설정이 필요합니다."))
            else:
                for loc in r.investigation.locations:
                    if loc not in location_ids:
                        issues.append(error("ROUND_LOCATION_UNKNOWN", p, f"조사 장소 `{loc}`가 locations 에 없습니다."))
                for d in _dups(r.investigation.locations):
                    issues.append(error("ROUND_LOCATION_DUPLICATE", p, f"조사 장소 `{d}`가 중복됩니다."))
        elif r.investigation is not None:
            issues.append(error("ROUND_INVESTIGATION_FORBIDDEN", p, "investigation 유형이 아닌 라운드에는 `investigation`을 쓸 수 없습니다."))
        if r.type == RoundType.vote and r.advance.mode != AdvanceMode.timer:
            issues.append(error("ROUND_VOTE_ADVANCE", p, "`vote` 라운드의 advance.mode 는 `timer`여야 합니다."))
    return issues


def check_scenario(sc: Scenario) -> list[Issue]:
    issues: list[Issue] = []
    for d in _dups([c.id for c in sc.characters]):
        issues.append(error("DUP_CHARACTER_ID", "scenario.json:characters", f"캐릭터 ID `{d}`가 중복됩니다."))
    for d in _dups([loc.id for loc in sc.locations]):
        issues.append(error("DUP_LOCATION_ID", "scenario.json:locations", f"장소 ID `{d}`가 중복됩니다."))
    if sc.estimatedMinutes.max < sc.estimatedMinutes.min:
        issues.append(error("MINUTES_RANGE", "scenario.json:estimatedMinutes", "max 가 min 보다 작습니다."))
    sp = sc.supportedPlayers
    if len(set(sp)) != len(sp) or any(n not in SUPPORTED_PLAYER_COUNTS for n in sp):
        issues.append(error("SUPPORTED_PLAYERS_INVALID", "scenario.json:supportedPlayers", "4·5·6 중 중복 없이 골라야 합니다."))
    issues += check_rounds(sc.rounds, {loc.id for loc in sc.locations}, "scenario.json")
    return issues


def _overlap(a: Area, b: Area) -> float:
    """겹치는 넓이가 작은 쪽에서 차지하는 비율."""
    w = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    h = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    return (w * h) / min(a.w * a.h, b.w * b.h) if w > 0 and h > 0 else 0.0


HOTSPOT_MIN_SIDE = 0.12  # 폭 375px 화면에서 약 45px


def check_hotspots(rv: ResolvedVariant, prefix: str) -> list[Issue]:
    """평면도·오브젝트 수사(`hotspot`) 설정. 좌표·ID 는 방식과 무관하게 검사한다."""
    issues: list[Issue] = []
    by_id = {loc.id: loc for loc in rv.locations}

    def check_area(a: Area, path: str) -> None:
        if a.x + a.w > 1 + 1e-9 or a.y + a.h > 1 + 1e-9:
            issues.append(error("AREA_OUT_OF_BOUNDS", path, "영역이 그림 밖으로 나갑니다 (x+w, y+h 는 1 이하)."))

    for loc in rv.locations:
        p = f"scenario.json:locations({loc.id})"
        if loc.mapArea:
            check_area(loc.mapArea, f"{p}.mapArea")
        for d in _dups([h.id for h in loc.hotspots]):
            issues.append(error("DUP_HOTSPOT_ID", f"{p}.hotspots", f"오브젝트 ID `{d}`가 중복됩니다."))
        for h in loc.hotspots:
            check_area(h, f"{p}.hotspots({h.id})")

    rounds = [r for r in rv.rounds if r.type == RoundType.investigation and r.investigation
              and r.investigation.mode == InvestigationMode.hotspot]
    if rounds and not rv.siteMap:
        issues.append(error("HOTSPOT_NO_SITEMAP", "scenario.json:siteMap", "`hotspot` 방식에는 평면도(siteMap)가 필요합니다."))
    used: dict[str, int] = {}  # 장소 → 이 장소를 쓰는 라운드의 가장 큰 objectsPerLocation
    for r in rounds:
        inv = r.investigation
        if inv.charges > len(set(inv.locations)):
            issues.append(warning("LOCATION_CHARGES_EXCEED_LOCATIONS", f"{prefix}:rounds({r.id})", f"charges({inv.charges})가 이 라운드의 장소 수({len(set(inv.locations))})보다 많습니다. 장소 수까지만 쓸 수 있습니다."))
        for lid in inv.locations:
            used[lid] = max(used.get(lid, 0), inv.objectsPerLocation or 0)
    for lid, per in used.items():
        loc = by_id.get(lid)
        if loc is None:
            continue
        p = f"scenario.json:locations({lid})"
        if loc.mapArea is None:
            issues.append(error("HOTSPOT_NO_MAP_AREA", p, "`hotspot` 방식 장소에는 평면도 영역(mapArea)이 필요합니다."))
        if not loc.detailImage:
            issues.append(error("HOTSPOT_NO_DETAIL_IMAGE", p, "`hotspot` 방식 장소에는 상세 그림(detailImage)이 필요합니다."))
        if not loc.hotspots:
            issues.append(error("HOTSPOT_NO_OBJECTS", p, "`hotspot` 방식 장소에는 오브젝트(hotspots)가 필요합니다."))
            continue
        if len(loc.hotspots) <= per:
            issues.append(warning("HOTSPOT_FEW_OBJECTS", p, f"오브젝트가 {len(loc.hotspots)}개인데 {per}개까지 조사할 수 있어 고를 것이 없습니다. 5~7개를 권장합니다."))
        for i, a in enumerate(loc.hotspots):
            if a.w < HOTSPOT_MIN_SIDE or a.h < HOTSPOT_MIN_SIDE:
                issues.append(warning("HOTSPOT_SMALL", f"{p}.hotspots({a.id})", f"영역이 작습니다 (한 변 {HOTSPOT_MIN_SIDE} 이상 권장). 폰에서 누르기 어려울 수 있습니다."))
            for b in loc.hotspots[i + 1:]:
                if _overlap(a, b) > 0.3:
                    issues.append(warning("HOTSPOT_OVERLAP", f"{p}.hotspots", f"`{a.id}`와 `{b.id}` 영역이 크게 겹칩니다."))
    areas = [(lid, by_id[lid].mapArea) for lid in used if lid in by_id and by_id[lid].mapArea]
    for i, (aid, a) in enumerate(areas):
        for bid, b in areas[i + 1:]:
            if _overlap(a, b) > 0.3:
                issues.append(warning("HOTSPOT_OVERLAP", "scenario.json:locations", f"평면도에서 `{aid}`와 `{bid}` 영역이 크게 겹칩니다."))

    hotspot_rounds = {r.id for r in rounds}
    for e in rv.evidence:
        p = f"{prefix}:evidence({e.id})"
        loc = by_id.get(e.locationId)
        if e.hotspotId is not None:
            if loc is not None and e.hotspotId not in {h.id for h in loc.hotspots}:
                issues.append(error("EVIDENCE_HOTSPOT_UNKNOWN", p, f"오브젝트 `{e.hotspotId}`가 장소 `{e.locationId}`의 hotspots 에 없습니다."))
        elif hotspot_rounds.intersection(e.availableRounds):
            issues.append(error("EVIDENCE_HOTSPOT_MISSING", p, "`hotspot` 라운드에서 얻는 증거에는 hotspotId 가 필요합니다."))
    return issues


def check_puzzles(rv: ResolvedVariant, prefix: str) -> list[Issue]:
    """퍼즐형 증거. 메시지에 정답·문제 본문을 넣지 않는다."""
    if not rv.puzzles:
        return []
    issues: list[Issue] = []
    locations = {loc.id: loc for loc in rv.locations}
    evidence = {e.id: e for e in rv.evidence}
    rounds = {r.id: (i, r) for i, r in enumerate(rv.rounds)}

    def hotspot_round(rid: str) -> bool:
        r = rounds.get(rid, (0, None))[1]
        return bool(r and r.type == RoundType.investigation and r.investigation and r.investigation.mode == InvestigationMode.hotspot)

    for d in _dups([z.id for z in rv.puzzles]):
        issues.append(error("DUP_PUZZLE_ID", f"{prefix}:puzzles", f"퍼즐 ID `{d}`가 중복됩니다."))
    for d in _dups([f"{z.locationId}/{z.hotspotId}" for z in rv.puzzles]):
        issues.append(error("PUZZLE_HOTSPOT_TAKEN", f"{prefix}:puzzles", f"오브젝트 `{d}`에 퍼즐이 두 개 이상입니다."))
    for d in _dups([e for z in rv.puzzles for e in set(z.rewards)]):
        issues.append(error("PUZZLE_REWARD_SHARED", f"{prefix}:puzzles", f"증거 `{d}`가 두 퍼즐의 보상입니다."))
    if len(rv.puzzles) > 3:
        issues.append(warning("PUZZLE_TOO_MANY", f"{prefix}:puzzles", f"퍼즐이 {len(rv.puzzles)}개입니다. 에피소드당 2~3개를 권장합니다."))

    key_ids = {k.evidenceId for k in rv.solution.keyEvidence}
    for z in rv.puzzles:
        p = f"{prefix}:puzzles({z.id})"
        loc = locations.get(z.locationId)
        if loc is None:
            issues.append(error("PUZZLE_LOCATION_UNKNOWN", p, f"장소 `{z.locationId}`가 locations 에 없습니다."))
        elif z.hotspotId not in {h.id for h in loc.hotspots}:
            issues.append(error("PUZZLE_HOTSPOT_UNKNOWN", p, f"오브젝트 `{z.hotspotId}`가 장소 `{z.locationId}`의 hotspots 에 없습니다."))
        for field in ("discoverRounds", "solveRounds", "rewards"):
            for d in _dups(getattr(z, field)):
                issues.append(error("PUZZLE_DUPLICATE_ITEM", f"{p}.{field}", f"`{d}`가 중복됩니다."))
        for rid in z.discoverRounds:
            if not hotspot_round(rid) or z.locationId not in rounds[rid][1].investigation.locations:
                issues.append(error("PUZZLE_ROUND_INVALID", f"{p}.discoverRounds", f"`{rid}`는 이 장소를 조사하는 `hotspot` 수사 라운드가 아닙니다."))
        for rid in z.solveRounds:
            if not hotspot_round(rid):
                issues.append(error("PUZZLE_ROUND_INVALID", f"{p}.solveRounds", f"`{rid}`는 `hotspot` 수사 라운드가 아닙니다."))
        found = [rounds[r][0] for r in z.discoverRounds if r in rounds]
        solve = [rounds[r][0] for r in (z.solveRounds or z.discoverRounds) if r in rounds]
        if found and solve and max(solve) < min(found) and z.discussionAccess != "solve":
            issues.append(error("PUZZLE_NEVER_SOLVABLE", p, "발견한 뒤에 정답을 낼 수 있는 라운드가 없습니다."))
        for eid in z.rewards:
            e = evidence.get(eid)
            if e is None:
                issues.append(error("PUZZLE_REWARD_UNKNOWN", f"{p}.rewards", f"증거 `{eid}`가 이 Variant 에 없습니다."))
                continue
            if (e.locationId, e.hotspotId) != (z.locationId, z.hotspotId):
                issues.append(error("PUZZLE_REWARD_MISPLACED", f"{p}.rewards", f"보상 증거 `{eid}`의 locationId·hotspotId 가 퍼즐과 다릅니다."))
            if set(e.availableRounds) != set(z.discoverRounds):
                issues.append(error("PUZZLE_REWARD_ROUNDS", f"{p}.rewards", f"보상 증거 `{eid}`의 availableRounds 가 discoverRounds 와 다릅니다."))
            if eid in key_ids and not e.mandatory:
                issues.append(warning("PUZZLE_HIDES_KEY_EVIDENCE", f"{p}.rewards", f"핵심 증거 `{eid}`가 퍼즐 뒤에만 있습니다. 못 풀어도 범인을 추리할 다른 경로가 있는지 확인하세요."))
        # 해제 전 기록은 이전 조사부터 열려 있던 자료 한 건으로 제한한다.
        if z.previewEvidenceId is not None:
            preview = evidence.get(z.previewEvidenceId)
            if (preview is None or not found
                    or (preview.locationId, preview.hotspotId) != (z.locationId, z.hotspotId)
                    or any(preview.id in other.rewards for other in rv.puzzles)
                    or not set(z.discoverRounds).issubset(preview.availableRounds)
                    or not any(hotspot_round(r) and rounds[r][0] < min(found)
                               for r in preview.availableRounds)):
                issues.append(error("PUZZLE_PREVIEW_INVALID", f"{p}.previewEvidenceId",
                                    "같은 물건의 비보상 증거로, 퍼즐 발견 전 조사와 모든 발견 라운드에서 얻을 수 있어야 합니다."))
        for e in rv.evidence:
            if ((e.locationId, e.hotspotId) == (z.locationId, z.hotspotId)
                    and e.id not in z.rewards and e.id != z.previewEvidenceId):
                issues.append(error("PUZZLE_OBJECT_HAS_PLAIN_EVIDENCE", p, f"퍼즐 오브젝트의 증거 `{e.id}`가 보상 목록에 없습니다. 퍼즐 오브젝트에는 보상 증거만 둘 수 있습니다."))
        answers = [normalize(a, z.ignoreSpaces) for a in z.answers]
        if any(not a for a in answers):
            issues.append(error("PUZZLE_ANSWER_INVALID", f"{p}.answers", "빈 정답이 있습니다."))
            continue
        if z.input.type == "digits" and any(not (a.isascii() and a.isdigit()) for a in answers):
            issues.append(error("PUZZLE_ANSWER_INVALID", f"{p}.answers", "`digits` 정답은 숫자만 쓸 수 있습니다."))
        if z.input.length is not None and any(len(a) != z.input.length for a in answers):
            issues.append(error("PUZZLE_ANSWER_INVALID", f"{p}.answers", "정답 길이가 input.length 와 다릅니다."))
        if z.input.type == "digits" and any(len(a) < 4 for a in answers):
            issues.append(warning("PUZZLE_SHORT_ANSWER", f"{p}.answers", "네 자리 미만의 숫자는 무작위로 맞힐 수 있습니다."))
        shown = [z.title, *z.prompt, *z.hints, *([loc.description] if loc else [])]
        text = normalize(" ".join(shown), z.ignoreSpaces)
        if any(len(a) >= 2 and a in text for a in answers):
            issues.append(warning("PUZZLE_ANSWER_IN_TEXT", p, "정답이 문제 글·힌트·장소 설명에 그대로 있습니다."))
    return issues


def check_resolved(rv: ResolvedVariant, prefix: str, *, check_round_rules: bool) -> list[Issue]:
    """병합 결과의 모든 교차 참조를 검사한다. prefix 예: `variants/5.json`."""
    issues: list[Issue] = []
    cast = set(rv.cast)
    round_ids = {r.id for r in rv.rounds}
    location_ids = {loc.id for loc in rv.locations}
    rounds_by_id = {r.id: r for r in rv.rounds}

    if check_round_rules:  # roundPatches 때문에 달라졌을 수 있는 경우에만 다시 검사
        issues += check_rounds(rv.rounds, location_ids, prefix)

    # ── 범인 ──
    culprits = [c.id for c in rv.characters if c.role.isCulprit]
    if len(culprits) != 1:
        issues.append(error("CULPRIT_COUNT", f"{prefix}:roles", f"`isCulprit: true`는 정확히 1명이어야 합니다 (현재 {len(culprits)}명)."))
    sol = rv.solution
    if sol.culpritId not in cast:
        issues.append(error("SOLUTION_CULPRIT_UNKNOWN", f"{prefix}:solution.culpritId", "solution.culpritId 가 출연자 중에 없습니다."))
    elif len(culprits) == 1 and culprits[0] != sol.culpritId:
        issues.append(error("CULPRIT_MISMATCH", f"{prefix}:solution.culpritId", "역할의 범인(isCulprit)과 solution.culpritId 가 다릅니다."))
    for c in rv.characters:
        has_brief = bool(c.role.culpritBrief and c.role.culpritBrief.strip())
        if c.role.isCulprit and not has_brief:
            issues.append(error("CULPRIT_BRIEF_MISSING", f"{prefix}:roles.{c.id}.culpritBrief", "범인 역할에는 culpritBrief 가 필요합니다."))
        if not c.role.isCulprit and c.role.culpritBrief is not None:
            issues.append(error("CULPRIT_BRIEF_FORBIDDEN", f"{prefix}:roles.{c.id}.culpritBrief", "범인이 아닌 역할에는 culpritBrief 를 쓸 수 없습니다."))

    # ── 관계 / privateUpdates ──
    vote_i = vote_index(rv.rounds)
    for c in rv.characters:
        base = f"{prefix}:roles.{c.id}"
        for i, rel in enumerate(c.role.relations):
            if rel.to not in cast:
                issues.append(error("RELATION_UNKNOWN_TARGET", f"{base}.relations[{i}]", f"관계 상대 `{rel.to}`가 출연자가 아닙니다."))
            elif rel.to == c.id:
                issues.append(error("RELATION_SELF", f"{base}.relations[{i}]", "자기 자신과의 관계는 쓸 수 없습니다."))
        for i, t in enumerate(c.role.timeline):
            p = f"{base}.timeline[{i}].met"
            for other in t.met:
                if other == c.id:
                    issues.append(error("TIMELINE_MET_SELF", p, "만난 인물에 자기 자신을 쓸 수 없습니다."))
                elif other not in cast:
                    issues.append(error("TIMELINE_MET_UNKNOWN", p, f"만난 인물 `{other}`가 출연자가 아닙니다."))
            for d in _dups(t.met):
                issues.append(error("TIMELINE_MET_DUPLICATE", p, f"`{d}`가 중복됩니다."))
        for d in _dups([u.id for u in c.role.privateUpdates]):
            issues.append(error("PRIVATE_UPDATE_DUP_ID", f"{base}.privateUpdates", f"privateUpdates id `{d}`가 중복됩니다."))
        for i, u in enumerate(c.role.privateUpdates):
            ri = round_index(rv.rounds, u.visibleFromRound)
            if ri is None:
                issues.append(error("PRIVATE_UPDATE_UNKNOWN_ROUND", f"{base}.privateUpdates[{i}]", f"라운드 `{u.visibleFromRound}`가 없습니다."))
            elif vote_i is not None and ri >= vote_i:
                issues.append(error("PRIVATE_UPDATE_AFTER_VOTE", f"{base}.privateUpdates[{i}]", "투표 라운드 이후에는 공개할 수 없습니다. 투표 이전 라운드를 지정하세요."))

    # ── 엔딩 ──
    for cid in rv.cast:
        if cid not in sol.endings:
            issues.append(error("ENDING_MISSING", f"{prefix}:solution.endings", f"출연자 `{cid}`의 엔딩이 없습니다."))
    for cid in sol.endings:
        if cid not in cast:
            issues.append(error("ENDING_UNKNOWN_CHARACTER", f"{prefix}:solution.endings.{cid}", f"출연자가 아닌 `{cid}`의 엔딩이 있습니다."))

    # ── 엔딩 이미지 (키는 cast 안) ──
    for cid in sol.endingImages:
        if cid not in cast:
            issues.append(error("ENDING_IMAGE_UNKNOWN_CHARACTER", f"{prefix}:solution.endingImages.{cid}", f"출연자가 아닌 `{cid}`의 엔딩 이미지가 있습니다."))

    # ── 사건 기록 (공개 정보) ──
    for d in _dups([x.id for x in rv.caseRecords]):
        issues.append(error("DUP_CASE_RECORD_ID", f"{prefix}:caseRecords", f"caseRecords id `{d}`가 중복됩니다 (공통 + Variant)."))
    for x in rv.caseRecords:
        if x.visibleFromRound is not None and x.visibleFromRound not in round_ids:
            issues.append(error("CASE_RECORD_UNKNOWN_ROUND", f"{prefix}:caseRecords({x.id})", f"라운드 `{x.visibleFromRound}`가 없습니다."))

    # ── 종료 후 공개: 증거 해설 · 인물 해설 ──
    known = {e.id for e in rv.evidence}
    for eid, note in sol.evidenceNotes.items():
        p = f"{prefix}:solution.evidenceNotes.{eid}"
        if eid not in known:
            issues.append(error("EVIDENCE_NOTE_UNKNOWN", p, f"증거 `{eid}`가 이 Variant 에 없습니다."))
        for link in note.links:
            if link not in known or link == eid:
                issues.append(error("EVIDENCE_NOTE_BAD_LINK", f"{p}.links", f"`{link}`는 연결할 수 없습니다 (이 Variant 의 다른 증거 ID 여야 합니다)."))
        for d in _dups(note.links):
            issues.append(error("EVIDENCE_NOTE_DUP_LINK", f"{p}.links", f"`{d}`가 중복됩니다."))
    if sol.characterReveals:
        for cid in rv.cast:
            if cid not in sol.characterReveals:
                issues.append(error("CHARACTER_REVEAL_MISSING", f"{prefix}:solution.characterReveals", f"출연자 `{cid}`의 공개 해설이 없습니다. 쓸 거면 전원분이 필요합니다."))
        for cid in sol.characterReveals:
            if cid not in cast:
                issues.append(error("CHARACTER_REVEAL_UNKNOWN_CHARACTER", f"{prefix}:solution.characterReveals.{cid}", f"출연자가 아닌 `{cid}`의 해설이 있습니다."))

    # ── location 모드 조사 라운드 (mode 가 없는 기존 시나리오는 이 검사를 건너뛴다) ──
    for r in rv.rounds:
        inv = r.investigation
        if r.type != RoundType.investigation or inv is None or inv.mode != InvestigationMode.location:
            continue
        p = f"{prefix}:rounds({r.id})"
        if inv.charges > len(set(inv.locations)):
            issues.append(warning("LOCATION_CHARGES_EXCEED_LOCATIONS", p, f"location 모드 charges({inv.charges})가 이 라운드의 장소 수({len(set(inv.locations))})보다 많습니다. 장소 수까지만 쓸 수 있습니다."))
        have = {e.locationId for e in rv.evidence if r.id in e.availableRounds}
        for loc in inv.locations:
            if loc not in have:
                issues.append(warning("LOCATION_NO_EVIDENCE", f"{p}.locations", f"장소 `{loc}`에는 이 라운드에 얻을 수 있는 증거가 없습니다. 고른 플레이어는 횟수만 쓰게 됩니다."))

    issues += check_hotspots(rv, prefix)
    issues += check_puzzles(rv, prefix)

    # ── 증거 ──
    for d in _dups([e.id for e in rv.evidence]):
        issues.append(error("DUP_EVIDENCE_ID", f"{prefix}:evidence", f"증거 ID `{d}`가 중복됩니다."))
    evidence_ids = {e.id for e in rv.evidence}
    for d in _dups([k.evidenceId for k in sol.keyEvidence]):
        issues.append(error("DUP_KEY_EVIDENCE", f"{prefix}:solution.keyEvidence", f"keyEvidence 에 증거 `{d}`가 중복됩니다."))
    for e in rv.evidence:
        for d in _dups(e.availableRounds):
            issues.append(error("DUP_AVAILABLE_ROUND", f"{prefix}:evidence({e.id})", f"availableRounds 에 `{d}`가 중복됩니다."))
    for c in rv.characters:
        for d in _dups([r.to for r in c.role.relations]):
            issues.append(error("DUP_RELATION_TARGET", f"{prefix}:roles.{c.id}.relations", f"같은 상대 `{d}`에 대한 관계가 중복됩니다."))
    for i, k in enumerate(sol.keyEvidence):
        if k.evidenceId not in evidence_ids:
            issues.append(error("KEY_EVIDENCE_UNKNOWN", f"{prefix}:solution.keyEvidence[{i}]", f"증거 `{k.evidenceId}`가 이 Variant 에 없습니다."))

    final_i = final_discussion_index(rv.rounds)
    for e in rv.evidence:
        p = f"{prefix}:evidence({e.id})"
        if e.locationId not in location_ids:
            issues.append(error("EVIDENCE_LOCATION_UNKNOWN", p, f"장소 `{e.locationId}`가 locations 에 없습니다."))
        avail_idx: list[int] = []
        for rid in e.availableRounds:
            r = rounds_by_id.get(rid)
            if r is None:
                issues.append(error("EVIDENCE_ROUND_UNKNOWN", p, f"availableRounds 의 라운드 `{rid}`가 없습니다."))
                continue
            avail_idx.append(round_index(rv.rounds, rid))  # type: ignore[arg-type]
            if r.type != RoundType.investigation or r.investigation is None:
                issues.append(error("EVIDENCE_ROUND_NOT_INVESTIGATION", p, f"라운드 `{rid}`는 investigation 라운드가 아닙니다."))
            elif e.locationId in location_ids and e.locationId not in r.investigation.locations:
                issues.append(error("EVIDENCE_LOCATION_NOT_IN_ROUND", p, f"라운드 `{rid}`의 조사 장소에 `{e.locationId}`가 없어 이 증거를 열 수 없습니다."))
        if e.mandatory:
            if e.mandatoryRevealBy is None:
                issues.append(error("MANDATORY_REVEAL_MISSING", p, "mandatory 증거에는 mandatoryRevealBy 가 필요합니다."))
            else:
                bi = round_index(rv.rounds, e.mandatoryRevealBy)
                if bi is None:
                    issues.append(error("MANDATORY_REVEAL_UNKNOWN_ROUND", p, f"mandatoryRevealBy 라운드 `{e.mandatoryRevealBy}`가 없습니다."))
                else:
                    if final_i is not None and bi > final_i:
                        issues.append(error("MANDATORY_REVEAL_AFTER_FINAL_DISCUSSION", p, "필수 증거의 공개 기한이 최종 토론 라운드를 지났습니다."))
                    if avail_idx and bi < min(avail_idx):
                        issues.append(error("MANDATORY_REVEAL_BEFORE_AVAILABLE", p, "공개 기한이 이 증거를 처음 조사할 수 있는 라운드보다 앞입니다."))
        elif e.mandatoryRevealBy is not None:
            issues.append(error("MANDATORY_REVEAL_UNEXPECTED", p, "mandatory 가 아닌 증거에는 mandatoryRevealBy 를 쓸 수 없습니다."))
        if e.type == "image" and not (e.content.transcript and e.content.transcript.strip()):
            issues.append(info("IMAGE_NO_TRANSCRIPT", p, "이미지 증거에 transcript(판독 텍스트)가 없습니다. 이미지를 못 보는 참가자를 위해 권장합니다."))
        for t in e.tags.pointsTo:
            if t not in cast:
                issues.append(error("TAG_UNKNOWN_CHARACTER", p, f"tags.pointsTo 의 `{t}`가 출연자가 아닙니다."))

    return issues
