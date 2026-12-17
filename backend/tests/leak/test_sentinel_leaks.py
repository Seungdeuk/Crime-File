"""Sentinel leak tests: every private field of every variant carries a unique SENTINEL_* string.
Every REST response (body + headers, all viewers incl. host, anonymous, errors) and WS frame is scanned."""
import json
import sqlite3
import threading
import concurrent.futures as cf

import pytest

from .harness import (PHASE_KEYS, PLAYER_KEYS, ROLE_KEYS, ROOM_KEYS, STATE_KEYS, YOU_KEYS, SENT_RE, Rec, rid,
                      scan_keys, scan_record, ASSET_SENT, all_keys, shape_problems)

SIZES = [4, 5, 6]


def _hit_everything(g, rc, size):
    """Exercise every endpoint as every player and as anonymous (success + error paths)."""
    anon = None
    rc.get(anon, "/api/health")
    rc.get(anon, "/api/config")
    rc.get(anon, "/api/scenarios")
    rc.get(anon, f"/api/rooms/{g.code}/preview")
    rc.get(anon, "/api/rooms/ZZZZZZ/preview")
    for p in g.players:
        for tail in ("state", "me/role"):
            g.get(p, tail)
        g.get(p, "assets/evidence/ev-photo-shelf")
        g.get(p, "assets/evidence/ev-key-log")
        g.get(p, "assets/evidence/..%2F..%2Fscenario.json")
        g.get(p, "assets/evidence/%2e%2e")
        # error paths that carry request data
        g.post(p, "ready", {"ready": "yes"})                      # 422 invalid
        g.post(p, "ready", {"ready": True, "isHost": True})        # extra field
        g.post(p, "transfer-host", {"toPlayerId": "SENTINEL_echo_probe"})
        g.post(p, "start") if p is not g.host else None            # 403 for non-host
        g.post(p, "join", {"nickname": "SENTINEL_echo_probe"})
    # duplicate (idempotent replay) responses carry StateDTO
    rq = rid()
    for _ in range(2):
        g.post(g.host, "ready", {"ready": True}, request_id=rq)
    g.post(g.host, "ready", {"ready": False}, request_id=rq)      # 409 key reuse
    # unauthenticated
    for tail in ("state", "me/role"):
        rc.get(anon, g.url(tail))
        rc.get(anon, g.url(tail), headers={"Authorization": "Bearer nonsense"})
    rc.post(anon, g.url("ready"), {"requestId": rid(), "ready": True})
    rc.post(anon, g.url("join"), {"requestId": rid(), "nickname": "x" * 5})
    rc.post(anon, g.url("recover"), {"seatNo": 1, "recoveryCode": "AAAA-AAAA"})
    rc.call(anon, "POST", g.url("ready"), raw=b"{not json", headers={"Content-Type": "application/json"})
    rc.get(anon, "/api/nope")
    rc.get(anon, "/openapi.json")
    rc.get(anon, "/docs")
    # recovery flow for every player (token rotation)
    for p in g.players:
        out = g.post(p, "me/recovery-code")
        code = out.json()["recoveryCode"]
        r = rc.post(anon, g.url("recover"), {"seatNo": p.seat, "recoveryCode": code})
        assert r.status_code == 200, r.text
        p.token = r.json()["token"]
        g.get(p, "state")
        g.get(p, "me/role")
        rc.post(anon, g.url("recover"), {"seatNo": p.seat, "recoveryCode": code})   # replay -> fail
    # leave after start keeps seat
    g.post(g.players[-1], "leave")
    g.post(g.host, "transfer-host", {"toPlayerId": g.players[1].id})
    for p in g.players:
        g.get(p, "state")
        g.get(p, "me/role")


@pytest.mark.parametrize("size", SIZES)
def test_no_sentinel_or_forbidden_key_in_any_rest_response(rc, mk, reg, scen, size):
    g = mk(size)
    # pre-start: roles must be unavailable and nothing private around
    for p in g.players:
        assert g.get(p, "me/role").status_code == 409
        s = g.get(p, "state").json()
        assert "characterId" not in json.dumps(s) and "publicBio" not in json.dumps(s)
    g.start()
    _hit_everything(g, rc, size)
    problems = []
    for rec in rc.log:
        problems += scan_record(reg, rec, size)
        problems += scan_keys(rec)
    assert not problems, "\n".join(problems[:30])
    assert len(rc.log) > 60


@pytest.mark.parametrize("size", SIZES)
def test_positive_controls_owner_sees_own_role_sentinels(rc, mk, reg, size):
    """Prove the scan is not vacuous: each player's own role card contains all of their own sentinels."""
    g = mk(size, start=True)
    culprit = reg.culprit[size]
    seen_cids = set()
    for p in g.players:
        j = g.get(p, "me/role").json()
        blob = json.dumps(j, ensure_ascii=False)
        seen_cids.add(p.cid)
        want = {t.token for t in reg.toks.values()
                if t.owner == p.cid and t.variant in (None, size) and t.from_round is None
                and t.kind not in ("publicBio",)}
        assert want, p.cid
        for t in want:
            assert t in blob, f"{p.cid} cannot see own {t}"
        assert ("culpritBrief" in j) == (p.cid == culprit)
        assert "isCulprit" not in blob
        assert set(j) <= ROLE_KEYS
        # private update sentinels are NOT visible at round 0 even to the owner
        assert "SENTINEL_pu_" not in blob
    assert seen_cids == set(reg.cast[size])
    # culprit sentinel is reachable only by the culprit
    culprit_tok = f"SENTINEL_culpritBrief_{size}_{culprit}"
    holders = [p.cid for p in g.players if culprit_tok in json.dumps(g.get(p, "me/role").json(), ensure_ascii=False)]
    assert holders == [culprit]


def test_sentinels_really_present_in_loaded_scenario(app, reg):
    """The catalog must contain every planted sentinel (otherwise tests could pass vacuously)."""
    ctx = app.state.ctx
    pkg = next(p for p in ctx.catalog.packages if p.scenario and p.scenario.id == "ep00-lost-trophy")
    assert pkg.ok, [i for i in pkg.issues if i.level == "error"]
    dumped = {n: rv.model_dump_json() for n, rv in pkg.variants.items()}
    for t in reg.toks.values():
        for n, blob in dumped.items():
            if t.variant in (None, n) and not (t.variant is None and t.owner not in reg.cast[n]):
                assert t.token in blob or t.token in json.dumps(pkg.scenario.model_dump(), ensure_ascii=False), (n, t.token)


@pytest.mark.parametrize("size", SIZES)
def test_state_dto_has_only_contract_keys(rc, mk, size):
    g = mk(size, start=True)
    for p in g.players:
        s = g.get(p, "state").json()
        assert set(s) <= STATE_KEYS
        assert not shape_problems(s)
        assert set(s["room"]) <= ROOM_KEYS and set(s["you"]) <= YOU_KEYS and set(s["phase"]) <= PHASE_KEYS
        for q in s["players"]:
            assert set(q) <= PLAYER_KEYS
            assert set(q.get("publicRelations", [{}])[0] if q.get("publicRelations") else {}) <= {"to", "text"}
        # host has no extra read fields
        if s["you"]["isHost"]:
            assert set(s) <= STATE_KEYS


@pytest.mark.parametrize("size", [5])
def test_private_updates_hidden_until_round_and_only_for_owner(rc, mk, reg, app, size):
    """Phase 2 never leaves round 0; force a later round index directly in the DB and verify the filter."""
    g = mk(size, start=True)
    ctx = app.state.ctx
    from contextlib import closing
    # round index of vote round = 7 (everything opened); visible only to owners of the update
    with closing(ctx.connect()) as conn:
        # consistent vote-stage row (vote_round must be 1 whenever the round is the vote round; see report on build_vote)
        conn.execute("UPDATE rooms SET round_index = 7, vote_round = 1, sub = 'main', phase_seq = phase_seq + 1 WHERE code = ?", (g.code,))
    pu_owners = {t.owner for t in reg.toks.values() if t.kind == "pu_body" and t.variant == size}
    assert pu_owners
    for p in g.players:
        rec_before = len(rc.log)
        j = g.get(p, "me/role").json()
        blob = json.dumps(j, ensure_ascii=False)
        mine_pu = [t.token for t in reg.toks.values() if t.kind in ("pu_body", "pu_title") and t.owner == p.cid and t.variant == size]
        for t in mine_pu:
            assert t in blob, f"owner {p.cid} must see {t} after visibleFromRound"       # positive control
        others = [t.token for t in reg.toks.values() if t.kind in ("pu_body", "pu_title") and t.owner != p.cid and t.variant == size]
        for t in others:
            assert t not in blob
        assert not scan_record(reg, rc.log[-1], size, forced_round=7)
        g.get(p, "state")
        for rec in rc.log[rec_before:]:
            if rec.url.endswith("/state"):
                assert "SENTINEL_pu_" not in rec.text


def test_privateupdates_hidden_at_round_0_unit(app, reg, mk):
    """views.role directly: before the round, neither title nor body appear."""
    from contextlib import closing
    from app.views.role import build_role_card
    from app.views.state import build_state
    g = mk(5, start=True)
    ctx = app.state.ctx
    with closing(ctx.connect()) as conn:
        room = conn.execute("SELECT id FROM rooms WHERE code = ?", (g.code,)).fetchone()
        for p in g.players:
            for idx in (0, 1, 2, 3):
                conn.execute("UPDATE rooms SET round_index = ? WHERE id = ?", (idx, room["id"]))
                card = build_role_card(conn, ctx, room["id"], p.id)
                assert "SENTINEL_pu_" not in card.model_dump_json(), (p.cid, idx)
                st = build_state(conn, ctx, room["id"], p.id, connected=set())
                assert "SENTINEL_pu_" not in st.model_dump_json()
            conn.execute("UPDATE rooms SET round_index = 4 WHERE id = ?", (room["id"],))   # r-talk1: later (r-inv2) updates still hidden
            card = build_role_card(conn, ctx, room["id"], p.id)
            assert not any(k in card.model_dump_json() for k in ("runnerpanic", "hostworry", "regularworry", "SENTINEL_pu_title_4_host", "SENTINEL_pu_title_6_regular"))
            conn.execute("UPDATE rooms SET round_index = 7 WHERE id = ?", (room["id"],))
            card = build_role_card(conn, ctx, room["id"], p.id)
            owned = [t for t in reg.toks.values() if t.kind in ("pu_body", "pu_title") and t.owner == p.cid and t.variant == 5]
            assert all(t.token in card.model_dump_json() for t in owned)


@pytest.mark.parametrize("size", SIZES)
def test_database_holds_no_private_text_tokens_or_codes(rc, mk, reg, db_path, app, size):
    g = mk(size, start=True)
    issued = []
    for p in g.players:
        issued.append(p.token)
        out = g.post(p, "me/recovery-code").json()
        issued.append(out["recoveryCode"])
        issued.append(out["recoveryCode"].replace("-", ""))
        issued.append(p.token.split(".", 1)[1])
    g.post(g.host, "ready", {"ready": False})
    import glob
    blob = b""
    for f in glob.glob(db_path + "*"):
        blob += open(f, "rb").read()
    assert b"SENTINEL" not in blob, "private text persisted in SQLite"
    for s in issued:
        assert s.encode() not in blob, "plaintext token / recovery code persisted"
    for t in (ASSET_SENT,):
        assert t.encode() not in blob
    # idempotency table: no bodies / responses
    conn = sqlite3.connect(db_path)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(idempotency)")]
    assert set(cols) == {"scope", "request_id", "fingerprint", "status_code", "created_at"}
    dump = json.dumps([list(r) for r in conn.execute("SELECT * FROM idempotency")])
    assert "nickname" not in dump and "recoveryCode" not in dump
    for p in g.players:
        assert p.nick not in dump
    # events carry ids only
    ev = " ".join(r[0] for r in conn.execute("SELECT meta_json FROM events"))
    assert "SENTINEL" not in ev
    conn.close()


# ───────────────────────── WebSocket ─────────────────────────

def _recv(ws, timeout=5.0):
    with cf.ThreadPoolExecutor(1) as ex:
        fut = ex.submit(ws.receive_json)
        try:
            return fut.result(timeout=timeout)
        except cf.TimeoutError:
            raise AssertionError("no WS frame within timeout")


@pytest.mark.parametrize("size", [4, 6])
def test_ws_frames_leak_nothing(client, rc, mk, reg, size):
    from .harness import P
    g = mk(size)
    frames = []   # (player, frame_text, phase)
    socks = []
    ctxs = []
    try:
        for p in g.players:
            cm = client.websocket_connect(f"/api/rooms/{g.code}/ws")
            ws = cm.__enter__()
            ctxs.append(cm)
            ws.send_json({"type": "auth", "token": p.token})
            f = _recv(ws)
            assert f["type"] == "state"
            frames.append((p, json.dumps(f, ensure_ascii=False), "pre"))
            socks.append((p, ws))
        for p in g.players:
            assert g.post(p, "ready", {"ready": True}).status_code == 200
        rc.phase = "post"
        assert g.post(g.host, "start").status_code == 200
        for p in g.players:
            p.cid = g.get(p, "state").json()["you"]["characterId"]
        for p, ws in socks:
            last = None
            for _ in range(40):
                try:
                    f = _recv(ws, timeout=1.5)
                except AssertionError:
                    break
                frames.append((p, json.dumps(f, ensure_ascii=False), "post"))
                last = f
                if f.get("type") == "state" and f["payload"]["room"]["status"] == "RUNNING":
                    break
            assert last is not None and last["payload"]["room"]["status"] == "RUNNING"
            assert last["payload"]["you"]["characterId"] == p.cid
    finally:
        for cm in reversed(ctxs):
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass
    problems = []
    for p, text, phase in frames:
        rec = Rec(p, "WS", f"/api/rooms/{g.code}/ws", 200, {}, text, text.encode(), phase)
        problems += scan_record(reg, rec, size)
        # WS state frames follow the state allowance
        for k, path in all_keys(json.loads(text)):
            if k in ("tags", "pointsTo", "hash", "isCulprit", "culpritBrief", "solution", "secrets", "knownFacts", "asset"):
                problems.append(f"WS frame key {path} for {p.cid}")
        if phase == "pre":
            assert "characterId" not in text
    assert not problems, "\n".join(problems[:20])
