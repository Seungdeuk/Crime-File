"""공통 정의(Scenario) + Variant 를 병합해 ResolvedVariant 를 만든다.

병합 규칙
1. 출연자(cast) 순서대로 공통 캐릭터 풀에서 공개 정보를 가져온다.
2. characterPatches 에 적힌 필드만 덮어쓴다 (id 는 불가).
3. roundPatches 에 적힌 필드만 덮어쓴다 (durationSec, mcText, advance.mode,
   investigation.charges, investigation.locations 만 가능).
4. 비공개 역할(roles)·증거·정답은 Variant 에 있는 것만 사용한다 (공통 정의에서 가져오지 않음).
5. victim 과 이미지 필드(victimPortrait/briefingImage/siteMap)는 공통 정의 값을 쓰고, imageAlt 는 공통 → Variant 순으로 병합한다(같은 키는 Variant 우선).
출연자 제외는 항상 cast 에 명시된 것만 인정한다. 무작위 제외 같은 동작은 없다.
"""
import hashlib
import json

from pydantic import ValidationError

from .issues import Issue, error
from .models import (
    ResolvedCharacter,
    ResolvedVariant,
    Round,
    RoundType,
    Scenario,
    Variant,
)


def _loc(loc: tuple) -> str:
    out = ""
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out


def validation_issues(exc: ValidationError, prefix: str) -> list[Issue]:
    """Pydantic 오류를 Issue 로 바꾼다. 입력 값(시나리오 본문)은 메시지에 넣지 않는다."""
    issues = []
    for e in exc.errors():
        loc = tuple(e["loc"])
        # 알 수 없는 키/잘못된 키 이름은 본문 일부일 수 있으므로 가린다
        if e["type"] == "extra_forbidden" and loc:
            loc = loc[:-1] + ("<알 수 없는 키>",)
        elif loc and loc[-1] == "[key]" and len(loc) >= 2:
            loc = loc[:-2] + ("<잘못된 키>",)
        where = _loc(loc)
        path = f"{prefix}:{where}" if where else prefix
        issues.append(error("SCHEMA", path, e["msg"]))
    return issues


HASH_PREFIX = "h2:"


def compute_hash(rv: ResolvedVariant) -> str:
    """병합 결과의 내용 해시 (DESIGN §21.3).

    - 기본값과 같은 필드는 해시에서 뺀다(`exclude_defaults`). 새 선택 필드를 기본값과 함께 추가하거나
      기본값을 명시해도 기존 시나리오의 해시는 바뀌지 않는다.
    - 규칙: **기존 필드의 기본값은 절대 바꾸지 않는다** (바꾸면 해시가 변경을 못 잡는다. 필요하면 새 필드를 추가).
      tests/test_schema_hash.py 의 기본값 스냅숏 테스트가 이를 고정한다.
    - 이미지 파일의 바이트는 포함하지 않는다(경로·대체 텍스트만).
    - 접두사 `h2:` 로 구 방식(64자 hex)과 구분한다.
    """
    data = rv.model_dump(mode="json", by_alias=True, exclude={"hash"}, exclude_defaults=True)
    canon = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return HASH_PREFIX + hashlib.sha256(canon.encode("utf-8")).hexdigest()


def resolve_variant(scenario: Scenario, variant: Variant, prefix: str) -> tuple[ResolvedVariant | None, list[Issue]]:
    issues: list[Issue] = []
    pool = {c.id: c for c in scenario.characters}
    rounds_by_id = {r.id: r for r in scenario.rounds}

    # ── cast ──
    if len(variant.cast) != variant.players:
        issues.append(error("CAST_COUNT_MISMATCH", f"{prefix}:cast", f"출연자 수({len(variant.cast)})가 players({variant.players})와 다릅니다."))
    seen: set[str] = set()
    for i, cid in enumerate(variant.cast):
        if cid in seen:
            issues.append(error("CAST_DUPLICATE", f"{prefix}:cast[{i}]", f"출연자 ID `{cid}`가 중복됩니다."))
        seen.add(cid)
        if cid not in pool:
            issues.append(error("CAST_UNKNOWN_CHARACTER", f"{prefix}:cast[{i}]", f"공통 캐릭터 풀에 `{cid}`가 없습니다."))

    # ── roles 와 cast 일치 ──
    for cid in variant.cast:
        if cid not in variant.roles:
            issues.append(error("ROLE_MISSING", f"{prefix}:roles", f"출연자 `{cid}`의 역할이 없습니다."))
    for cid in variant.roles:
        if cid not in variant.cast:
            issues.append(error("ROLE_NOT_IN_CAST", f"{prefix}:roles.{cid}", f"출연자가 아닌 `{cid}`의 역할이 있습니다."))

    # ── 패치 대상 ──
    for cid in variant.characterPatches:
        if cid not in pool:
            issues.append(error("PATCH_UNKNOWN_CHARACTER", f"{prefix}:characterPatches.{cid}", f"공통 캐릭터 풀에 `{cid}`가 없습니다."))
        elif cid not in variant.cast:
            issues.append(error("PATCH_CHARACTER_NOT_IN_CAST", f"{prefix}:characterPatches.{cid}", f"`{cid}`는 이 Variant 의 출연자가 아닙니다."))
    for rid, rp in variant.roundPatches.items():
        base = rounds_by_id.get(rid)
        if base is None:
            issues.append(error("PATCH_UNKNOWN_ROUND", f"{prefix}:roundPatches.{rid}", f"라운드 `{rid}`가 없습니다."))
            continue
        if "investigation" in rp.model_fields_set:
            if rp.investigation is None:
                issues.append(error("PATCH_INVESTIGATION_NULL", f"{prefix}:roundPatches.{rid}.investigation", "investigation 패치는 null 일 수 없습니다."))
            elif base.type != RoundType.investigation:
                issues.append(error("PATCH_INVESTIGATION_ON_NON_INVESTIGATION", f"{prefix}:roundPatches.{rid}.investigation", f"`{rid}`는 investigation 라운드가 아닙니다."))
        if "advance" in rp.model_fields_set and rp.advance is None:
            issues.append(error("PATCH_ADVANCE_NULL", f"{prefix}:roundPatches.{rid}.advance", "advance 패치는 null 일 수 없습니다."))

    if issues:
        return None, issues

    # ── 라운드 병합 ──
    rounds: list[Round] = []
    for r in scenario.rounds:
        merged = r.model_dump(mode="json")
        rp = variant.roundPatches.get(r.id)
        if rp is not None:
            for key in rp.model_fields_set:
                value = rp.model_dump(mode="json", exclude_unset=True)[key]
                if key in ("advance", "investigation"):
                    merged[key] = {**(merged[key] or {}), **value}
                else:
                    merged[key] = value
        try:
            rounds.append(Round.model_validate(merged))
        except ValidationError as exc:
            issues.extend(validation_issues(exc, f"{prefix}:roundPatches.{r.id}"))
    if issues:
        return None, issues

    # ── 캐릭터 병합 (cast 순서) ──
    characters: list[ResolvedCharacter] = []
    for cid in variant.cast:
        base = pool[cid].model_dump()
        patch = variant.characterPatches.get(cid)
        if patch is not None:
            data = patch.model_dump(exclude_unset=True)
            for key, value in data.items():
                if value is None and key not in ("portrait", "victimTie"):
                    issues.append(error("PATCH_FIELD_NULL", f"{prefix}:characterPatches.{cid}.{key}", "null 로 덮어쓸 수 없는 필드입니다 (portrait·victimTie 만 null 가능)."))
            base.update(data)
        if not issues:
            characters.append(ResolvedCharacter(**base, role=variant.roles[cid]))
    if issues:
        return None, issues

    rv = ResolvedVariant(
        scenarioId=scenario.id,
        players=variant.players,
        options=scenario.options,
        locations=scenario.locations,
        rounds=rounds,
        characters=characters,
        evidence=variant.evidence,
        solution=variant.solution,
        victimPortrait=scenario.victimPortrait,
        briefingImage=scenario.briefingImage,
        siteMap=scenario.siteMap,
        imageAlt={**scenario.imageAlt, **variant.imageAlt},  # 공통 + Variant (Variant 우선)
        caseRecords=[*scenario.caseRecords, *variant.caseRecords],
        puzzles=variant.puzzles,
        victim=scenario.victim,
        hash="",
    )
    return rv.model_copy(update={"hash": compute_hash(rv)}), []
