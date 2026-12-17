"""진행 시간 규칙과 응답 일관성: 한 번에 한 단계, 접속자 기준 all_ready, 전원 제출 즉시 마감, 행동 응답 = GET /state, 입력 검증."""
import json

import pytest

from . import flows
from .harness import G, SYN_ROOT, rid

HOUR = 3_600_000


def eff_duration(g: G, round_id: str) -> int:
    base = next(r for r in g.scen["rounds"] if r["id"] == round_id)["durationSec"]
    patch = (g.variant.get("roundPatches") or {}).get(round_id, {}).get("durationSec")
    return patch if patch is not None else base


def nm(s: dict) -> str:
    d = dict(s)
    d.pop("serverTime")
    return json.dumps(d, sort_keys=True, ensure_ascii=False)


def test_a_late_server_advances_one_stage_per_call_with_deadline_from_now(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-inv1")
    syn_env.clock.advance(10 * HOUR)  # 서버가 열 시간 늦음 (재시작·정지 등)
    s = g.state(g.players[0])  # ensure_current 는 한 번에 한 단계
    assert s["phase"]["roundId"] == "r-talk1"
    assert s["phase"]["endsAt"] == syn_env.clock.now_ms() + eff_duration(g, "r-talk1") * 1000  # 새 마감은 지금부터
    assert g.state(g.players[1])["phase"]["roundId"] == "r-talk1"
    assert g.row()["phase_seq"] > 0
    # 마감 직전 / 정각
    ends = s["phase"]["endsAt"]
    syn_env.clock._now = ends - 1
    assert g.state(g.players[0])["phase"]["roundId"] == "r-talk1"
    syn_env.clock._now = ends
    s = g.state(g.players[0])
    assert s["phase"]["roundId"] == "r-inv2" and s["phase"]["durationSec"] == eff_duration(g, "r-inv2")
    assert s["phase"]["endsAt"] == ends + eff_duration(g, "r-inv2") * 1000


@pytest.mark.parametrize("size", [4, 5, 6])
def test_every_round_deadline_matches_scenario_with_variant_patches(syn_env, size):
    g = G.create(syn_env, "syn-location", size)
    for rnd in g.scen["rounds"]:
        s = g.walk_to(rnd["id"])
        t0 = syn_env.clock.now_ms()
        ph = s["phase"]
        assert ph["durationSec"] == eff_duration(g, rnd["id"]) and ph["type"] == rnd["type"]
        assert ph["advanceMode"] == rnd.get("advance", {}).get("mode", "timer")
        assert ph["endsAt"] - t0 <= ph["durationSec"] * 1000 and ph["endsAt"] >= t0
        if rnd["id"] != "r-read":
            assert ph["endsAt"] == t0 + ph["durationSec"] * 1000  # 전환 직후라 정확히 now + duration


def test_all_ready_waits_for_every_seated_player_regardless_of_connection(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.connect_all(g.players[:4])  # 5번째는 접속 없음 (자동 동의 아님)
    for p in g.players[:4]:
        assert g.ready(p).status_code == 200
    assert g.state(g.players[0])["phase"]["roundId"] == "r-read"
    assert flows.rr_core(g.state(g.players[0])) == {"you": True, "count": 4, "total": 5}
    assert g.ready(g.players[4]).json()["state"]["phase"]["roundId"] == "r-brief"  # 오프라인이던 5번째가 REST 로 동의 -> 전원 동의
    # 새 라운드(r-intro, all_ready)에서: 미동의 한 명의 접속이 끊겨도(또는 붙어도) 조기 진행하지 않는다
    g.walk_to("r-intro")
    g.connect_all()
    for p in g.players[:4]:
        assert g.ready(p).status_code == 200
    assert g.state(g.players[0])["phase"]["roundId"] == "r-intro"
    g.connect_all(g.players[:4])  # 5번째 접속 종료
    assert g.state(g.players[0])["phase"]["roundId"] == "r-intro"
    g.disconnect_all()
    assert g.state(g.players[0])["phase"]["roundId"] == "r-intro"
    assert g.ready(g.players[4]).status_code == 200
    assert g.state(g.players[0])["phase"]["roundId"] == "r-inv1"


def test_vote_waits_for_every_seated_player_even_if_disconnected(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.walk_to("r-vote")
    g.disconnect_all()
    for p in g.players[:4]:
        assert g.vote(p, None).status_code == 200
    s = g.state(g.players[0])
    assert s["room"]["status"] == "RUNNING" and s["vote"]["votedCount"] == 4 and s["vote"]["total"] == 5
    st = g.vote(g.players[4], None).json()["state"]  # 전원 기권 = 전원 동률 -> 즉시 마감되어 재토론
    assert st["phase"]["stage"] == "revote_discussion" and "vote" not in st


def test_reveal_steps_follow_the_reveal_timer(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-vote")
    cul = g.culprit_id
    plan = {c: cul for c in g.variant["cast"] if c != cul}
    plan[cul] = g.char_of[g.non_culprits()[0].id]
    flows.cast_votes(g, plan, vote_round=1)
    step_ms = 1000  # syn: revealStepSec = 1
    ends = g.state(g.players[0])["phase"]["endsAt"]
    assert ends == syn_env.clock.now_ms() + step_ms
    for expect in (1, 2, 3, 4):
        s = g.state(g.players[0])
        assert s["result"]["step"] == expect
        syn_env.clock._now = s["phase"]["endsAt"] - 1
        assert g.state(g.players[0])["result"]["step"] == expect  # 마감 1ms 전
        syn_env.clock._now = s["phase"]["endsAt"]
        g.state(g.players[0])
    assert g.state(g.players[0])["room"]["status"] == "FINISHED"
    # 한참 지난 뒤에도 FINISHED 가 유지된다
    syn_env.clock.advance(HOUR)
    assert g.state(g.players[0])["room"]["status"] == "FINISHED"


def test_action_responses_equal_get_state(syn_env):
    g = G.create(syn_env, "syn-location", 5)
    g.connect_all()
    p = g.players[0]
    r = g.ready(p)
    assert nm(r.json()["state"]) == nm(g.state(p))
    g.walk_to("r-inv1")
    r = g.inv(p, location="atrium")
    assert nm(r.json()["state"]) == nm(g.state(p))
    ref = r.json()["state"]["evidence"]["mine"][0]["ref"]
    r = g.share(p, ref)
    assert nm(r.json()["state"]) == nm(g.state(p))
    r = g.post(g.host, "pause")
    assert nm(r.json()["state"]) == nm(g.state(g.host))
    r = g.post(g.host, "resume")
    assert nm(r.json()["state"]) == nm(g.state(g.host))
    g.walk_to("r-vote")
    r = g.vote(p, None)
    assert nm(r.json()["state"]) == nm(g.state(p))
    # 중복 응답(duplicate)도 같은 모양의 현재 상태를 돌려준다
    rq = rid()
    g.vote(g.players[1], None, request_id=rq)
    r = g.vote(g.players[1], None, request_id=rq)
    assert r.json()["duplicate"] is True and nm(r.json()["state"]) == nm(g.state(g.players[1]))


def test_request_id_is_scoped_per_player_and_input_validation(syn_env):
    g = G.create(syn_env, "syn-location", 4)
    g.walk_to("r-inv1")
    shared_id = rid()
    a, b = g.players[0], g.players[1]
    ra, rb = g.inv(a, location="atrium", request_id=shared_id), g.inv(b, location="atrium", request_id=shared_id)
    assert ra.status_code == 200 and rb.status_code == 200
    assert ra.json()["duplicate"] is False and rb.json()["duplicate"] is False  # 플레이어별 범위
    assert g.count("location_visits") == 2
    # 입력 검증
    for body, code in (({"locationId": "x" * 65}, 400), ({"locationId": 5}, 422), ({"locationId": "atrium", "extra": 1}, 422),
                       ({"locationId": ""}, 400)):
        r = g.post(a, "investigate", body)
        assert r.status_code == code, (body, r.status_code, r.text)
    assert g.client.post(f"/api/rooms/{g.code}/investigate", json={"locationId": "lab"}, headers=a.h).status_code == 422
    assert g.post(a, "investigate", {"locationId": "lab"}, request_id="not-a-uuid").status_code == 422
    assert g.client.post(f"/api/rooms/{g.code}/investigate", json={"requestId": rid(), "locationId": "lab"}).status_code == 401
    assert g.count("location_visits", "AND player_id = ?", a.id) == 1
    # 방 코드 대소문자·공백은 무시되지만 다른 방의 토큰은 거절
    r = g.client.get(f"/api/rooms/{g.code.lower()}/state", headers=a.h)
    assert r.status_code == 200


def test_no_secret_in_events_or_logs_over_a_whole_game(syn_env, caplog):
    import logging
    from tests.fixtures import syn as synmod
    caplog.set_level(logging.DEBUG)
    g = G.create(syn_env, "syn-location", 5)
    flows.play_syn(g, "tie_tie")
    metas = " ".join(r["meta_json"] for r in g.q("SELECT meta_json FROM events"))
    for frag in synmod.HIDDEN_ID_FRAGMENTS + synmod.EVIDENCE_IDS + ("SENTINEL_", "target"):
        assert frag not in metas, frag
    for rec in caplog.records:
        if rec.name.startswith("httpx"):
            continue
        msg = rec.getMessage()
        for frag in synmod.HIDDEN_ID_FRAGMENTS + synmod.EVIDENCE_IDS + ("SENTINEL_",):
            assert frag not in msg, (rec.name, frag)
        assert g.culprit_id not in msg or "culprit" not in msg
        for p in g.players:
            assert p.token not in msg
