"""FINISHED 이후의 전체 증거 기록·인물 비밀, 옵션이 꺼진 시나리오의 불변."""
import pytest
from fastapi.testclient import TestClient

from app.services.refs import evidence_ref

from .support import NEW_KEYS, SENT, all_evidence_ids, env, finish, game, image_ids


def _investigate(g, p, round_id, location):
    g.goto(round_id)
    r = g.post(p, "investigate", {"roundIndex": g.round_index(round_id), "locationId": location})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("size", [4, 5, 6])
def test_full_record_and_statuses(tmp_path, size):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d, size)
        a, b = g.players[0], g.players[1]
        _investigate(g, a, "r-inv1", "atrium")
        shared_id = "ev-atrium-note"
        assert g.post(a, "evidence/share", {"evidenceRef": g.ref(shared_id)}).status_code == 200
        # 자동 공개(영수증): r-talk1 을 떠날 때. 실제 전이로 처리한다.
        g.goto("r-talk1")
        g.clock.advance(3_600_001)
        g.state(a)
        finish(g)

        truth = g.state(b)["result"]["truth"]
        rec = truth["evidenceRecord"]
        total = len(all_evidence_ids(g))
        items = {i["ref"]: i for i in rec["items"]}
        assert rec["total"] == total == len(items)
        assert rec["found"] + rec["autoRevealed"] + rec["missed"] == total
        st = {eid: items[evidence_ref(g.ctx, g.room_id, eid)]["status"] for eid in all_evidence_ids(g)}
        assert st[shared_id] == "shared"
        assert st["ev-atrium-chat"] == "unshared"
        assert st["ev-vault-receipt"] == "auto"
        assert st["ev-roof-trinket"] == "missed"
        assert (rec["found"], rec["autoRevealed"]) == (4, 1)

        garden = items[evidence_ref(g.ctx, g.room_id, "ev-garden-memo")]
        assert garden["rounds"] == ["Investigation 1", "Investigation 2"] and garden["locationName"] == "Test Garden"
        trinket = items[evidence_ref(g.ctx, g.room_id, "ev-roof-trinket")]
        assert trinket["content"]["paragraphs"] and trinket["meaning"] == f"{SENT}_NOTE_ev-roof-trinket"
        assert trinket["category"] in ("decisive", "red_herring")
        assert all(link in items for i in rec["items"] for link in i["links"])
        assert any("explanation" in i for i in rec["items"])

        secrets = truth["characterSecrets"]
        assert [s["characterId"] for s in secrets] == g.variant["cast"]
        assert all(s["secrets"] == [f"{SENT}_SECRET_{s['characterId']}"] and s["motive"] for s in secrets)
        # 역할 대본 자체는 자동 공개하지 않는다
        raw = g.get(b, "state").text
        for cid, role in g.variant["roles"].items():
            if cid == g.state(b)["you"]["characterId"]:
                continue
            for line in role.get("secrets", []) + [role.get("culpritBrief") or "", role["whereabouts"]]:
                assert not line or line not in raw, f"role script of {cid} exposed"
        # 내부 필드
        for bad in ('"tags"', '"pointsTo"', '"mandatory', '"availableRounds"', '"evidenceId"'):
            assert bad not in raw

        for p in g.players:
            for eid in image_ids(g):
                r = g.get(p, f"assets/evidence/{evidence_ref(g.ctx, g.room_id, eid)}")
                assert r.status_code == 200 and r.headers["cache-control"] == "private, no-store"


def test_option_off_keeps_previous_behaviour(tmp_path):
    app, clock, d = env(tmp_path, reveal=False, secrets=False)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        finish(g)
        p = g.players[1]
        truth = g.state(p)["result"]["truth"]
        assert not any(k in truth for k in NEW_KEYS)
        assert SENT not in g.get(p, "state").text  # evidenceNotes 는 옵션이 꺼지면 표시되지 않는다
        for eid in image_ids(g):
            assert g.get(p, f"assets/evidence/{evidence_ref(g.ctx, g.room_id, eid)}").status_code == 404


def test_secrets_without_evidence_option(tmp_path):
    app, clock, d = env(tmp_path, reveal=False)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        finish(g)
        truth = g.state(g.players[1])["result"]["truth"]
        assert "characterSecrets" in truth and "evidenceRecord" not in truth
