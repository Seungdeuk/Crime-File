"""라운드 목록에 대한 작은 조회 함수들. 검증기와 엔진이 같은 정의를 쓰도록 한 곳에 둔다."""
from typing import Sequence

from .models import Round, RoundType


def round_index(rounds: Sequence[Round], round_id: str) -> int | None:
    for i, r in enumerate(rounds):
        if r.id == round_id:
            return i
    return None


def vote_index(rounds: Sequence[Round]) -> int | None:
    for i, r in enumerate(rounds):
        if r.type == RoundType.vote:
            return i
    return None


def final_discussion_index(rounds: Sequence[Round]) -> int | None:
    """투표 직전 마지막 `discussion` 라운드의 인덱스. 토론이 없으면 투표 바로 앞 라운드.

    필수 증거 자동 공개의 기한은 이 라운드를 넘을 수 없다.
    """
    v = vote_index(rounds)
    if v is None:
        return None
    for i in range(v - 1, -1, -1):
        if rounds[i].type == RoundType.discussion:
            return i
    return v - 1 if v > 0 else None
