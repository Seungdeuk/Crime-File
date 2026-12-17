"""투표 판정. 순수 함수.

규칙 (DESIGN.md D4)
- 투표자는 캐릭터 ID 로 식별한다. 자기 자신에게는 투표할 수 없다. 범인도 투표한다.
- 최다 득표자가 한 명(단독)이면 그 사람이 지목된다. 범인이 지목되면 용의자 팀 승리, 아니면 범인 승리.
- 최다 득표자가 둘 이상(득표 0 으로 전원 동률인 경우 포함)이면 동률:
    1차 투표 → 재토론·재투표 (후보는 동률 후보로 한정)
    재투표 → 다시 동률이면 범인 승리
- 기권(None)은 득표에 반영되지 않는다.
"""
from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

Winner = Literal["suspects", "culprit"]


class InvalidVote(ValueError):
    pass


@dataclass(frozen=True)
class VoteOutcome:
    kind: Literal["decided", "tie", "culprit_wins_tie"]
    counts: dict[str, int]
    top: tuple[str, ...]
    winner: Winner | None  # tie(재투표 필요)일 때만 None
    accused: str | None  # 단독 최다 득표자 (동률이면 None)
    stage: int  # 1 = 1차, 2 = 재투표


def allowed_targets(voter: str, candidates: Sequence[str]) -> list[str]:
    return [c for c in candidates if c != voter]


def validate_vote(voter: str, target: str | None, candidates: Sequence[str]) -> None:
    """target=None(기권)은 항상 허용. 그 외에는 후보여야 하고 자기 자신이면 안 된다."""
    if target is None:
        return
    if target == voter:
        raise InvalidVote("자기 자신에게는 투표할 수 없습니다.")
    if target not in candidates:
        raise InvalidVote("후보가 아닌 대상에게 투표할 수 없습니다.")


def resolve(votes: Mapping[str, str | None], candidates: Sequence[str], culprit_id: str, stage: int) -> VoteOutcome:
    """votes: 투표자 캐릭터 ID -> 대상 캐릭터 ID (기권/미제출은 None 또는 생략)."""
    if stage not in (1, 2):
        raise ValueError("stage 는 1 또는 2")
    if culprit_id not in candidates and stage == 1:
        raise ValueError("1차 투표 후보에 범인이 있어야 합니다.")
    counts = {c: 0 for c in candidates}
    for voter, target in votes.items():
        validate_vote(voter, target, candidates)
        if target is not None:
            counts[target] += 1

    best = max(counts.values()) if counts else 0
    top = tuple(c for c in candidates if counts[c] == best)

    if len(top) == 1:
        accused = top[0]
        winner: Winner = "suspects" if accused == culprit_id else "culprit"
        return VoteOutcome("decided", counts, top, winner, accused, stage)
    if stage == 1:
        return VoteOutcome("tie", counts, top, None, None, stage)
    return VoteOutcome("culprit_wins_tie", counts, top, "culprit", None, stage)
