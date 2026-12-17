"""라운드·증거·개인 정보 공개 조건 계산. 순수 함수.

서버의 뷰 계층(Phase 2)은 '무엇을 보여도 되는가'를 이 함수들로만 판단한다.
"""
from typing import Iterable

from ..scenario.models import Evidence, PrivateUpdate, ResolvedVariant, Role, Round, RoundType
from ..scenario.queries import round_index


def investigation_round(rv: ResolvedVariant, round_id: str) -> Round | None:
    for r in rv.rounds:
        if r.id == round_id and r.type == RoundType.investigation:
            return r
    return None


def locations_in_round(rv: ResolvedVariant, round_id: str) -> list[str]:
    r = investigation_round(rv, round_id)
    return list(r.investigation.locations) if r and r.investigation else []


def charges_in_round(rv: ResolvedVariant, round_id: str) -> int:
    r = investigation_round(rv, round_id)
    return r.investigation.charges if r and r.investigation else 0


def evidence_available(rv: ResolvedVariant, round_id: str, location_id: str | None = None) -> list[Evidence]:
    """해당 조사 라운드에서 (선택적으로 해당 장소에서) 열어볼 수 있는 증거. 조건에 맞지 않는 증거는 포함하지 않는다."""
    r = investigation_round(rv, round_id)
    if r is None or r.investigation is None:
        return []
    out = []
    for e in rv.evidence:
        if round_id not in e.availableRounds:
            continue
        if e.locationId not in r.investigation.locations:
            continue
        if location_id is not None and e.locationId != location_id:
            continue
        out.append(e)
    return out


def mandatory_due(rv: ResolvedVariant, leaving_index: int, already_shared: Iterable[str]) -> list[str]:
    """라운드 `leaving_index` 가 **끝나는 시점**에 자동 공개해야 하는 필수 증거 ID.

    공개 기한 라운드가 방금 끝났거나 이미 지난 필수 증거 중 아직 공용 증거함에 없는 것을 모두 돌려준다
    (이전 전환을 놓쳤더라도 다음 전환에서 반드시 따라잡는다).
    """
    shared = set(already_shared)
    due = []
    for e in rv.evidence:
        if not e.mandatory or e.id in shared or e.mandatoryRevealBy is None:
            continue
        bi = round_index(rv.rounds, e.mandatoryRevealBy)
        if bi is not None and bi <= leaving_index:
            due.append(e.id)
    return due


def visible_private_updates(role: Role, rv: ResolvedVariant, current_round_index: int) -> list[PrivateUpdate]:
    """현재 라운드 인덱스 이상으로 열린 개인 정보. 이미 열린 것은 재접속해도 계속 포함된다.

    조건이 충족되지 않은 항목은 결과에 **아예 포함되지 않는다** (제목 포함).
    """
    out = []
    for u in role.privateUpdates:
        ri = round_index(rv.rounds, u.visibleFromRound)
        if ri is not None and current_round_index >= ri:
            out.append(u)
    return out
