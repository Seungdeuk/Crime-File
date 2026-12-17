"""역할 무작위 배정. 순수 함수 (DB·네트워크 없음)."""
import random
from typing import Sequence


def assign_roles(cast: Sequence[str], player_ids: Sequence[str], rng: random.Random | None = None) -> dict[str, str]:
    """player_id -> character_id. 서로 다른 역할을 무작위로 1명에 1개씩 배정한다.

    인원과 출연자 수가 다르면 ValueError. 출연자는 Variant 가 정한 목록만 쓰고 무작위로 빼지 않는다.
    범인은 Variant 에서 역할(isCulprit)로 이미 정해져 있으므로, 이 배정이 곧 '누가 범인인가'를 무작위로 정한다.
    """
    if len(cast) != len(player_ids):
        raise ValueError(f"출연자 수({len(cast)})와 참가자 수({len(player_ids)})가 다릅니다.")
    if len(set(cast)) != len(cast) or len(set(player_ids)) != len(player_ids):
        raise ValueError("출연자 ID 또는 참가자 ID 에 중복이 있습니다.")
    rng = rng or random.SystemRandom()
    shuffled = list(cast)
    rng.shuffle(shuffled)
    return dict(zip(player_ids, shuffled))
