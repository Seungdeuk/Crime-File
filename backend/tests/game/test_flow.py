"""전체 흐름, 타이머, all_ready, 필수 증거, 방장 오프라인, 결과 공개 단계 게이팅."""
import pytest

from app.services import game

from .conftest import dumps


def vote_for(g, victim):
    other = next(c for c in g.rv.cast if c != victim)
    return lambda p, c: victim if c != victim else other


@pytest.mark.parametrize("size", [4, 5, 6])
def test_full_game_culprit_caught(mkgame, size):
    g = mkgame(size)
    rv = g.rv
    assert sum(1 for c in rv.characters if c.role.isCulprit) == 1
    seen = [g.round_id()]
    while g.round_id() != "r-vote":
        before = g.row()
        assert g.tick() == 0  # 시간 전에는 전이 없음
        assert g.row()["version"] == before["version"]
        g.to_deadline()
        seen.append(g.round_id())
    assert seen == [r.id for r in rv.rounds]
    g.vote_all(vote_for(g, g.culprit_id))
    row = g.row()
    assert row["status"] == "RESULT" and row["reveal_step"] == 1 and row["winner"] == "suspects"
    g.finish()
    row = g.row()
    assert row["status"] == "FINISHED" and row["ends_at"] is None
    st = g.state(g.host)
    assert st["result"]["final"] is True and st["result"]["winner"] == "suspects"
    assert st["result"]["culpritId"] == g.culprit_id and st["result"]["accusedId"] == g.culprit_id
    truth = st["result"]["truth"]
    assert {e["characterId"] for e in truth["endings"]} == set(rv.cast)
    assert len(truth["keyEvidence"]) == len(rv.solution.keyEvidence)
    assert truth["motive"] == rv.solution.motive


def test_full_game_culprit_escapes(mkgame):
    g = mkgame(5)
    innocent = next(c for c in g.rv.cast if c != g.culprit_id)
    g.play_to_result(vote_for(g, innocent))
    assert g.row()["winner"] == "culprit" and g.row()["accused"] == innocent
    g.finish()
    assert g.state(g.host)["result"]["winner"] == "culprit"


def test_timer_expiry_each_round_type_and_one_step_per_call(mkgame, clock):
    g = mkgame(5)
    types_seen = set()
    while g.round_id() != "r-vote":
        types_seen.add(g.rv.rounds[g.row()["round_index"]].type.value)
        # 아주 오래 지나도 ensure_current 1회는 1단계만
        clock._now = g.row()["ends_at"] + 10_000_000
        idx = g.row()["round_index"]
        with_conn = g.ctx.connect()
        try:
            assert game.ensure_current(with_conn, g.ctx, g.room_id) is True
        finally:
            with_conn.close()
        assert g.row()["round_index"] == idx + 1
    assert types_seen == {"role_read", "briefing", "introduction", "investigation", "discussion"}
    # 투표 마감(기권 전원) → 전원 동률(0표) → 재토론
    clock._now = g.row()["ends_at"]
    g.tick()
    row = g.row()
    assert row["status"] == "RUNNING" and row["sub"] == "revote_discussion"
    clock._now = row["ends_at"]
    g.tick()
    assert g.row()["sub"] == "revote" and g.row()["vote_round"] == 2
    clock._now = g.row()["ends_at"]
    g.tick()
    row = g.row()
    assert row["status"] == "RESULT" and row["winner"] == "culprit" and row["accused"] is None
    for step in (2, 3, 4):
        clock._now = g.row()["ends_at"]
        g.tick()
        assert g.row()["reveal_step"] == step
    clock._now = g.row()["ends_at"]
    g.tick()
    assert g.row()["status"] == "FINISHED"


def test_all_ready_early_advance_needs_every_seat(mkgame):
    g = mkgame(5)
    assert g.round_id() == "r-read"
    # 접속자 3명(방장 포함). 접속하지 않은 2명은 자동 동의로 치지 않는다 → 접속자 3명이 모두 눌러도 대기
    g.connect(*g.players[:3])
    for p in g.players[:3]:
        assert g.post(p, "round/ready").status_code == 200
    assert g.round_id() == "r-read"
    st = g.state(g.players[0])
    rr = st["roundReady"]
    assert (rr["you"], rr["count"], rr["total"]) == (True, 3, 5)
    # 숙지 순서를 추론할 수 없도록 공개 목록은 비우되, 각자의 동의와 연결은 검증한다.
    assert rr["members"] == []
    assert [g.state(p)["roundReady"]["you"] for p in g.players] == [True, True, True, False, False]
    assert sum(p["connected"] for p in st["players"]) == 3
    # 나머지 2명도 (접속하지 않아도 REST 로) 동의하면 즉시 전환
    assert g.post(g.players[3], "round/ready").status_code == 200 and g.round_id() == "r-read"
    r = g.post(g.players[4], "round/ready")
    assert r.status_code == 200 and r.json()["state"]["phase"]["roundId"] == "r-brief"
    # 다음 라운드의 완료 표시는 초기화된다
    following = g.state(g.players[0])["roundReady"]
    assert following["count"] == 0 and len(following["members"]) == 5
    assert sum(m["connected"] for m in following["members"]) == 3
    assert not any(m["ready"] for m in following["members"])


def test_all_ready_nobody_connected_still_advances_on_full_consent(mkgame):
    g = mkgame(4)  # 접속 여부와 무관: 착석한 전원이 동의하면 즉시 전환 (폴링만 하는 참가자도 동일)
    for p in g.players[:3]:
        assert g.post(p, "round/ready").status_code == 200
    assert g.round_id() == "r-read" and g.tick() == 0
    assert g.post(g.players[3], "round/ready").status_code == 200
    assert g.round_id() == "r-brief"


def test_ready_cancel_stale_round_and_reset(mkgame):
    g = mkgame(4)
    a, b = g.players[0], g.players[1]
    assert g.post(a, "round/ready").json()["duplicate"] is False
    assert g.state(a)["roundReady"]["count"] == 1
    assert g.post(a, "round/unready").json()["duplicate"] is False  # 동의 취소
    assert g.post(a, "round/unready").json()["duplicate"] is True
    assert g.state(a)["roundReady"]["count"] == 0
    for p in g.players:
        assert g.post(p, "round/ready", body={"roundIndex": 0}).status_code == 200
    assert g.round_id() == "r-brief"
    # 지난 라운드를 가리키는 지연 요청은 막는다 / 다음 라운드 동의는 초기화되어 있다
    assert g.post(b, "round/ready", body={"roundIndex": 0}).status_code == 409
    assert g.post(b, "round/unready", body={"roundIndex": 0}).status_code == 409
    assert g.state(b)["roundReady"]["count"] == 0


def test_ready_and_cancel_blocked_while_paused(mkgame):
    g = mkgame(4)
    g.post(g.players[0], "round/ready")
    assert g.post(g.players[0], "pause").status_code == 200
    assert g.post(g.players[1], "round/ready").status_code == 409
    assert g.post(g.players[0], "round/unready").status_code == 409
    g.clock._now += 60_000  # 일시정지 최대 시간(300초) 안에서 시간만 흐르게 한다
    g.tick()
    assert g.round_id() == "r-read"  # 일시정지 중에는 타이머·전원 동의 전환 모두 차단


def test_all_ready_host_offline_blocks_early_advance_but_timer_progresses(mkgame):
    g = mkgame(4)
    g.connect(*g.players[1:])  # 방장만 오프라인: 자동 동의 처리하지 않는다
    for p in g.players[1:]:
        assert g.post(p, "round/ready").status_code == 200
    assert g.round_id() == "r-read" and g.tick() == 0
    g.to_deadline()
    assert g.round_id() == "r-brief"


def test_ready_rejected_on_timer_stage_and_idempotent(mkgame):
    g = mkgame(5)
    p = g.players[1]
    rq = "11111111-1111-4111-8111-111111111111"
    assert g.post(p, "round/ready", request_id=rq).json()["duplicate"] is False
    assert g.post(p, "round/ready", request_id=rq).json()["duplicate"] is True
    assert g.post(p, "round/ready").json()["duplicate"] is True  # 같은 라운드 재누름
    assert g.post(p, "round/ready", request_id=rq, body={"x": 1}).status_code == 422
    g.walk_to("r-intro")
    r = g.post(p, "round/ready")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_ready_stage"


def test_ready_not_ready_stage_when_not_running(mkgame):
    g = mkgame(4, start=False)
    r = g.post(g.host, "round/ready")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_ready_stage"


def test_mandatory_evidence_auto_shared_when_leaving_round(mkgame):
    g = mkgame(5)
    mand = [e for e in g.rv.evidence if e.mandatory]
    assert mand
    by = mand[0].mandatoryRevealBy
    g.walk_to(by)
    assert g.q("SELECT * FROM shared_evidence") == []
    g.to_deadline()  # 기한 라운드를 떠난다
    rows = g.q("SELECT * FROM shared_evidence")
    assert {r["evidence_id"] for r in rows} == {e.id for e in mand}
    assert all(r["shared_by_player_id"] is None and r["round_id"] == by for r in rows)
    # 최종 토론 이전: 투표 라운드 시작 전에 이미 공개
    g.walk_to("r-vote")
    assert len(g.q("SELECT * FROM shared_evidence")) == len(mand)


def test_mandatory_catch_up_even_if_already_shared(mkgame):
    g = mkgame(5)
    mand = [e for e in g.rv.evidence if e.mandatory][0]
    g.walk_to("r-inv1")
    g.q  # 플레이어가 미리 공유한 상태를 흉내 (shared_by 있음) → 자동 공개가 덮어쓰지 않는다
    with g.ctx.connect() as c:
        c.execute("INSERT INTO shared_evidence VALUES (?,?,?,?,?)", (g.room_id, mand.id, g.host.id, "r-inv1", 1))
    g.walk_to("r-vote")
    rows = g.q("SELECT * FROM shared_evidence")
    assert len(rows) == 1 and rows[0]["shared_by_player_id"] == g.host.id


def test_no_write_transaction_when_nothing_due(mkgame):
    g = mkgame(5)

    class Spy:
        def __init__(self, c):
            self.c, self.sql = c, []

        def execute(self, sql, *a):
            self.sql.append(sql)
            return self.c.execute(sql, *a)

        @property
        def in_transaction(self):
            return self.c.in_transaction

    conn = g.ctx.connect()
    spy = Spy(conn)
    v = g.row()["version"]
    for _ in range(5):
        assert game.ensure_current(spy, g.ctx, g.room_id) is False
    assert not [s for s in spy.sql if s.strip().upper().startswith(("BEGIN", "UPDATE", "INSERT", "DELETE"))]
    assert g.row()["version"] == v
    # GET /state 도 읽기 전용
    g.state(g.host)
    assert g.row()["version"] == v
    conn.close()


def test_ensure_current_notifies_after_commit(mkgame, ctx):
    g = mkgame(5)
    ctx.notifier.notified.clear()
    g.to_deadline()
    assert g.room_id in ctx.notifier.notified


def test_get_state_catches_up_due_transition(mkgame, clock):
    g = mkgame(5)
    clock._now = g.row()["ends_at"]
    assert g.state(g.host)["phase"]["roundId"] == "r-brief"


# ───────────────────────── 결과 공개 단계 게이팅 ─────────────────────────

RESULT_KEYS = {
    1: {"step", "final", "counts", "ballots"},
    2: {"step", "final", "counts", "ballots", "accusedId"},
    3: {"step", "final", "counts", "ballots", "accusedId", "culpritId"},
    4: {"step", "final", "counts", "ballots", "accusedId", "culpritId", "winner"},
}


def test_reveal_step_gating_exact_keys(mkgame):
    g = mkgame(5)
    g.walk_to("r-vote")
    # 투표 중에는 result·정답 관련 키가 아무 응답에도 없다
    for p in g.players:
        st = g.state(p)
        assert "result" not in st and set(st["vote"]) <= {"voteRound", "candidates", "youVoted", "youTarget", "votedCount", "total"}
    g.vote_all(vote_for(g, g.culprit_id))
    for step in (1, 2, 3, 4):
        for p in g.players:
            st = g.state(p)
            assert st["room"]["status"] == "RESULT" and "vote" not in st
            assert set(st["result"]) == RESULT_KEYS[step], (step, set(st["result"]))
            assert "truth" not in st["result"]
            assert step == st["result"]["step"] and st["result"]["final"] is False
        raw = dumps(g.state(g.host))
        assert g.rv.solution.motive not in raw and g.rv.solution.truth[0] not in raw
        g.to_deadline()
    st = g.state(g.host)
    assert st["room"]["status"] == "FINISHED"
    assert set(st["result"]) == RESULT_KEYS[4] | {"truth"} and st["result"]["final"] is True


def test_result_ballots_and_counts_correct(mkgame):
    g = mkgame(4)
    cu = g.culprit_id
    g.play_to_result(vote_for(g, cu))
    res = g.state(g.host)["result"]
    counts = {c["characterId"]: c["count"] for c in res["counts"]}
    assert counts[cu] == 3 and sum(counts.values()) == 4
    assert {b["voterId"] for b in res["ballots"]} == set(g.rv.cast)


def test_revote_tie_result_has_no_accused(mkgame):
    g = mkgame(5)
    g.walk_to("r-vote")
    g.to_deadline()  # 전원 기권 → 동률
    g.to_deadline()  # 재토론
    g.to_deadline()  # 재투표 타임아웃 → 범인 승리
    res = g.state(g.host)["result"]
    assert res["step"] == 1 and "accusedId" not in res and "winner" not in res
    g.to_deadline()
    assert "accusedId" not in g.state(g.host)["result"]
    g.to_deadline()
    g.to_deadline()
    res = g.state(g.host)["result"]
    assert res["winner"] == "culprit" and "accusedId" not in res and res["culpritId"] == g.culprit_id


def test_ready_requires_round_index(mkgame):
    g = mkgame(4)
    a = g.players[0]
    for tail in ("round/ready", "round/unready"):
        assert g.raw_post(a, tail, {"requestId": "22222222-2222-4222-8222-222222222222"}).status_code == 422
        for bad in ("0", True, -1, 1.5, None):
            assert g.raw_post(a, tail, {"requestId": "33333333-3333-4333-8333-333333333333", "roundIndex": bad}).status_code == 422
        assert g.raw_post(a, tail, {"requestId": "44444444-4444-4444-8444-444444444444", "roundIndex": 5}).status_code == 409
    assert g.state(a)["roundReady"]["count"] == 0
