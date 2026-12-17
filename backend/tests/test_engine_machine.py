import pytest

from app.engine import machine as m
from app.engine.vote import resolve

T0 = 1_000_000


@pytest.fixture
def run(rv5):
    return m.start(m.RoomState(), rv5, T0)


def idx(rv, rid):
    return next(i for i, r in enumerate(rv.rounds) if r.id == rid)


def walk_to(s, rv, rid, now=T0):
    while rv.rounds[s.round_index].id != rid:
        s = m.advance(s, rv, now)
    return s


def test_start_sets_timer_and_seq(rv5, run):
    assert run.status == m.Status.RUNNING and run.round_index == 0
    assert run.ends_at == T0 + rv5.rounds[0].durationSec * 1000 and run.phase_seq == 1


def test_start_twice_rejected(rv5, run):
    with pytest.raises(m.InvalidTransition):
        m.start(run, rv5, T0)


def test_stale_seq_rejected(rv5, run):
    with pytest.raises(m.StaleTransition):
        m.advance(run, rv5, T0, expected_seq=run.phase_seq - 1)
    assert m.advance(run, rv5, T0, expected_seq=run.phase_seq).round_index == 1


def test_timer_is_due_only_after_deadline(rv5, run):
    assert m.advance_reason(run, rv5, T0) is None  # all_ready 라운드는 ready 없이는 None
    assert m.advance_reason(run, rv5, run.ends_at - 1) is None
    assert m.advance_reason(run, rv5, run.ends_at) == "timer"


def test_all_ready_needs_every_seated_player(rv5, run):
    seated = {"p1", "p2", "p3"}
    assert m.advance_reason(run, rv5, T0, ready={"p1"}, seated=seated) is None
    # 접속 여부와 무관하게 한 명이라도 동의하지 않으면 조기 진행하지 않는다 (과반수·방장 단독 불가)
    assert m.advance_reason(run, rv5, T0, ready={"p1", "p2"}, seated=seated) is None
    assert m.advance_reason(run, rv5, T0, ready=seated, seated=seated) == "all_ready"
    # 아무도 없으면 조기 진행하지 않고 타이머를 기다린다
    assert m.advance_reason(run, rv5, T0, ready=set(), seated=set()) is None


def test_timer_round_ignores_ready(rv5, run):
    s = walk_to(run, rv5, "r-intro")
    assert m.advance_reason(s, rv5, T0, ready={"p1"}, seated={"p1"}) is None


def test_pause_resume_preserves_remaining(rv5, run):
    p = m.pause(run, T0 + 10_000)
    assert p.paused and m.time_left_ms(p, T0 + 99_999) == run.ends_at - (T0 + 10_000)
    assert m.advance_reason(p, rv5, run.ends_at + 1) is None
    r = m.resume(p, T0 + 50_000)
    assert r.ends_at == T0 + 50_000 + p.paused_remaining_ms and not r.paused
    with pytest.raises(m.InvalidTransition):
        m.resume(r, T0)


def test_advance_cannot_end_vote(rv5, run):
    s = walk_to(run, rv5, "r-vote")
    assert s.vote_round == 1
    with pytest.raises(m.InvalidTransition):
        m.advance(s, rv5, T0)


def test_all_voted_closes_vote(rv5, run):
    s = walk_to(run, rv5, "r-vote")
    assert m.advance_reason(s, rv5, T0, all_voted=True) == "all_voted"


def test_full_flow_decided_to_finished(rv5, run):
    s = walk_to(run, rv5, "r-vote")
    out = resolve({c: "runnerup" for c in rv5.cast if c != "runnerup"}, rv5.cast, rv5.solution.culpritId, 1)
    s = m.close_vote(s, rv5, out, T0)
    assert s.status == m.Status.RESULT and s.reveal_step == 1 and s.winner == "suspects" and s.accused == "runnerup"
    for step in (2, 3, 4):
        s = m.advance_reveal(s, rv5, T0)
        assert s.reveal_step == step
    s = m.advance_reveal(s, rv5, T0)
    assert s.status == m.Status.FINISHED
    with pytest.raises(m.InvalidTransition):
        m.advance_reveal(s, rv5, T0)


def test_tie_goes_to_revote_then_decides(rv5, run):
    s = walk_to(run, rv5, "r-vote")
    cast = rv5.cast
    votes = {cast[0]: cast[1], cast[1]: cast[0], cast[2]: cast[0], cast[3]: cast[1], cast[4]: None}
    s = m.close_vote(s, rv5, resolve(votes, cast, rv5.solution.culpritId, 1), T0)
    assert s.sub == m.Sub.REVOTE_DISCUSSION and set(s.revote_candidates) == {cast[0], cast[1]}
    assert m.stage_of(s, rv5).kind == "revote_discussion"
    s = m.advance(s, rv5, T0)
    assert s.sub == m.Sub.REVOTE and s.vote_round == 2
    assert m.revote_candidates_for(s, cast) == list(s.revote_candidates)
    out = resolve({cast[2]: cast[0], cast[3]: cast[0], cast[4]: cast[1]}, list(s.revote_candidates), rv5.solution.culpritId, 2)
    s = m.close_vote(s, rv5, out, T0)
    assert s.status == m.Status.RESULT and s.winner == "culprit"


def test_vote_round_mismatch_rejected(rv5, run):
    s = walk_to(run, rv5, "r-vote")
    out = resolve({}, rv5.cast, rv5.solution.culpritId, 2)
    with pytest.raises(m.InvalidTransition):
        m.close_vote(s, rv5, out, T0)


def test_abort(rv5, run):
    a = m.abort(run)
    assert a.status == m.Status.ABORTED
    with pytest.raises(m.InvalidTransition):
        m.abort(a)


def test_no_transition_before_start(rv5):
    with pytest.raises(m.InvalidTransition):
        m.advance(m.RoomState(), rv5, T0)


def test_state_is_immutable(run):
    with pytest.raises(Exception):
        run.round_index = 5  # type: ignore[misc]
