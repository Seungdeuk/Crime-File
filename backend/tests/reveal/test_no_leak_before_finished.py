"""결과 확정(FINISHED) 전에는 종료 후 공개용 데이터가 어떤 경로로도 나가지 않는다."""
import logging

import pytest
from fastapi.testclient import TestClient

from app.services.refs import evidence_ref
from tests.e2e.harness import ws_url
from tests.investigation.helpers import make_env

from .support import NEW_KEYS, SENT, build, cast_votes, env, finish, game, image_ids, tick

LATE = "PUBLICMARK_P6_LATE"
MC = {"r-read": "MC_READ", "r-brief": "MC_BRIEF", "r-intro": "MC_INTRO", "r-inv1": "MC_INV1", "r-talk1": "MC_TALK1",
      "r-inv2": "MC_INV2", "r-talk2": "MC_TALK2", "r-vote": "MC_VOTE"}
ORDER = list(MC)
PRIVATE_GETS = ("state", "me/role", "me/board", "preview")


def sweep(g, client, stage: str) -> None:
    """모든 참가자·모든 조회 경로·오류 응답·이미지 직접 요청을 훑는다."""
    texts = []
    for p in g.players:
        for tail in PRIVATE_GETS:
            texts.append((tail, g.get(p, tail).text))
        # 직접 API 요청·오류 응답
        texts.append(("bad-inv", g.post(p, "investigate", {"roundIndex": 0, "locationId": "nowhere"}).text))
        texts.append(("bad-share", g.post(p, "evidence/share", {"evidenceRef": "e" + "0" * 16}).text))
        for eid in image_ids(g):
            if eid in g.my_rows(p) or g.q("SELECT 1 FROM shared_evidence WHERE room_id = ? AND evidence_id = ?", g.room_id, eid):
                continue
            r = g.get(p, f"assets/evidence/{evidence_ref(g.ctx, g.room_id, eid)}")
            assert r.status_code == 404, (stage, eid, r.status_code)
    texts.append(("scenarios", client.get("/api/scenarios").text))
    texts.append(("scenario", client.get("/api/scenarios/syn-location").text))
    for name, t in texts:
        assert SENT not in t, f"leak at {stage} in {name}"
        for key in NEW_KEYS:
            assert key not in t, f"{key} at {stage} in {name}"


def test_every_stage_before_finished(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d, start=False)
        sweep(g, client, "lobby")
        for p in g.players:
            assert g.post(p, "ready", {"ready": True}).status_code == 200
        assert g.post(g.players[0], "start").status_code == 200
        for rid_ in ORDER:
            g.goto(rid_)
            if rid_ in ("r-inv1", "r-inv2"):
                assert g.post(g.players[0], "investigate", {"roundIndex": g.round_index(rid_), "locationId": "lab"}).status_code == 200
            sweep(g, client, rid_)
        g.goto("r-inv2")
        g.pause()
        sweep(g, client, "paused")
        g.unpause()

        g.goto("r-vote")
        cast_votes(g, split=True)  # 동률 → 재토론
        assert g.state(g.players[0])["phase"]["stage"] == "revote_discussion"
        sweep(g, client, "revote_discussion")
        tick(g, 11_000)
        assert g.state(g.players[0])["phase"]["stage"] == "revote"
        sweep(g, client, "revote")
        cast_votes(g)
        seen = []
        for _ in range(12):
            st = g.state(g.players[0])
            if st["room"]["status"] == "FINISHED":
                break
            seen.append(st["result"]["step"])
            sweep(g, client, f"result-{st['result']['step']}")
            tick(g, 1100)
        assert seen and st["room"]["status"] == "FINISHED"


def test_restart_before_finished_keeps_secrets_and_after_finished_reveals(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto("r-vote")
    app2, clock2 = make_env(tmp_path, d.parent, "p6")
    clock2._now = clock.now_ms()
    with TestClient(app2) as client2:
        g.client, g.app, g.ctx, g.clock = client2, app2, app2.state.ctx, clock2
        sweep(g, client2, "after-restart")
        finish(g)
        assert "evidenceRecord" in g.get(g.players[0], "state").text


def test_aborted_game_reveals_nothing(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto("r-talk2")
        with __import__("contextlib").closing(g.ctx.connect()) as c:
            c.execute("UPDATE rooms SET status = 'ABORTED', ends_at = NULL, version = version + 1 WHERE id = ?", (g.room_id,))
        sweep(g, client, "aborted")


def test_websocket_before_finished_and_logs(tmp_path, caplog):
    app, clock, d = env(tmp_path)
    caplog.set_level(logging.DEBUG)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto("r-vote")
        with client.websocket_connect(ws_url(g.code)) as ws:
            ws.send_json({"type": "auth", "token": g.players[1].token})
            msg = ws.receive_text()
            assert SENT not in msg and all(k not in msg for k in NEW_KEYS)
        finish(g)
        with client.websocket_connect(ws_url(g.code)) as ws:
            ws.send_json({"type": "auth", "token": g.players[1].token})
            msg = ws.receive_text()
            assert "evidenceRecord" in msg and SENT in msg
    assert SENT not in caplog.text


def test_other_room_and_anonymous_cannot_read(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        done = game(client, app, clock, d)
        other = game(client, app, clock, d)
        finish(done)
        ref = evidence_ref(done.ctx, done.room_id, image_ids(done)[0])
        url = f"/api/rooms/{done.code}/assets/evidence/{ref}"
        assert client.get(url).status_code == 401
        assert client.get(url, headers=other.players[0].h).status_code == 401
        assert client.get(f"/api/rooms/{done.code}/state", headers=other.players[0].h).status_code == 401
        # 끝나지 않은 방에서는 끝난 방의 ref 도, 그 방 자신의 ref 도 열리지 않는다
        assert other.get(other.players[0], f"assets/evidence/{ref}").status_code == 404
        own = evidence_ref(other.ctx, other.room_id, image_ids(other)[0])
        assert other.get(other.players[0], f"assets/evidence/{own}").status_code == 404
        assert SENT not in other.get(other.players[0], "state").text


@pytest.mark.parametrize("upto", ORDER)
def test_case_file_has_no_future_round(tmp_path, upto):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto(upto)
        st = g.state(g.players[2])
        cf = st["caseFile"]
        i = ORDER.index(upto)
        assert [r["roundIndex"] for r in cf["rounds"]] == list(range(i + 1))
        raw = g.get(g.players[2], "state").text
        for later in ORDER[i + 1:]:
            assert MC[later] not in raw, f"future MC {later} at {upto}"
        assert "PUBLICMARK_P6_FORENSIC_BODY" in raw
        assert (LATE in raw) == (i >= ORDER.index("r-inv2"))


def test_no_case_file_in_lobby(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d, start=False)
        st = g.state(g.players[0])
        assert "caseFile" not in st and "PUBLICMARK_P6" not in g.get(g.players[0], "state").text
