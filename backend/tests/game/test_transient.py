"""DB 잠금 중의 투표·증거 조사·공개: 503 뒤 같은 requestId 재시도가 한 번만 반영된다."""
import sqlite3

from .conftest import rid


def _locked_post(g, player, tail, body, key):
    g.ctx.busy_timeout_ms = 50
    lock = sqlite3.connect(g.ctx.settings.db_path, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    try:
        r = g.post(player, tail, body, request_id=key)
        assert r.status_code == 503 and r.json()["error"]["code"] == "server_busy", r.text
    finally:
        lock.execute("ROLLBACK")
        lock.close()
        g.ctx.busy_timeout_ms = 5000


def test_vote_retry_after_lock_counts_once(mkgame):
    g = mkgame(4)
    g.walk_to("r-vote")
    target = next(c for c in g.rv.cast if c != g.char(g.host))
    key = rid()
    _locked_post(g, g.host, "vote", {"target": target}, key)
    assert g.q("SELECT COUNT(*) FROM votes")[0][0] == 0
    first = g.post(g.host, "vote", {"target": target}, request_id=key)
    again = g.post(g.host, "vote", {"target": target}, request_id=key)
    other_key = g.post(g.host, "vote", {"target": target})  # 화면에서 다시 눌러 새 requestId 가 된 경우
    assert first.status_code == again.status_code == other_key.status_code == 200
    assert not first.json()["duplicate"] and again.json()["duplicate"] and other_key.json()["duplicate"]
    assert g.q("SELECT COUNT(*) FROM votes")[0][0] == 1


def test_investigate_and_share_retry_after_lock_apply_once(mkgame):
    g = mkgame(4)
    guard = 0
    while g.rv.rounds[g.row()["round_index"]].type.value != "investigation":
        g.to_deadline()
        guard += 1
        assert guard < 30
    inv = g.state(g.host)["investigation"]
    loc = inv["locations"][0]
    body = {"locationId": loc["id"]} if inv["mode"] == "location" else {"evidenceRef": loc["cards"][0]["ref"]}
    key = rid()
    _locked_post(g, g.host, "investigate", body, key)
    assert g.q("SELECT COUNT(*) FROM investigations")[0][0] == 0
    assert g.post(g.host, "investigate", body, request_id=key).json()["duplicate"] is False
    n = g.q("SELECT COUNT(*) FROM investigations")[0][0]
    assert n > 0
    assert g.post(g.host, "investigate", body, request_id=key).json()["duplicate"] is True
    assert g.q("SELECT COUNT(*) FROM investigations")[0][0] == n

    ref = g.state(g.host)["evidence"]["mine"][0]["ref"]
    skey = rid()
    _locked_post(g, g.host, "evidence/share", {"evidenceRef": ref}, skey)
    assert g.q("SELECT COUNT(*) FROM shared_evidence")[0][0] == 0
    assert g.post(g.host, "evidence/share", {"evidenceRef": ref}, request_id=skey).json()["duplicate"] is False
    assert g.post(g.host, "evidence/share", {"evidenceRef": ref}, request_id=skey).json()["duplicate"] is True
    assert g.q("SELECT COUNT(*) FROM shared_evidence")[0][0] == 1
