"""게임 상태 머신. 순수 함수 (DB·네트워크·시계 없음).

- 상태는 불변 객체(RoomState)이며, 모든 전이 함수는 새 상태를 돌려주거나 InvalidTransition 을 던진다.
- 시간은 호출자가 `now`(epoch ms)로 넘긴다. 타이머는 서버 기준 '절대 종료 시각'(ends_at)이다.
- 중복 전이 방지: 전이 함수는 `expected_seq` 를 받아 현재 phase_seq 와 다르면 StaleTransition 을 던진다.
  (서비스 계층이 DB 에서 `WHERE phase_seq = ?` 로 같은 일을 한다.)
- 방장에게는 '라운드 건너뛰기'가 없다. 타이머, 단계별 동의 정족수 또는 전원 투표로 전환한다.
"""
from dataclasses import dataclass, replace
from enum import Enum
from typing import AbstractSet, Literal

from ..scenario.models import AdvanceMode, ResolvedVariant, RoundType
from .vote import VoteOutcome

REVEAL_LAST_STEP = 4  # 결과 공개 1~4단계 (득표수 → 최다 득표자 → 실제 범인 → 승리 팀). 5단계 이후 내용은 4단계 뒤 한꺼번에 공개.


class InvalidTransition(Exception):
    pass


class StaleTransition(InvalidTransition):
    """다른 요청이 이미 같은 전이를 처리했다 (phase_seq 불일치)."""


class Status(str, Enum):
    LOBBY = "LOBBY"
    RUNNING = "RUNNING"
    RESULT = "RESULT"
    FINISHED = "FINISHED"
    ABORTED = "ABORTED"


class Sub(str, Enum):
    MAIN = "main"
    REVOTE_DISCUSSION = "revote_discussion"
    REVOTE = "revote"


AdvanceReason = Literal["timer", "all_ready", "all_voted"]


@dataclass(frozen=True)
class RoomState:
    status: Status = Status.LOBBY
    round_index: int = -1
    sub: Sub = Sub.MAIN
    ends_at: int | None = None  # epoch ms. 일시정지 중이거나 타이머가 없으면 None
    paused_remaining_ms: int | None = None
    phase_seq: int = 0
    vote_round: int = 0  # 0 = 투표 전, 1 = 1차, 2 = 재투표
    revote_candidates: tuple[str, ...] = ()
    reveal_step: int = 0
    winner: str | None = None  # "suspects" | "culprit"
    accused: str | None = None

    @property
    def paused(self) -> bool:
        return self.paused_remaining_ms is not None


@dataclass(frozen=True)
class Stage:
    """현재 진행 중인 단계. 재투표 단계는 시나리오 라운드에 없고 엔진이 삽입한다."""

    kind: str  # RoundType 값 또는 revote_discussion / revote
    round_id: str
    duration_sec: int
    advance_mode: str


def _bump(s: RoomState, **kw) -> RoomState:
    return replace(s, phase_seq=s.phase_seq + 1, **kw)


def _check_seq(s: RoomState, expected_seq: int | None) -> None:
    if expected_seq is not None and expected_seq != s.phase_seq:
        raise StaleTransition("이미 처리된 요청입니다.")


def _require_not_paused(s: RoomState) -> None:
    if s.paused:
        raise InvalidTransition("일시정지 중에는 진행할 수 없습니다.")


def _require_running(s: RoomState) -> None:
    if s.status != Status.RUNNING:
        raise InvalidTransition(f"진행 중인 게임이 아닙니다 ({s.status.value}).")


def stage_of(s: RoomState, rv: ResolvedVariant) -> Stage:
    _require_running(s)
    r = rv.rounds[s.round_index]
    if s.sub == Sub.REVOTE_DISCUSSION:
        return Stage("revote_discussion", r.id, rv.options.revoteDiscussionSec, AdvanceMode.all_ready.value)
    if s.sub == Sub.REVOTE:
        return Stage("revote", r.id, rv.options.revoteSec, AdvanceMode.timer.value)
    return Stage(r.type.value, r.id, r.durationSec, r.advance.mode.value)


def _is_vote_stage(st: Stage) -> bool:
    return st.kind in (RoundType.vote.value, "revote")


# ───────────────────────── 시작 / 시간 ─────────────────────────


def has_untimed_opening(rv: ResolvedVariant) -> bool:
    """브리핑과 역할 숙지를 이 순서로 모두 전원 동의로 설정한 경우에만 적용한다."""
    return (
        [r.type for r in rv.rounds[:2]] == [RoundType.briefing, RoundType.role_read]
        and all(r.advance.mode == AdvanceMode.all_ready for r in rv.rounds[:2])
    )


def _deadline(rv: ResolvedVariant, index: int, now: int) -> int | None:
    if index < 2 and has_untimed_opening(rv):
        return None
    return now + rv.rounds[index].durationSec * 1000


def start(s: RoomState, rv: ResolvedVariant, now: int, expected_seq: int | None = None) -> RoomState:
    """LOBBY → RUNNING. 호출자는 정확히 N명·전원 준비를 이미 확인해야 한다."""
    _check_seq(s, expected_seq)
    if s.status != Status.LOBBY:
        raise InvalidTransition("대기실에서만 시작할 수 있습니다.")
    first = rv.rounds[0]
    return _bump(s, status=Status.RUNNING, round_index=0, sub=Sub.MAIN, ends_at=_deadline(rv, 0, now),
                 vote_round=1 if first.type == RoundType.vote else 0)


def time_left_ms(s: RoomState, now: int) -> int | None:
    if s.paused:
        return s.paused_remaining_ms
    if s.ends_at is None:
        return None
    return max(0, s.ends_at - now)


def is_due(s: RoomState, now: int) -> bool:
    return s.status == Status.RUNNING and not s.paused and s.ends_at is not None and now >= s.ends_at


def reveal_due(s: RoomState, now: int) -> bool:
    """결과 공개 단계(RESULT)의 현재 스텝 표시 시간이 끝났는가."""
    return s.status == Status.RESULT and s.ends_at is not None and now >= s.ends_at


def pause(s: RoomState, now: int, expected_seq: int | None = None) -> RoomState:
    _check_seq(s, expected_seq)
    _require_running(s)
    if s.paused:
        raise InvalidTransition("이미 일시정지 상태입니다.")
    if s.ends_at is None:
        raise InvalidTransition("시간 제한이 없는 단계입니다.")
    return _bump(s, ends_at=None, paused_remaining_ms=max(0, s.ends_at - now))


def resume(s: RoomState, now: int, expected_seq: int | None = None) -> RoomState:
    _check_seq(s, expected_seq)
    _require_running(s)
    if not s.paused:
        raise InvalidTransition("일시정지 상태가 아닙니다.")
    return _bump(s, ends_at=now + s.paused_remaining_ms, paused_remaining_ms=None)  # type: ignore[operator]


# ───────────────────────── 라운드 전환 ─────────────────────────


def advance_reason(
    s: RoomState,
    rv: ResolvedVariant,
    now: int,
    *,
    ready: AbstractSet[str] = frozenset(),
    seated: AbstractSet[str] = frozenset(),
    all_voted: bool = False,
) -> AdvanceReason | None:
    """지금 다음 단계로 넘어가야 하는가. 넘어가야 하면 사유, 아니면 None.

    - 일시정지 중에는 항상 None.
    - 시간이 다 되면(timer) 무조건 넘어간다 → 어떤 라운드도 무한정 멈추지 않는다.
    - all_ready 라운드: 착석자 전원 동의. 접속이 끊긴 참가자도 분모에 포함한다.
    - 투표 단계: 전원 제출(all_voted)이면 즉시 마감. 아니면 시간 만료로 마감(미제출은 기권).
    """
    if s.status != Status.RUNNING or s.paused:
        return None
    st = stage_of(s, rv)
    if _is_vote_stage(st) and all_voted:
        return "all_voted"
    if is_due(s, now):
        return "timer"
    if st.advance_mode == AdvanceMode.all_ready.value and not _is_vote_stage(st):
        if seated and set(seated) <= set(ready):
            return "all_ready"
    return None


def advance(s: RoomState, rv: ResolvedVariant, now: int, expected_seq: int | None = None) -> RoomState:
    """투표가 아닌 단계에서 다음 단계로. (사유 판단은 advance_reason, 이 함수는 전이만 한다.)

    라운드를 떠날 때 필수 증거 공개는 서비스가 `rules.mandatory_due(rv, s.round_index, shared)` 로
    같은 트랜잭션 안에서 처리한다.
    """
    _check_seq(s, expected_seq)
    _require_running(s)
    _require_not_paused(s)
    st = stage_of(s, rv)
    if st.kind == RoundType.vote.value or st.kind == "revote":
        raise InvalidTransition("투표 단계는 close_vote 로만 끝낼 수 있습니다.")
    if st.kind == "revote_discussion":
        return _bump(s, sub=Sub.REVOTE, vote_round=2, ends_at=now + rv.options.revoteSec * 1000, paused_remaining_ms=None)
    nxt = s.round_index + 1
    if nxt >= len(rv.rounds):  # 검증기가 vote 가 마지막임을 보장하므로 정상적으로는 도달하지 않는다
        raise InvalidTransition("다음 라운드가 없습니다.")
    r = rv.rounds[nxt]
    return _bump(s, round_index=nxt, sub=Sub.MAIN, ends_at=_deadline(rv, nxt, now), paused_remaining_ms=None,
                 vote_round=1 if r.type == RoundType.vote else 0)


def close_vote(s: RoomState, rv: ResolvedVariant, outcome: VoteOutcome, now: int, expected_seq: int | None = None) -> RoomState:
    """투표 단계 마감. outcome 은 vote.resolve() 결과.

    - 동률(1차): 재토론 단계로. 후보는 동률 후보로 한정.
    - 그 외: RESULT (공개 1단계부터 시작).
    """
    _check_seq(s, expected_seq)
    _require_running(s)
    _require_not_paused(s)
    st = stage_of(s, rv)
    if not _is_vote_stage(st):
        raise InvalidTransition("투표 단계가 아닙니다.")
    if outcome.stage != s.vote_round:
        raise InvalidTransition("투표 회차가 맞지 않습니다.")
    if outcome.kind == "tie":
        return _bump(s, sub=Sub.REVOTE_DISCUSSION, revote_candidates=outcome.top, ends_at=now + rv.options.revoteDiscussionSec * 1000,
                     paused_remaining_ms=None)
    return _bump(s, status=Status.RESULT, ends_at=now + rv.options.revealStepSec * 1000, paused_remaining_ms=None,
                 reveal_step=1, winner=outcome.winner, accused=outcome.accused)


def advance_reveal(s: RoomState, rv: ResolvedVariant, now: int, expected_seq: int | None = None) -> RoomState:
    """결과 공개 단계 진행. 1→2→3→4, 4 다음에는 FINISHED (이후 진상 전체를 열람)."""
    _check_seq(s, expected_seq)
    if s.status != Status.RESULT:
        raise InvalidTransition("결과 공개 단계가 아닙니다.")
    if s.reveal_step < REVEAL_LAST_STEP:
        return _bump(s, reveal_step=s.reveal_step + 1, ends_at=now + rv.options.revealStepSec * 1000)
    return _bump(s, status=Status.FINISHED, ends_at=None)


def abort(s: RoomState, expected_seq: int | None = None) -> RoomState:
    """시나리오 불일치 등으로 이어갈 수 없는 방. (Phase 2 의 서버 재시작 복구에서 사용)"""
    _check_seq(s, expected_seq)
    if s.status in (Status.FINISHED, Status.ABORTED):
        raise InvalidTransition("이미 종료된 방입니다.")
    return _bump(s, status=Status.ABORTED, ends_at=None, paused_remaining_ms=None)


def revote_candidates_for(s: RoomState, cast: list[str]) -> list[str]:
    """지금 투표에서 선택할 수 있는 후보. 1차는 출연자 전원, 재투표는 동률 후보."""
    return list(s.revote_candidates) if s.vote_round == 2 else list(cast)
