"""§13 전원 동의 기반 라운드 조기 진행 — 블랙박스(HTTP) 시험.

규칙: all_ready 라운드(비투표)는 '자리에 앉은(강퇴 아님) 모든 플레이어'가 동의해야만 조기 진행한다. 접속 여부와 무관하며
오프라인 플레이어는 자동 동의되지 않는다. 타이머 만료는 항상 진행시키고, 일시정지는 모든 것을 막는다.
동의 상태는 DB(players.round_ready_index == 현재 라운드)에 있어 재접속·재시작에도 남고 다음 라운드에서 자동 초기화된다.
"""
import json

import pytest

from . import flows
from .harness import G, SYN_ROOT, close_ws, open_ws, recv_state, rid, run_threads, wait_for

SIZES = [4, 5, 6]


# ───────────────────────── 도구 ─────────────────────────


def err(r):
    return r.json()["error"]["code"]


def rr(g: G, p) -> dict:
    return g.state(p)["roundReady"]


def pos(g: G) -> tuple[int, int]:
    row = g.row()
    return row["phase_seq"], row["round_index"]


def unready(g: G, p, request_id=None, **body):
    return g.post(p, "round/unready", body, request_id)


def consent(g: G, p, **body):
    return g.post(p, "round/ready", body, None)


def at(g: G, round_id: str) -> dict:
    """round_id 의 main 단계까지 타이머로 걸어간다 (아무도 동의하지 않은 상태)."""
    return g.walk_to(round_id)


def consent_all(g: G, players):
    for p in players:
        r = consent(g, p)
        assert r.status_code == 200, r.text


def assert_waiting(g: G, round_id: str, seq_round: tuple[int, int], count: int):
    s = g.state(g.players[0])
    assert s["phase"]["roundId"] == round_id and pos(g) == seq_round
    assert s["roundReady"]["count"] == count and s["roundReady"]["total"] == g.size


def at_both(ga: G, gb: G, round_id: str):
    """같은 앱(같은 시계)의 두 방(같은 인원수)을 같은 라운드 시작점으로 나란히 걸어간다."""
    assert ga.size == gb.size and ga.env is gb.env
    for _ in range(40):
        a, b = ga.state(ga.players[0]), gb.state(gb.players[0])
        if a["phase"]["roundId"] == round_id == b["phase"]["roundId"] and a["phase"]["stage"] == "main":
            return
        ga.clock._now = max(ga.clock.now_ms(), a["phase"]["endsAt"])
        ga.state(ga.players[0])
        gb.state(gb.players[0])
    raise AssertionError("never reached")


def next_round_id(g: G, round_id: str) -> str:
    ids = [r["id"] for r in g.scen["rounds"]]
    return ids[ids.index(round_id) + 1]


def consent_rows(g: G) -> list[int]:
    return [r["round_ready_index"] for r in g.q("SELECT round_ready_index FROM players WHERE room_id = ? ORDER BY seat_no", g.room_id)]


# ───────────────────────── (a) 전원 동의 → 즉시 전이 ─────────────────────────


@pytest.mark.parametrize("round_id", ["r-read", "r-intro", "r-talk1", "r-inv2"])
@pytest.mark.parametrize("size", SIZES)
def test_a_all_consent_advances_immediately_with_time_left(syn_env, size, round_id):
    g = G.create(syn_env, "syn-location", size)
    s = at(g, round_id)
    assert s["phase"]["advanceMode"] == "all_ready"
    first = pos(g)
    t0 = g.clock.now_ms()
    ends = s["phase"]["endsAt"]
    assert ends - t0 > 1000  # 남은 시간이 충분한 단계
    for i, p in enumerate(g.players[:-1]):
        r = consent(g, p)
        assert r.status_code == 200 and r.json()["duplicate"] is False
        assert r.json()["state"]["phase"]["roundId"] == round_id
        assert pos(g) == first
        assert g.state(g.players[0])["roundReady"]["count"] == i + 1
    r = consent(g, g.players[-1])
    assert r.status_code == 200
    nxt = next_round_id(g, round_id)
    assert r.json()["state"]["phase"]["roundId"] == nxt  # 같은 요청 안에서 전이
    assert pos(g) == (first[0] + 1, first[1] + 1)
    assert g.clock.now_ms() == t0  # 시계는 그대로: 타이머가 아니라 동의로 넘어갔다
    new = g.state(g.players[0])
    assert new["phase"]["endsAt"] == t0 + new["phase"]["durationSec"] * 1000
    g.env.integrity()


def test_a_consent_advance_equals_timer_advance_position(syn_env):
    """동의로 넘어간 방과 타이머로 넘어간 방은 같은 라운드·같은 단계에 도착한다."""
    ga = G.create(syn_env, "syn-location", 5)
    gb = G.create(syn_env, "syn-location", 5)
    at_both(ga, gb, "r-intro")
    consent_all(ga, ga.players)
    gb.step()
    sa, sb = ga.state(ga.players[0]), gb.state(gb.players[0])
    assert (sa["phase"]["roundId"], sa["phase"]["stage"], sa["phase"]["advanceMode"]) == \
        (sb["phase"]["roundId"], sb["phase"]["stage"], sb["phase"]["advanceMode"])
    assert pos(ga)[1] == pos(gb)[1]


# ───────────────────────── (b) 한 명이라도 미동의 → 전이 없음 ─────────────────────────


@pytest.mark.parametrize("size", SIZES)
def test_b_one_missing_blocks_early_advance(syn_env, size):
    g = G.create(syn_env, "syn-location", size)
    at(g, "r-intro")
    first = pos(g)
    host = g.host
    missing = next(p for p in g.players if p.id != host.id)
    consent_all(g, [p for p in g.players if p.id != missing.id])
    assert_waiting(g, "r-intro", first, size - 1)
    m = rr(g, missing)
    assert m["you"] is False and m["count"] == size - 1
    # 접속 여부와 무관하게 기다린다
    g.connect_all()
    assert_waiting(g, "r-intro", first, size - 1)
    g.disconnect_all()
    assert_waiting(g, "r-intro", first, size - 1)


def test_b_host_missing_also_blocks(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    first = pos(g)
    consent_all(g, [p for p in g.players if p.id != g.host.id])
    assert_waiting(g, "r-intro", first, 4)
    assert rr(g, g.host)["you"] is False
    assert consent(g, g.host).status_code == 200
    assert pos(g) == (first[0] + 1, first[1] + 1)


@pytest.mark.parametrize("size,agree", [(4, 3), (5, 3), (6, 4), (6, 5)])
def test_b_majority_is_not_enough(syn_env, size, agree):
    g = G.create(syn_env, "syn-location", size)
    at(g, "r-intro")
    first = pos(g)
    consent_all(g, g.players[:agree])
    assert agree > size // 2
    assert_waiting(g, "r-intro", first, agree)


@pytest.mark.parametrize("size", SIZES)
def test_b_host_alone_is_not_enough(syn_env, size):
    g = G.create(syn_env, "syn-location", size)
    at(g, "r-intro")
    first = pos(g)
    assert consent(g, g.host).status_code == 200
    assert_waiting(g, "r-intro", first, 1)
    g.clock._now = g.state(g.host)["phase"]["endsAt"] - 1
    assert_waiting(g, "r-intro", first, 1)


# ───────────────────────── (c) 동의 취소 ─────────────────────────


def test_c_unready_then_others_consent_no_transition_then_reconsent_advances(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    first = pos(g)
    a, b = g.players[1], g.players[2]
    consent_all(g, g.players[:4])
    r = unready(g, a)
    assert r.status_code == 200 and r.json()["duplicate"] is False
    assert r.json()["state"]["roundReady"] == {**r.json()["state"]["roundReady"], "you": False, "count": 3}
    assert rr(g, a)["you"] is False
    consent(g, g.players[4])  # 나머지가 다 동의해도 취소한 사람이 있으면 전이 없음
    assert_waiting(g, "r-intro", first, 4)
    # 취소는 멱등
    again = unready(g, a)
    assert again.status_code == 200 and again.json()["duplicate"] is True
    assert unready(g, a, request_id=rid()).json()["duplicate"] is True
    assert_waiting(g, "r-intro", first, 4)
    # 한 번도 동의하지 않은 사람의 취소도 중복
    assert consent_rows(g)[g.players.index(a)] == -1
    # 다시 동의하면 전이
    r = consent(g, a)
    assert r.status_code == 200 and r.json()["duplicate"] is False
    assert pos(g) == (first[0] + 1, first[1] + 1)
    del b


def test_c_unready_without_prior_consent_is_noop(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    r = unready(g, g.players[1])
    assert r.status_code == 200 and r.json()["duplicate"] is True
    assert_waiting(g, "r-intro", first, 0)
    assert consent_rows(g) == [-1] * 4


def test_c_consent_toggle_many_times_then_final(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    p = g.players[0]
    for _ in range(4):
        assert consent(g, p).json()["duplicate"] is False
        assert unready(g, p).json()["duplicate"] is False
    assert_waiting(g, "r-intro", first, 0)
    consent_all(g, g.players)
    assert pos(g) == (first[0] + 1, first[1] + 1)


# ───────────────────────── (d) 중복·동시 ─────────────────────────


def test_d_duplicate_request_id_is_idempotent(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    p = g.players[0]
    q = rid()
    assert g.post(p, "round/ready", {"roundIndex": first[1]}, q).json()["duplicate"] is False
    again = g.post(p, "round/ready", {"roundIndex": first[1]}, q)
    assert again.status_code == 200 and again.json()["duplicate"] is True
    assert_waiting(g, "r-intro", first, 1)
    # 마지막 사람의 같은 requestId 재전송도 전이는 한 번뿐
    consent_all(g, g.players[1:3])
    last = g.players[3]
    q2 = rid()
    assert g.post(last, "round/ready", {"roundIndex": first[1]}, q2).status_code == 200
    seq = pos(g)
    assert seq == (first[0] + 1, first[1] + 1)
    again = g.post(last, "round/ready", {"roundIndex": first[1]}, q2)
    assert again.status_code == 200 and again.json()["duplicate"] is True
    assert pos(g) == seq


@pytest.mark.parametrize("size,round_id", [(4, "r-intro"), (5, "r-read"), (6, "r-talk1"), (5, "r-inv2")])
def test_d_concurrent_consent_from_all_players_single_transition(syn_env, size, round_id):
    g = G.create(syn_env, "syn-location", size)
    at(g, round_id)
    first = pos(g)
    out, errs = run_threads(size, lambda i: g.rawpost(g.players[i], "round/ready", {"roundIndex": first[1]}))
    assert not errs, errs
    codes = [o.status_code for o in out]
    assert all(c in (200, 409) for c in codes), codes  # 전이 뒤에 도착한 요청은 409 (타이머 단계) 일 수 있다
    for o in out:
        if o.status_code == 409:
            assert o.json()["error"]["code"] in ("not_ready_stage",), o.text
    assert codes.count(200) >= 1
    assert pos(g) == (first[0] + 1, first[1] + 1)  # 정확히 한 번
    s = g.state(g.players[0])
    assert s["phase"]["roundId"] == next_round_id(g, round_id)
    g.env.integrity()
    # 전이 뒤 같은 요청의 재시도 폭풍: 500 없음, 무결성 유지 (새 라운드가 all_ready 면 새 동의로 취급될 뿐이다)
    again, errs = run_threads(size, lambda i: g.rawpost(g.players[i], "round/ready", {"roundIndex": first[1]}))
    assert not errs and all(o.status_code in (200, 409) for o in again)  # 옛 roundIndex → 409 stale_round / not_ready_stage
    assert g.row()["round_index"] == first[1] + 1
    g.env.integrity()


def test_d_concurrent_mixed_ready_unready_ends_consistent(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    first = pos(g)

    def fn(i):
        p = g.players[i % 5]
        return g.rawpost(p, "round/unready" if i >= 5 else "round/ready", {"roundIndex": first[1]})

    out, errs = run_threads(10, fn)
    assert not errs, errs
    assert all(o.status_code in (200, 409) for o in out), [o.status_code for o in out]
    for o in out:
        if o.status_code == 409:
            assert o.json()["error"]["code"] in ("stale_round", "not_ready_stage")
    rows = consent_rows(g)
    cur = g.row()["round_index"]
    seq, ri = pos(g)
    assert ri in (first[1], first[1] + 1) and seq - first[0] == ri - first[1]
    if ri == first[1]:  # 전이가 없었다면: 동의 수는 DB 와 응답이 일치
        assert g.state(g.players[0])["roundReady"]["count"] == sum(1 for x in rows if x == cur)
    g.env.integrity()


# ───────────────────────── (e) 타이머 만료와 마지막 동의의 경주 ─────────────────────────


def test_e_timer_expiry_and_last_consent_single_transition(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-talk1")  # 다음도 all_ready 라 늦은 동의가 새 라운드로 샐 수 있는 자리
    first = pos(g)
    idx = first[1]
    ends = g.state(g.host)["phase"]["endsAt"]
    consent_all(g, g.players[:4])
    g.clock._now = ends  # 마감 시각 도달, 아직 아무도 상태를 읽지 않았다
    last = g.players[4]

    def fn(i):
        if i == 0:
            return g.rawpost(last, "round/ready", {"roundIndex": idx})
        return g.rawget(g.players[i], "state")

    out, errs = run_threads(5, fn)
    assert not errs, errs
    assert all(o.status_code in (200, 409) for o in out), [(o.status_code, o.text[:80]) for o in out]
    assert pos(g) == (first[0] + 1, first[1] + 1)  # 한 단계만
    s = g.state(g.players[0])
    assert s["phase"]["roundId"] == "r-inv2"
    assert s["roundReady"]["count"] == 0 and s["roundReady"]["you"] is False  # 늦은 동의가 새 라운드에 새지 않았다
    if out[0].status_code == 409:
        assert err(out[0]) in ("stale_round", "not_ready_stage")
    g.env.integrity()


def test_e_expiry_exactly_when_last_consent_arrives_serial(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    consent_all(g, g.players[:3])
    g.clock._now = g.state(g.host)["phase"]["endsAt"]
    r = consent(g, g.players[3])  # 이 요청이 먼저 타이머 전이를 따라잡는다 (r-inv1 = timer) → 동의는 받을 곳이 없다
    assert r.status_code in (200, 409)
    assert pos(g) == (first[0] + 1, first[1] + 1)
    assert g.state(g.host)["phase"]["roundId"] == "r-inv1"


@pytest.mark.parametrize("trial", range(3))
def test_e_race_many_trials_never_double_advance(syn_env, trial):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-read")
    first = pos(g)
    ends = g.state(g.host)["phase"]["endsAt"]
    consent_all(g, g.players[:3])
    g.clock._now = ends - 1 if trial == 0 else ends
    out, errs = run_threads(4, lambda i: g.rawpost(g.players[3], "round/ready", {"roundIndex": first[1]}) if i < 2 else g.rawget(g.players[i], "state"))
    assert not errs, errs
    assert all(o.status_code in (200, 409) for o in out)
    assert pos(g)[1] - first[1] == 1 and pos(g)[0] - first[0] == 1


# ───────────────────────── (f) 접속 상태 ─────────────────────────


def test_f_disconnect_reconnect_keeps_consent_and_flags(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    first = pos(g)
    g.connect_all()
    a, b = g.players[1], g.players[2]
    consent_all(g, [a, b])
    g.connect_all([p for p in g.players if p.id != a.id])  # a 접속 종료
    s = g.state(g.players[0])
    assert s["roundReady"]["count"] == 2
    ca = g.char_of[a.id]
    mem = {m["characterId"]: m for m in s["roundReady"]["members"]}
    assert mem[ca] == {"characterId": ca, "ready": True, "connected": False}
    g.connect_all()  # 재접속
    assert rr(g, a) == {**rr(g, a), "you": True, "count": 2}
    mem = {m["characterId"]: m for m in rr(g, a)["members"]}
    assert mem[ca]["ready"] is True and mem[ca]["connected"] is True
    assert pos(g) == first


def test_f_disconnected_player_is_not_auto_consented_timer_still_advances(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    first = pos(g)
    absent = g.players[3]
    g.connect_all([p for p in g.players if p.id != absent.id])
    consent_all(g, [p for p in g.players if p.id != absent.id])  # 접속한 4명 전원 동의
    assert_waiting(g, "r-intro", first, 4)  # 오프라인 1명은 자동 동의가 아니다
    assert [m["ready"] for m in rr(g, g.players[0])["members"] if m["characterId"] == g.char_of[absent.id]] == [False]
    ends = g.state(g.host)["phase"]["endsAt"]
    g.clock._now = ends - 1
    assert_waiting(g, "r-intro", first, 4)
    g.clock._now = ends  # 타이머는 그래도 진행시킨다
    assert g.state(g.host)["phase"]["roundId"] == "r-inv1"
    assert pos(g) == (first[0] + 1, first[1] + 1)


def test_f_offline_player_consents_via_rest_only(syn_env):
    """소켓 없이 REST 만 쓰는 (폴링) 플레이어도 동의할 수 있고 전원이 그렇게 하면 진행된다."""
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    first = pos(g)
    g.disconnect_all()
    for i, p in enumerate(g.players):
        s = g.state(p)
        assert all(m["connected"] is False for m in s["roundReady"]["members"])
        r = consent(g, p)
        assert r.status_code == 200
    assert pos(g) == (first[0] + 1, first[1] + 1)


def test_f_real_socket_disconnect_does_not_drop_consent(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    p = g.players[1]
    cm, ws = open_ws(syn_env, g.code, p.token)
    try:
        recv_state(ws)
        assert wait_for(lambda: g.char_of[p.id] in {m["characterId"] for m in rr(g, g.players[0])["members"] if m["connected"]})
        assert consent(g, p).status_code == 200
        recv_state(ws, lambda s: s["roundReady"]["you"] is True and s["roundReady"]["count"] == 1)
    finally:
        close_ws(cm)
    assert wait_for(lambda: g.char_of[p.id] not in {m["characterId"] for m in rr(g, g.players[0])["members"] if m["connected"]})
    s = g.state(g.players[0])
    assert s["roundReady"]["count"] == 1
    assert [m for m in s["roundReady"]["members"] if m["characterId"] == g.char_of[p.id]][0]["ready"] is True
    assert rr(g, p)["you"] is True
    assert pos(g) == first


# ───────────────────────── (g) 서버 재시작 ─────────────────────────


def test_g_restart_preserves_consent_and_waits_for_missing_player(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    first = pos(g)
    done = g.players[:3]
    consent_all(g, done)
    before = consent_rows(g)
    env2 = syn_env.restart()
    g.rebind(env2)
    assert consent_rows(g) == before
    for p in g.players:
        s = g.state(p)
        assert s["roundReady"]["count"] == 3 and s["roundReady"]["you"] is (p in done)
    assert pos(g) == first
    consent(g, g.players[3])
    assert pos(g) == first and rr(g, g.host)["count"] == 4
    consent(g, g.players[4])  # 마지막 동의로 진행
    assert pos(g) == (first[0] + 1, first[1] + 1)
    env2.integrity()


def test_g_restart_after_all_but_one_then_last_consent_advances(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-talk1")
    first = pos(g)
    consent_all(g, g.players[:3])
    env2 = syn_env.restart()
    g.rebind(env2)
    assert_waiting(g, "r-talk1", first, 3)
    assert consent(g, g.players[3]).status_code == 200
    assert g.state(g.host)["phase"]["roundId"] == "r-inv2" and pos(g) == (first[0] + 1, first[1] + 1)
    # 재시작 후 다음 라운드 상태는 깨끗하다
    assert rr(g, g.host)["count"] == 0
    env3 = env2.restart()
    g.rebind(env3)
    assert rr(g, g.host)["count"] == 0 and rr(g, g.host)["you"] is False


def test_g_restart_unready_persisted(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    consent_all(g, g.players[:2])
    unready(g, g.players[0])
    env2 = syn_env.restart()
    g.rebind(env2)
    assert rr(g, g.players[0])["you"] is False and rr(g, g.players[1])["you"] is True
    assert_waiting(g, "r-intro", first, 1)


# ───────────────────────── (h) 일시정지 ─────────────────────────


def test_h_paused_blocks_ready_unready_and_timer_and_full_consent(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    s = at(g, "r-intro")
    first = pos(g)
    consent_all(g, g.players[:4])
    assert g.post(g.host, "pause").status_code == 200
    seq_p = g.row()["phase_seq"]
    last = g.players[4]
    r = consent(g, last)
    assert r.status_code == 409 and err(r) == "paused"
    r = unready(g, g.players[0])
    assert r.status_code == 409 and err(r) == "paused"
    r = consent(g, g.players[0], roundIndex=first[1])
    assert r.status_code == 409 and err(r) == "paused"
    assert g.row()["phase_seq"] == seq_p and g.row()["round_index"] == first[1]
    assert rr(g, g.players[0])["count"] == 4  # 정지 전 동의는 그대로
    # 마감 시각이 한참 지나도 (자동 재개 한도 전) 정지 중에는 진행하지 않는다
    g.clock._now = s["phase"]["endsAt"] + 60_000
    assert g.state(g.host)["phase"]["roundId"] == "r-intro" and g.row()["round_index"] == first[1]
    assert g.state(g.host)["phase"]["paused"] is True
    # 재개 뒤에는 정상 동작: 남은 시간 복원, 마지막 동의로 진행
    assert g.post(g.host, "resume").status_code == 200
    assert g.state(g.host)["phase"]["paused"] is False
    assert g.row()["round_index"] == first[1]
    assert consent(g, last).status_code == 200
    assert g.row()["round_index"] == first[1] + 1
    assert g.state(g.host)["phase"]["roundId"] == "r-inv1"


def test_h_after_resume_timer_still_works(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    assert g.post(g.host, "pause").status_code == 200
    g.clock.advance(30_000)
    assert g.post(g.host, "resume").status_code == 200
    assert g.state(g.host)["phase"]["roundId"] == "r-intro"
    assert consent(g, g.players[1]).status_code == 200
    g.step()  # 타이머 만료
    assert g.state(g.host)["phase"]["roundId"] == "r-inv1" and g.row()["round_index"] == first[1] + 1


# ───────────────────────── (i) 방장 강제 불가 ─────────────────────────


@pytest.mark.parametrize("tail", ["round/skip", "round/advance", "round/force", "round/next", "skip", "advance", "next", "force", "round/finish"])
def test_i_no_host_skip_route(syn_env, tail):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    r = g.client.post(f"/api/rooms/{g.code}/{tail}", json={"requestId": rid()}, headers=g.host.h)
    assert r.status_code in (404, 405), (tail, r.status_code)
    r = g.client.get(f"/api/rooms/{g.code}/{tail}", headers=g.host.h)
    assert r.status_code in (404, 405)
    assert pos(g) == first and rr(g, g.host)["count"] == 0


def test_i_host_cannot_consent_for_others_or_force_via_body(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    host = g.host
    for body in ({"force": True}, {"all": True}, {"playerId": g.players[1].id}, {"characterId": g.char_of[g.players[1].id]},
                 {"ready": True}):
        r = g.post(host, "round/ready", body)
        assert r.status_code in (400, 422), (body, r.status_code, r.text)
    assert pos(g) == first and consent_rows(g) == [-1] * 4
    assert consent(g, host).status_code == 200
    assert consent_rows(g).count(first[1]) == 1
    assert_waiting(g, "r-intro", first, 1)


# ───────────────────────── (j) 지연 roundIndex ─────────────────────────


def test_j_stale_round_index_rejected_without_state_change(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    first = pos(g)
    p = g.players[1]
    before = json.dumps(consent_rows(g))
    for bad in (first[1] - 1, first[1] + 1, 0 if first[1] else 64, 64 if first[1] != 64 else 63):
        for tail in ("round/ready", "round/unready"):
            r = g.post(p, tail, {"roundIndex": bad})
            assert r.status_code == 409 and err(r) == "stale_round", (tail, bad, r.text)
    assert json.dumps(consent_rows(g)) == before and pos(g) == first
    assert rr(g, p)["you"] is False
    # 맞는 roundIndex 는 통과, 멱등
    r = g.post(p, "round/ready", {"roundIndex": first[1]})
    assert r.status_code == 200 and r.json()["duplicate"] is False
    assert g.post(p, "round/ready", {"roundIndex": first[1]}).json()["duplicate"] is True
    assert g.post(p, "round/unready", {"roundIndex": first[1]}).json()["duplicate"] is False


def test_j_late_request_for_finished_round_does_not_consent_next_round(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-talk1")
    old = g.row()["round_index"]
    consent_all(g, g.players)  # r-talk1 → r-inv2 (이것도 all_ready)
    first = pos(g)
    assert g.state(g.host)["phase"]["roundId"] == "r-inv2"
    r = g.post(g.players[0], "round/ready", {"roundIndex": old})  # 지연 도착한 옛 라운드 동의
    assert r.status_code == 409 and err(r) == "stale_round"
    r = g.post(g.players[0], "round/unready", {"roundIndex": old})
    assert r.status_code == 409 and err(r) == "stale_round"
    assert pos(g) == first and rr(g, g.host)["count"] == 0
    # 새 라운드에 맞는 roundIndex 로는 동의된다
    assert g.post(g.players[0], "round/ready", {"roundIndex": first[1]}).status_code == 200
    assert rr(g, g.host)["count"] == 1


# ───────────────────────── (k) 다음 라운드 초기화 ─────────────────────────


def test_k_consent_resets_in_next_round(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-talk1")
    first = pos(g)
    consent_all(g, g.players)
    assert pos(g) == (first[0] + 1, first[1] + 1)
    s = g.state(g.host)
    assert s["phase"]["roundId"] == "r-inv2" and s["phase"]["advanceMode"] == "all_ready"
    for p in g.players:
        x = rr(g, p)
        assert x["count"] == 0 and x["you"] is False and x["total"] == 5
        assert all(m["ready"] is False for m in x["members"])
    # 그 라운드에서 한 명은 다시 동의해야 한다 + 한 명 미동의면 멈춤
    consent_all(g, g.players[:4])
    assert pos(g) == (first[0] + 1, first[1] + 1) and rr(g, g.host)["count"] == 4
    consent(g, g.players[4])
    assert g.state(g.host)["phase"]["roundId"] == "r-talk2"
    assert pos(g) == (first[0] + 2, first[1] + 2)


# ───────────────────────── (l) 필수 증거 자동 공개·개인 정보 ─────────────────────────


def test_l_early_advance_reveals_mandatory_evidence_and_private_updates_like_timer(syn_env):
    ga = G.create(syn_env, "syn-location", 5)  # 동의로 진행
    gb = G.create(syn_env, "syn-location", 5)  # 타이머로 진행
    at_both(ga, gb, "r-talk1")
    flows.check_private_updates(ga)
    consent_all(ga, ga.players)
    gb.step()
    for g in (ga, gb):
        s = g.state(g.host)
        assert s["phase"]["roundId"] == "r-inv2"
        flows.check_private_updates(g)
        row = g.q("SELECT * FROM shared_evidence WHERE room_id = ? AND evidence_id = 'ev-vault-receipt'", g.room_id)
        assert len(row) == 1 and row[0]["shared_by_player_id"] is None and row[0]["round_id"] == "r-talk1"
        for p in g.players:
            sp = g.state(p)
            assert "필수" not in json.dumps(sp)
            assert flows.title_of(g, "ev-vault-receipt") in flows.shared_titles(sp)
    ta = sorted(flows.shared_titles(ga.state(ga.host)))
    tb = sorted(flows.shared_titles(gb.state(gb.host)))
    assert ta == tb
    pa = {ga.char_of[p.id]: sorted(u["title"] for u in ga.role(p)["privateUpdates"]) for p in ga.players}
    pb = {gb.char_of[p.id]: sorted(u["title"] for u in gb.role(p)["privateUpdates"]) for p in gb.players}
    assert {k: v for k, v in pa.items() if v} == {k: v for k, v in pb.items() if v}


def test_l_early_advance_from_read_reveals_round_private_updates(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-read")
    consent_all(g, g.players)
    assert g.state(g.host)["phase"]["roundId"] == "r-brief"
    flows.check_private_updates(g)  # bravo 의 개인 정보는 r-brief 시작부터
    bravo = g.by_char("bravo")
    assert len(g.role(bravo)["privateUpdates"]) == 1
    # r-inv2 → r-talk2: 필수 증거(스모킹건) 자동 공개
    g.walk_to("r-inv2")
    consent_all(g, g.players)
    assert g.state(g.host)["phase"]["roundId"] == "r-talk2"
    flows.check_private_updates(g)
    gun = flows.title_of(g, "ev-smoking-gun")
    for p in g.players:
        assert gun in flows.shared_titles(g.state(p))


# ───────────────────────── (m) 투표 단계 ─────────────────────────


def test_m_vote_stage_has_no_consent_route(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-vote")
    first = pos(g)
    for p in g.players:
        for tail in ("round/ready", "round/unready"):
            r = g.post(p, tail, {})
            assert r.status_code == 409 and err(r) == "not_ready_stage", (tail, r.text)
    assert pos(g) == first and "roundReady" not in g.state(g.host)
    assert consent_rows(g) == [-1] * 5


def test_m_all_votes_close_immediately(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-vote")
    t0 = g.clock.now_ms()
    cul = g.culprit_id
    non = [g.char_of[p.id] for p in g.non_culprits()]
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = non[0]
    flows.cast_votes(g, plan, vote_round=1)
    s = g.state(g.host)
    assert s["room"]["status"] == "RESULT" and g.clock.now_ms() == t0


def test_m_abstain_counts_as_submitted_and_waits_for_the_rest(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-vote")
    for p in g.players[:4]:
        assert g.vote(p, None).status_code == 200
    s = g.state(g.host)
    assert s["room"]["status"] == "RUNNING" and s["vote"]["votedCount"] == 4
    assert g.vote(g.players[4], None).status_code == 200  # 마지막 기권 = 마지막 제출 → 즉시 마감 (전원 0표 동률 → 재토론)
    s = g.state(g.host)
    assert s["phase"]["stage"] == "revote_discussion"


def test_m_vote_cannot_be_forced_by_consent_mix(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-vote")
    cast = g.variant["cast"]
    p = g.players[0]
    me = g.char_of[p.id]
    assert g.vote(p, next(c for c in cast if c != me)).status_code == 200
    assert g.state(g.host)["room"]["status"] == "RUNNING"
    assert g.post(g.host, "round/ready", {}).status_code == 409


# ───────────────────────── (n) members 노출 ─────────────────────────

MEMBER_KEYS = {"characterId", "ready", "connected"}
RR_KEYS = {"you", "count", "total", "members"}


@pytest.mark.parametrize("size", SIZES)
def test_read_only_shares_total_and_self_across_ws_http_and_actions(syn_env, size):
    g = G.create(syn_env, "syn-location", size)
    phase = at(g, "r-read")["phase"]
    assert phase["nextType"] == g.scen["rounds"][phase["roundIndex"] + 1]["type"]
    assert phase["investigationCount"] == 0
    p = g.players[1]
    cm, ws = open_ws(syn_env, g.code, g.host.token)
    try:
        assert recv_state(ws)["roundReady"]["members"] == []
        r = consent(g, p, roundIndex=phase["roundIndex"])
        other = {"you": False, "total": size, "count": 1, "members": []}
        assert r.json()["state"]["roundReady"] == {**other, "you": True}
        assert recv_state(ws, lambda s: s["roundReady"]["count"] == 1)["roundReady"] == other
        for viewer in g.players:
            assert rr(g, viewer) == {**other, "you": viewer == p}
        assert unready(g, p, roundIndex=phase["roundIndex"]).status_code == 200
        assert recv_state(ws, lambda s: s["roundReady"]["count"] == 0)["roundReady"] == {**other, "count": 0}
    finally:
        close_ws(cm)


def test_clue_meeting_cancel_races_double_last_consent(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    phase = at(g, "r-talk1")["phase"]
    assert phase["nextType"] == "investigation" and phase["investigationCount"] == 1
    seq, index = pos(g)
    consent_all(g, g.players[:-1])
    out, errs = run_threads(3, lambda i: g.rawpost(
        g.players[-1] if i else g.host, "round/ready" if i else "round/unready", {"roundIndex": index}))
    assert not errs and all(o.status_code == 200 or (o.status_code == 409 and err(o) == "stale_round") for o in out)
    if pos(g) == (seq, index):
        assert rr(g, g.host)["you"] is False and rr(g, g.host)["count"] == 3
        assert consent(g, g.host, roundIndex=index).status_code == 200
    assert pos(g) == (seq + 1, index + 1)
    after = g.state(g.host)
    assert after["phase"]["investigationCount"] == 2
    assert after["roundReady"]["count"] == 0 and after["phase"]["roundId"] == "r-inv2"
    g.env.integrity()


def test_n_members_shape_and_identical_for_all_viewers(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    at(g, "r-intro")
    g.connect_all(g.players[:3])
    consent_all(g, [g.players[0], g.players[3]])
    views = {p.id: rr(g, p) for p in g.players}
    cast = set(g.variant["cast"])
    members_json = set()
    for p in g.players:
        v = views[p.id]
        assert set(v) == RR_KEYS
        assert isinstance(v["members"], list) and len(v["members"]) == 5
        for m in v["members"]:
            assert set(m) == MEMBER_KEYS
            assert isinstance(m["ready"], bool) and isinstance(m["connected"], bool)
        assert {m["characterId"] for m in v["members"]} == cast
        members_json.add(json.dumps(v["members"], sort_keys=False))
        assert v["you"] is (p in (g.players[0], g.players[3]))
        text = json.dumps(v, ensure_ascii=False)
        for q in g.players:
            assert q.id not in text and q.token not in text and q.nick not in text
    assert len(members_json) == 1  # 범인/비범인/모든 시점에서 동일 (you 만 다르다)
    cul, non = g.culprit, g.non_culprits()[0]
    assert views[cul.id]["members"] == views[non.id]["members"]
    ready_chars = {m["characterId"] for m in views[cul.id]["members"] if m["ready"]}
    assert ready_chars == {g.char_of[g.players[0].id], g.char_of[g.players[3].id]}
    assert {m["characterId"] for m in views[cul.id]["members"] if m["connected"]} == {g.char_of[p.id] for p in g.players[:3]}


def test_n_members_in_action_response_and_ws_have_same_shape(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    p = g.players[1]
    r = consent(g, p)
    x = r.json()["state"]["roundReady"]
    assert set(x) == RR_KEYS and all(set(m) == MEMBER_KEYS for m in x["members"])
    cm, ws = open_ws(syn_env, g.code, g.players[2].token)
    try:
        payload = recv_state(ws)
        y = payload["roundReady"]
        assert set(y) == RR_KEYS and all(set(m) == MEMBER_KEYS for m in y["members"])
    finally:
        close_ws(cm)


def test_n_other_rooms_isolated(syn_env):
    ga = G.create(syn_env, "syn-location", 5)
    gb = G.create(syn_env, "syn-location", 5)
    at_both(ga, gb, "r-intro")
    firstb = pos(gb)
    consent_all(ga, ga.players[:3])
    sb = gb.state(gb.host)
    assert sb["roundReady"]["count"] == 0 and sb["roundReady"]["total"] == 5
    assert len(sb["roundReady"]["members"]) == 5 and not any(m["ready"] for m in sb["roundReady"]["members"])
    assert pos(gb) == firstb
    consent_all(ga, ga.players[3:])  # A 가 진행해도 B 는 그대로
    assert ga.state(ga.host)["phase"]["roundId"] == "r-inv1"
    assert gb.state(gb.host)["phase"]["roundId"] == "r-intro" and pos(gb) == firstb


# ───────────────────────── (o) 다른 방 토큰 ─────────────────────────


def test_o_token_of_other_room_cannot_consent(syn_env):
    ga = G.create(syn_env, "syn-location", 4)
    gb = G.create(syn_env, "syn-location", 4)
    at_both(ga, gb, "r-intro")
    firstb = pos(gb)
    for p in ga.players:
        for tail in ("round/ready", "round/unready"):
            r = syn_env.client.post(f"/api/rooms/{gb.code}/{tail}", json={"requestId": rid(), "roundIndex": firstb[1]}, headers=p.h)
            assert r.status_code in (401, 403, 404), (tail, r.status_code)
            r = syn_env.client.post(f"/api/rooms/{gb.code}/{tail}", json={"requestId": rid(), "roundIndex": firstb[1]}, headers=p.h)
            assert r.status_code in (401, 403, 404)
    no_auth = syn_env.client.post(f"/api/rooms/{gb.code}/round/ready", json={"requestId": rid(), "roundIndex": firstb[1]})
    assert no_auth.status_code == 401
    assert pos(gb) == firstb and consent_rows(gb) == [-1] * 4
    assert gb.state(gb.host)["roundReady"]["count"] == 0
    # 방 A 의 상태에도 영향 없음
    assert consent_rows(ga) == [-1] * 4


# ───────────────────────── roundIndex 필수 (정책) ─────────────────────────


@pytest.mark.parametrize("tail", ["round/ready", "round/unready"])
def test_ri_missing_or_malformed_roundindex_is_422_and_state_unchanged(syn_env, tail):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    p = g.players[1]
    ri = first[1]
    consent(g, g.players[0])
    before = (consent_rows(g), g.row()["version"])
    url = f"/api/rooms/{g.code}/{tail}"
    for body in ({}, {"roundIndex": None}, {"roundIndex": str(ri)}, {"roundIndex": True}, {"roundIndex": False},
                 {"roundIndex": -1}, {"roundIndex": 65}, {"roundIndex": 10_000}, {"roundIndex": 1.5}, {"roundIndex": [ri]},
                 {"roundIndex": {"v": ri}}, {"roundIndex": "abc"}):
        r = g.client.post(url, json={"requestId": rid(), **body}, headers=p.h)
        assert r.status_code == 422, (tail, body, r.status_code, r.text)
    assert (consent_rows(g), g.row()["version"]) == before and pos(g) == first
    assert rr(g, p)["you"] is False


@pytest.mark.parametrize("tail", ["round/ready", "round/unready"])
def test_ri_mismatch_is_409_stale_round_state_unchanged(syn_env, tail):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    p = g.players[1]
    consent(g, g.players[0])
    before = (consent_rows(g), g.row()["version"])
    for bad in (first[1] - 1, first[1] + 1, 0, 64):
        if bad == first[1]:
            continue
        r = g.client.post(f"/api/rooms/{g.code}/{tail}", json={"requestId": rid(), "roundIndex": bad}, headers=p.h)
        assert r.status_code == 409 and err(r) == "stale_round", (tail, bad, r.text)
    assert (consent_rows(g), g.row()["version"]) == before and pos(g) == first


# ───────────────────────── 취소 ↔ 전원 동의 경합 ─────────────────────────


@pytest.mark.parametrize("trial", range(6))
def test_race_unready_vs_last_consent(syn_env, trial):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-talk1")  # 다음 라운드도 all_ready: 전환 뒤 지연 요청이 새 라운드에 새는지도 본다
    first = pos(g)
    ri = first[1]
    consent_all(g, g.players[:3])
    a, last = g.players[0], g.players[3]

    def fn(i):
        if i == 0:
            return g.rawpost(a, "round/unready", {"roundIndex": ri})
        return g.rawpost(last, "round/ready", {"roundIndex": ri})

    out, errs = run_threads(2, fn)
    assert not errs, errs
    assert all(o.status_code in (200, 409) for o in out), [(o.status_code, o.text[:80]) for o in out]
    if out[0].status_code == 409:
        assert err(out[0]) == "stale_round"  # 전환이 먼저였다
    seq, idx = pos(g)
    assert idx in (ri, ri + 1) and seq - first[0] == idx - ri  # 전환은 1회 이하
    if idx == ri + 1:
        # 전환 후 새 라운드의 동의는 0, 전환 전에 취소가 먼저였다면 전환이 없었을 것이다
        assert rr(g, g.host)["count"] == 0 and out[1].status_code == 200
    else:
        assert out[0].status_code == 200 and rr(g, g.host)["count"] == 3
        assert rr(g, a)["you"] is False and rr(g, last)["you"] is True  # 취소가 먼저 → 전환 없음
    g.env.integrity()
    assert g.count("shared_evidence", "AND evidence_id = 'ev-vault-receipt'") == (1 if idx == ri + 1 else 0)


def test_race_unready_vs_last_consent_serial_orders(syn_env):
    """두 순서를 직렬로 재현: (a) 취소 먼저 → 전환 없음, 재동의로 전환. (b) 전환 먼저 → 늦은 취소는 409 stale_round."""
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-talk1")
    first = pos(g)
    ri = first[1]
    consent_all(g, g.players[:3])
    assert unready(g, g.players[0], roundIndex=ri).status_code == 200
    assert consent(g, g.players[3], roundIndex=ri).status_code == 200
    assert pos(g) == first
    assert consent(g, g.players[0], roundIndex=ri).status_code == 200
    assert pos(g) == (first[0] + 1, ri + 1)
    r = unready(g, g.players[0], roundIndex=ri)
    assert r.status_code == 409 and err(r) == "stale_round"
    assert pos(g) == (first[0] + 1, ri + 1) and rr(g, g.host)["count"] == 0
    assert g.count("shared_evidence", "AND evidence_id = 'ev-vault-receipt'") == 1


# ───────────────────────── 동의 후에도 같은 라운드 행동 가능 ─────────────────────────


def test_actions_still_work_after_consenting_until_transition(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-inv2")  # 조사 + all_ready
    first = pos(g)
    p, q = g.players[0], g.players[1]
    assert consent(g, p).status_code == 200
    assert consent(g, q).status_code == 200
    ch = flows.round_charges(g, "r-inv2")
    assert ch >= 1
    r = g.inv(p, location="atrium")
    assert r.status_code == 200, r.text
    ready = r.json()["state"]["roundReady"]
    assert ready["you"] is False and ready["count"] == 1
    assert rr(g, q)["you"] is True and pos(g) == first
    assert consent(g, p).json()["duplicate"] is False
    assert rr(g, p)["you"] is True
    card = next(iter(g.state(p)["evidence"]["mine"]), None)
    assert card is not None
    r = g.share(p, card["ref"])
    assert r.status_code == 200
    assert card["ref"] in {c["ref"] for c in g.state(q)["evidence"]["shared"]}
    assert g.get(p, f"assets/evidence/{card['ref']}").status_code in (200, 404)
    rn = g.post(p, "me/notes", {"text": "SENTINEL_NOTE_AFTER_CONSENT", "baseRev": 0})
    assert rn.status_code == 200 and rn.json()["noteRev"] == 1
    assert g.post(p, "me/star", {"ref": card["ref"], "starred": True}).status_code == 200
    me = g.char_of[p.id]
    sus = next(c for c in g.variant["cast"] if c != me)
    assert g.post(p, "me/suspect", {"suspectId": sus}).status_code == 200
    b = g.board(p)
    assert b["suspectId"] == sus and b["noteRev"] == 1
    assert pos(g) == first and rr(g, p)["you"] is True  # 공유와 메모는 재동의를 취소하지 않는다
    # 취소 후 재동의
    assert unready(g, p).status_code == 200 and rr(g, p)["you"] is False
    assert g.inv(p, location="atrium").status_code == 200  # 취소 상태에서도 정상
    assert consent(g, p).json()["duplicate"] is False
    consent_all(g, g.players[2:])
    assert pos(g) == (first[0] + 1, first[1] + 1)


# ───────────────────────── 전원 동의 상태에서 일시정지 ─────────────────────────


def test_pause_after_full_consent_cannot_exist_and_pause_before_last(syn_env):
    """전원 동의는 같은 요청 안에서 즉시 전환되므로 '전원 동의인 채 정지'는 존재할 수 없다.
    마지막 한 명만 남기고 정지 → 409 paused, 재개 뒤 마지막 동의로 즉시 전환, 남은 시간도 정상 복원."""
    g = G.create(syn_env, "syn-location", 4)
    s = at(g, "r-intro")
    first = pos(g)
    consent_all(g, g.players[:3])
    remaining = s["phase"]["endsAt"] - g.clock.now_ms()
    assert g.post(g.host, "pause").status_code == 200
    assert g.state(g.host)["phase"]["pausedRemainingMs"] == remaining
    for tail in ("round/ready", "round/unready"):
        r = g.post(g.players[3], tail, {})
        assert r.status_code == 409 and err(r) == "paused"
    g.clock.advance(120_000)
    assert g.state(g.host)["phase"]["roundId"] == "r-intro"
    assert g.post(g.host, "resume").status_code == 200
    s2 = g.state(g.host)
    assert s2["phase"]["endsAt"] == g.clock.now_ms() + remaining and s2["roundReady"]["count"] == 3
    assert consent(g, g.players[3]).status_code == 200
    assert g.row()["round_index"] == first[1] + 1


def test_pause_when_everyone_but_host_consented_then_resume_then_timer(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    s = at(g, "r-intro")
    first = pos(g)
    consent_all(g, [p for p in g.players if p.id != g.host.id])
    assert g.post(g.host, "pause").status_code == 200
    assert consent(g, g.host).status_code == 409
    assert g.post(g.host, "resume").status_code == 200
    assert g.row()["round_index"] == first[1]
    g.step()  # 남은 시간이 다 되면 타이머로 전환
    assert g.row()["round_index"] == first[1] + 1


def test_pause_auto_resume_keeps_consent(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    at(g, "r-intro")
    first = pos(g)
    consent_all(g, g.players[:3])
    assert g.post(g.host, "pause").status_code == 200
    g.clock.advance(syn_env.settings.pause_max_sec * 1000 + 1)
    s = g.state(g.host)  # 자동 재개
    assert s["phase"]["paused"] is False and s["roundReady"]["count"] == 3
    assert g.row()["round_index"] == first[1]
    assert consent(g, g.players[3]).status_code == 200
    assert g.row()["round_index"] == first[1] + 1
