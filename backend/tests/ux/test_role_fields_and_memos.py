"""역할의 새 필드는 본인에게만, 증거 메모는 본인의 열람 가능한 증거에만 (Phase 7)."""
import logging

import pytest
from fastapi.testclient import TestClient

from app.services.refs import evidence_ref
from tests.e2e.harness import ws_url
from tests.reveal.support import finish

from .support import ROLE_KEYS_P7, env, game

MARK = "ROLEMARK_P7_"


def _cid(g, p) -> str:
    return g.state(p)["you"]["characterId"]


def _own_only(text: str, size: int, cid: str, where) -> None:
    assert text.count(MARK) == text.count(f"{MARK}{size}_{cid}_"), where


def _sweep(g, size: int) -> None:
    for p in g.players:
        cid = _cid(g, p)
        role = g.get(p, "me/role")
        assert role.status_code == 200
        body = role.json()
        assert set(ROLE_KEYS_P7) <= set(body)
        assert body["timeline"][0]["time"] == "리허설 직후"
        _own_only(role.text, size, cid, "me/role")
        for tail in ("state", "me/board", "preview"):
            assert MARK not in g.get(p, tail).text, tail


@pytest.mark.parametrize("size", [4, 5, 6])
def test_role_fields_reach_only_their_owner_at_every_stage(tmp_path, size):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d, size, start=False)
        for p in g.players:
            r = g.get(p, "me/role")
            assert r.status_code == 409 and MARK not in r.text
        for p in g.players:
            assert g.post(p, "ready", {"ready": True}).status_code == 200
        assert g.post(g.players[0], "start").status_code == 200
        _sweep(g, size)
        with client.websocket_connect(ws_url(g.code)) as ws:
            ws.send_json({"type": "auth", "token": g.players[1].token})
            assert MARK not in ws.receive_text()
        assert MARK not in client.get("/api/scenarios/syn-location").text
        g.goto("r-talk1")
        _sweep(g, size)
        finish(g)
        _sweep(g, size)  # 종료 후에도 남의 대본은 자동 공개하지 않는다


def test_role_fields_absent_without_them_and_logs_clean(tmp_path, caplog):
    app, clock, d = env(tmp_path)
    caplog.set_level(logging.DEBUG)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        _sweep(g, 5)
    assert MARK not in caplog.text


def test_round_count_and_presentation(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        ph = g.state(g.players[0])["phase"]
        assert ph["roundCount"] == 8 and 0 <= ph["roundIndex"] < 8
        assert "presentation" not in g.get(g.players[0], "state").text  # 아직 얻은 증거가 없다


def _memo(g, p, ref, text):
    return g.client.post(f"/api/rooms/{g.code}/me/evidence-memo", json={"ref": ref, "text": text}, headers=p.h)


def test_evidence_memo_is_private_and_needs_access(tmp_path):
    app, clock, d = env(tmp_path)
    with TestClient(app) as client:
        g = game(client, app, clock, d)
        g.goto("r-inv1")
        a, b = g.players[0], g.players[1]
        loc = g.state(a)["investigation"]["locations"][0]["id"]
        assert g.post(a, "investigate", {"locationId": loc}).status_code == 200
        ref = g.state(a)["evidence"]["mine"][0]["ref"]

        r = _memo(g, a, ref, "MEMOMARK 내 생각")
        assert r.status_code == 200, r.text
        assert r.json()["memos"] == [{"ref": ref, "text": "MEMOMARK 내 생각"}]
        for tail in ("state", "me/board"):
            assert "MEMOMARK" not in g.get(b, tail).text
        assert g.get(b, "me/board").json()["memos"] == []
        assert "MEMOMARK" not in g.get(a, "state").text

        # 열람 권한이 없는 증거(남의 것)와 없는 ref 는 같은 404
        assert _memo(g, b, ref, "x").status_code == 404
        assert _memo(g, a, "e" + "0" * 16, "x").status_code == 404
        unowned = evidence_ref(g.ctx, g.room_id, [e["id"] for e in g.variant["evidence"]
                                                  if e["id"] not in g.my_rows(a)][0])
        assert _memo(g, a, unowned, "x").status_code == 404

        # 공개된 뒤에는 남도 자기 메모를 쓸 수 있고 서로 보이지 않는다
        assert g.post(a, "evidence/share", {"evidenceRef": ref}).status_code == 200
        assert _memo(g, b, ref, "B의 메모").json()["memos"] == [{"ref": ref, "text": "B의 메모"}]
        assert g.get(a, "me/board").json()["memos"] == [{"ref": ref, "text": "MEMOMARK 내 생각"}]

        assert _memo(g, a, ref, "x" * 501).status_code == 400
        assert _memo(g, a, ref, "a\x00b").status_code == 400
        assert _memo(g, a, ref, "").json()["memos"] == []

        other = game(client, app, clock, d)
        assert _memo(other, other.players[0], ref, "x").status_code in (404, 409)
        assert client.post(f"/api/rooms/{g.code}/me/evidence-memo", json={"ref": ref, "text": "x"}).status_code == 401

        finish(g)
        r = _memo(g, a, ref, "늦은 메모")
        assert r.status_code == 409 and r.json()["error"]["code"] == "game_finished"
