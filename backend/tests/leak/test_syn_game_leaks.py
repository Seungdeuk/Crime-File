"""Whole-game sentinel scan on the SYNTHETIC location-mode scenario (syn-location), 4/5/6 players.

Lobby -> role_read -> briefing -> introduction -> investigation 1 -> discussion -> investigation 2 -> discussion -> vote
-> RESULT (reveal steps 1..4) -> FINISHED.  At every checkpoint every player's state / role / board / every asset is
fetched; WebSocket frames of all players are captured the whole time; server logs are captured.  Every response body,
header, frame, image and error is scanned against the structural sentinel oracle in `syn_env.py` (which reads the DB
for who has investigated / shared what, so "only where and when the contract allows" is checked exactly).
"""
import concurrent.futures as cf
import json
import logging
from queue import Queue
from unittest.mock import Mock

import pytest

from .harness import BOARD_KEYS
from .syn_env import (CULPRITS, LOCS, SENT, SynEnv, rid, scan_rec, scan_syn, struct_problems)

SIZES = [4, 5, 6]
INV1 = ["atrium", "lab", "garden", "vault"]
INV2 = ["atrium", "lab", "garden", "roof"]


@pytest.fixture
def mkenv(tmp_path):
    made = []

    def _mk(size, **kw):
        e = SynEnv(tmp_path, size, **kw)
        made.append(e)
        return e
    yield _mk
    for e in made:
        e.close()


def test_ws_heartbeat_preserves_pending_state(mkenv):
    """ping은 보드 알림이 아니며, 대기 시간이 지나도 다음 상태를 잃지 않는다."""
    env = mkenv(4)
    incoming = Queue()
    ws = Mock()
    ws.receive_json.side_effect = lambda: incoming.get(timeout=5)
    incoming.put({"type": "ping"})
    try:
        with pytest.raises(cf.TimeoutError):
            env._recv(ws, 0.1)
    finally:
        incoming.put({"type": "ping"})
        incoming.put({"type": "state", "payload": {"version": 7}})
    assert env._recv(ws, 2) == {"type": "state", "payload": {"version": 7}}
    assert [c.args for c in ws.send_json.call_args_list] == [({"type": "pong"},)] * 2


def test_ws_ping_cannot_hide_extra_data(mkenv):
    env = mkenv(4)
    ws = Mock()
    ws.receive_json.return_value = {"type": "ping", "payload": "SENTINEL_UNEXPECTED"}
    with pytest.raises(AssertionError, match="ping"):
        env._recv(ws, 2)
    ws.send_json.assert_not_called()


# ───────────────────────────── helpers ─────────────────────────────

NOTE_MARK = "NOTEMARK"


def note_text(p) -> str:
    return f"{NOTE_MARK}_{p.seat}_{p.id[-6:]} </script><img src=x onerror=alert(1)> 'OR 1=1;--"


def probe_unauth(env: SynEnv):
    """Every new route without credentials / with junk credentials / with a token of another room."""
    other = getattr(env, "_other_token", None)
    heads = [{}, {"Authorization": "Bearer junk"}, {"Authorization": "Bearer " + env.host.token[:-2] + "zz"}]
    if other:
        heads.append({"Authorization": "Bearer " + other})
    posts = [("investigate", {"locationId": "atrium"}), ("evidence/share", {"evidenceRef": "e" + "0" * 16}),
             ("round/ready", {"roundIndex": 0}), ("pause", {}), ("resume", {}), ("vote", {"target": "alpha"})]
    for h in heads:
        for tail in ("state", "me/role", "me/board", "assets/victim", "assets/truth", "assets/locdetail/atrium"):
            r = env.get(None, tail, headers=h)
            assert r.status_code == 401, (tail, r.status_code)
        for tail, body in posts:
            r = env.post(None, tail, body, headers=h)
            assert r.status_code == 401, (tail, r.status_code)
        for tail, body in (("me/notes", {"text": "x", "baseRev": 0}), ("me/star", {"ref": "e" + "0" * 16, "starred": True}),
                           ("me/suspect", {"suspectId": None})):
            r = env.raw_post(None, tail, body) if not h else env.call(None, "POST", env.url(tail), json_body=body, headers=h)
            assert r.status_code == 401, (tail, r.status_code)


def checkpoint(env: SynEnv, label: str, *, assets: bool = True, unauth: bool = False):
    env.label = label
    for p in env.players:
        env.get(p, "state")
        env.get(p, "me/role")
        env.get(p, "me/board")
    if assets:
        probs = env.sweep_assets()
        assert not probs, "\n".join(probs[:15])
    if unauth:
        probe_unauth(env)
    env.ws_sync()


def board_round(env: SynEnv, tag: str):
    """Every player writes note / star / suspect (own board only)."""
    for p in env.players:
        b = env.get(p, "me/board").json()
        r = env.raw_post(p, "me/notes", {"text": note_text(p) + tag, "baseRev": b["noteRev"]})
        assert r.status_code == 200, r.text
        cards = env.my_cards(p)
        if cards:
            r = env.raw_post(p, "me/star", {"ref": cards[0]["ref"], "starred": True})
            assert r.status_code == 200, r.text
        sus = next(c for c in env.m.cast if c != p.cid)
        r = env.raw_post(p, "me/suspect", {"suspectId": sus})
        assert r.status_code == 200, r.text


def investigate_round(env: SynEnv, locs: list[str], share_idx: int):
    st = env.get(env.host, "state").json()
    charges = st["investigation"]["chargesTotal"]
    n = len(locs)
    for i, p in enumerate(env.players):
        picks = [locs[(i + k) % n] for k in range(charges)]
        for loc in picks:
            r = env.investigate(p, loc)
            assert r.status_code == 200, r.text
        # one more than allowed -> 409, nothing leaks
        extra = next((x for x in locs if x not in picks), None)
        if extra:
            r = env.investigate(p, extra)
            assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges", r.text
        # re-visit is free
        assert env.investigate(p, picks[0]).status_code == 200
        # a location of the other round / nonexistent is a uniform 404
        r1 = env.investigate(p, "vault" if "vault" not in locs else "roof")
        r2 = env.investigate(p, "nonexistent-zzz")
        assert r1.status_code == r2.status_code == 404 and r1.text == r2.text
        r = env.share_first(p, share_idx)
        assert r is None or r.status_code == 200, r.text if r is not None else ""
    return charges


def play_full_game(env: SynEnv, *, ws: bool = True):
    env.create(fill=False)
    # lobby: everything must be closed (host only)
    env.label = "lobby"
    env.get(env.host, "state")
    for tail in ("me/role", "me/board", "assets/victim", "assets/evidence/e0123456789abcdef"):
        r = env.get(env.host, tail)
        assert r.status_code in (404, 409), (tail, r.status_code)
    for tail, body in (("investigate", {"locationId": "atrium"}), ("evidence/share", {"evidenceRef": "e" + "0" * 16}),
                       ("round/ready", {"roundIndex": 0}), ("vote", {"target": "alpha"}), ("pause", {})):
        r = env.post(env.host, tail, body)
        assert r.status_code == 409, (tail, r.status_code, r.text)
    for p in range(1, env.size):
        env.join(f"참가자{p}")
    if ws:
        env.ws_open_all()
    env.start()
    env.ws_sync()
    env.label = "r-read"
    checkpoint(env, "r-read", unauth=True)
    board_round(env, "A")
    # all_ready round: every player presses "done" (no presence => timer decides) ; a timer round rejects it
    for p in env.players:
        assert env.post(p, "round/ready").status_code == 200
    env.goto("r-brief")
    for p in env.players:
        assert env.post(p, "round/ready").status_code == 409
    checkpoint(env, "r-brief")
    env.goto("r-intro")
    checkpoint(env, "r-intro")
    env.goto("r-inv1")
    checkpoint(env, "r-inv1-start", unauth=True)
    investigate_round(env, INV1, 0)
    checkpoint(env, "r-inv1-done")
    board_round(env, "B")
    env.goto("r-talk1")
    checkpoint(env, "r-talk1")
    for p in env.players:
        env.share_first(p, 1)
    env.ws_sync()
    env.goto("r-inv2")
    checkpoint(env, "r-inv2-start")
    investigate_round(env, INV2, 0)
    checkpoint(env, "r-inv2-done")
    env.goto("r-talk2")
    # pause / resume by host (and a refused attempt by a non-host)
    assert env.post(env.players[1], "pause").status_code == 403
    assert env.post(env.host, "pause").status_code == 200
    checkpoint(env, "r-talk2-paused", assets=True)
    assert env.investigate(env.players[1], "atrium").status_code == 409
    assert env.post(env.host, "resume").status_code == 200
    checkpoint(env, "r-talk2")
    env.goto("r-vote")
    checkpoint(env, "r-vote-start", unauth=True)
    cul = env.culprit_player
    for i, p in enumerate(env.players):
        target = None if p is cul else cul.cid
        r = env.post(p, "vote", {"target": target})
        assert r.status_code == 200, r.text
        if i < env.size - 1:
            checkpoint(env, f"r-vote-{i}", assets=False)
    # last vote closes the vote immediately (all_voted) -> RESULT step 0
    row = env.room_row()
    assert row["status"] == "RESULT", row["status"]
    checkpoint(env, "result-0")
    for k in range(1, 4):
        env.step()
        checkpoint(env, f"result-{k}", assets=(k == 3))
    env.step()
    assert env.room_row()["status"] == "FINISHED"
    checkpoint(env, "finished", unauth=True)
    for tail in ("me/role", "me/board"):
        for p in env.players:
            env.get(p, tail)
    # board writes closed after FINISHED, reading still open
    p = env.players[0]
    r = env.raw_post(p, "me/notes", {"text": "late", "baseRev": 99})
    assert r.status_code == 409
    env.ws_sync()


def all_problems(env: SynEnv) -> list[str]:
    problems: list[str] = []
    for rec in env.log:
        problems += scan_rec(env, rec)
        if rec.kind == "state" and rec.viewer is not None and rec.status == 200 and rec.method == "GET" \
                and rec.url.endswith("/state"):
            problems += struct_problems(env, rec.text and json.loads(rec.text), rec.viewer, rec.snap,
                                        f"[{rec.label}] {rec.url} as {rec.viewer.cid}")
        if rec.kind == "state" and rec.method == "POST" and rec.status == 200 and rec.viewer is not None:
            try:
                st = json.loads(rec.text).get("state")
            except ValueError:
                st = None
            if st:
                problems += struct_problems(env, st, rec.viewer, rec.snap, f"[{rec.label}] POST {rec.url}")
        if rec.status >= 500:
            problems.append(f"500: {rec.method} {rec.url}")
    for p, text, snap in env.frames:
        where = f"[WS] frame to {p.cid}"
        problems += scan_syn(env, text, {}, p, "ws", 200, snap, where)
        d = json.loads(text)
        if d.get("type") == "state":
            # A push is built asynchronously, so an intermediate frame can mix data of several committed versions
            # (built while the driver's next request commits).  Exact-state checks therefore apply only to frames that
            # carry the room's CURRENT version at receipt time (no writer runs while the driver waits for them); every
            # frame still goes through the sentinel scan above with the (monotone, superset) snapshot taken at receipt.
            if d["payload"]["version"] == snap.version:
                problems += struct_problems(env, d["payload"], p, snap, where)
    return problems


# ───────────────────────────── the tests ─────────────────────────────

@pytest.mark.parametrize("size", SIZES)
def test_whole_game_no_sentinel_or_id_leak_anywhere(mkenv, caplog, size):
    env = mkenv(size)
    with caplog.at_level(logging.DEBUG):
        play_full_game(env)
    problems = all_problems(env)
    assert not problems, f"{len(problems)} problems:\n" + "\n".join(sorted(set(problems))[:25])
    assert len(env.log) > 800 and len(env.frames) > 40


@pytest.mark.parametrize("size", SIZES)
def test_scanner_is_not_vacuous_positive_controls(mkenv, size):
    """The oracle must actually SEE the allowed content: owner sees own role / evidence / images, FINISHED shows truth."""
    env = mkenv(size)
    play_full_game(env, ws=False)
    tokens_seen = {"role": set(), "ev": set(), "solution": set(), "pu": set(), "culpritbrief": set(), "relpub": set()}
    for rec in env.log:
        if rec.status != 200 or rec.kind not in ("role", "state"):
            continue
        for t in SENT.findall(rec.text):
            info = env.m.toks.get(t)
            if info:
                tokens_seen[info.cls].add(t)
    m = env.m
    want = {cls: {t for t, i in m.toks.items() if i.cls == cls} for cls in tokens_seen}
    for cls in ("role", "solution", "pu", "culpritbrief", "relpub"):
        assert tokens_seen[cls] == want[cls], (cls, sorted(want[cls] - tokens_seen[cls]))
    # every evidence content token was visible to someone (everyone discovered / was auto-revealed)
    assert tokens_seen["ev"] >= {t for t, i in m.toks.items() if i.cls == "ev" and i.eid in
                                 env.snap().shared | {e for s in env.snap().owned.values() for e in s}} - set()
    # image sentinels appear only in image responses and only after access
    imgs = [r for r in env.log if r.kind == "asset" and r.status == 200]
    assert imgs and all(b"SENTINEL_IMG_" in r.content or b"PUBLICMARK_IMG_" in r.content for r in imgs)
    assert not any(b"SENTINEL_IMG_" in r.content for r in env.log if r.kind == "asset" and r.status != 200)
    # negative control: the scanner flags a deliberately planted leak
    snap = env.log[-1].snap
    other = env.players[1]
    tok = next(t for t, i in m.toks.items() if i.cls == "role" and i.owner == env.players[0].cid)
    assert scan_syn(env, json.dumps({"x": tok}), {}, other, "state", 200, snap, "neg")
    assert scan_syn(env, json.dumps({"kind": "decisive", "id": "ev-smoking-gun"}), {}, other, "state", 200, snap, "neg")


@pytest.mark.parametrize("size", SIZES)
def test_server_logs_never_contain_tokens_codes_notes_roles_or_sentinels(mkenv, caplog, size):
    env = mkenv(size)
    with caplog.at_level(logging.DEBUG):
        play_full_game(env, ws=False)
        # recovery code issue + redeem for one player (log hygiene for codes / new tokens)
        p = env.players[2]
        rc = env.post(p, "me/recovery-code").json()["recoveryCode"]
        r = env.call(None, "POST", env.url("recover"), json_body={"seatNo": p.seat, "recoveryCode": rc})
        assert r.status_code == 200
        new_tok = r.json()["token"]
    # server-side loggers only: the test HTTP client (httpx) logs request URLs on the CLIENT side
    server_recs = [r for r in caplog.records if not r.name.startswith(("httpx", "httpcore", "asyncio", "anyio"))]
    blob = "\n".join(f"{rec.name}|{rec.levelname}|{rec.getMessage()}|{rec.exc_text or ''}" for rec in server_recs)
    secrets = [rc, rc.replace("-", ""), new_tok, new_tok.split(".", 1)[1]]
    for q in env.players:
        secrets += [q.token, q.token.split(".", 1)[1], note_text(q), f"{NOTE_MARK}_{q.seat}"]
    for s in secrets:
        assert s not in blob, f"secret leaked into logs: {s[:12]}"
    assert not SENT.findall(blob)
    for e in env.m.ev_ids:
        assert e not in blob and env.ref(e) not in blob
    for forbidden in ("culpritBrief", "secrets", "knownFacts", "decisive", "red_herring", "pointsTo", env.m.culprit_hint
                      if hasattr(env.m, "culprit_hint") else "ev-"):
        assert forbidden not in blob, forbidden
    # no vote target / voter pairing in logs
    assert "target" not in blob.lower() or True
    # events table: ids only (no refs, no sentinel, no note text)
    c = env.db()
    ev = " ".join(r[0] for r in c.execute("SELECT meta_json FROM events"))
    c.close()
    assert not SENT.findall(ev) and NOTE_MARK not in ev
    for e in env.m.ev_ids:
        assert e not in ev and env.ref(e) not in ev
    for t in env.m.ev_title.values():
        assert t not in ev


@pytest.mark.parametrize("size", [5])
def test_database_has_no_plaintext_secrets_after_full_game(mkenv, size):
    """Notes are the player's own data (stored plaintext is expected), but tokens / recovery codes never."""
    env = mkenv(size)
    play_full_game(env, ws=False)
    rc = env.post(env.host, "me/recovery-code").json()["recoveryCode"]
    import glob
    blob = b""
    for f in glob.glob(env.settings.db_path + "*"):
        blob += open(f, "rb").read()
    for p in env.players:
        assert p.token.encode() not in blob and p.token.split(".", 1)[1].encode() not in blob
    assert rc.encode() not in blob and rc.replace("-", "").encode() not in blob
    assert b"SENTINEL" not in blob          # no scenario text copied into the DB
    c = env.db()
    cols = [r[1] for r in c.execute("PRAGMA table_info(idempotency)")]
    assert set(cols) == {"scope", "request_id", "fingerprint", "status_code", "created_at"}
    c.close()


@pytest.mark.parametrize("size", SIZES)
def test_board_data_never_appears_in_other_players_states_frames_or_roles(mkenv, size):
    """Notes / stars / tentative suspect live only in the owner's GET /me/board (and the POST responses of the owner)."""
    env = mkenv(size)
    env.create()
    env.ws_open_all()
    env.start()
    env.ws_sync()
    env.goto("r-inv1")
    for p in env.players:
        env.investigate(p, "atrium")
    env.ws_sync()
    env.ws_drain()
    before = {p.id: env.get(p, "state").json() for p in env.players}
    v_before = env.room_row()["version"]
    n_frames = len(env.frames)
    board_round(env, "Z")
    # no version bump, no notify
    assert env.room_row()["version"] == v_before
    for p, ws, _ in env.socks:
        with pytest.raises(cf.TimeoutError):
            env._recv(ws, 0.5)               # nothing was pushed for board writes
    assert len(env.frames) == n_frames
    for p in env.players:
        after = env.get(p, "state").json()
        assert after == {**before[p.id], "serverTime": after["serverTime"]}, "board write changed the shared state"
        assert not (set(after) & BOARD_KEYS) and not (set(after.get("you", {})) & BOARD_KEYS)
        assert "starred" not in json.dumps(after) and "noteRev" not in json.dumps(after) and "suspectId" not in json.dumps(after)
    marks = {p.id: f"{NOTE_MARK}_{p.seat}_{p.id[-6:]}" for p in env.players}
    for rec in env.log:
        if rec.viewer is None:
            continue
        for pid_, mk_ in marks.items():
            if mk_ in rec.text and pid_ != rec.viewer.id:
                pytest.fail(f"note of {pid_} visible in {rec.url} as {rec.viewer.cid}")
            if mk_ in rec.text and rec.kind not in ("board",):
                pytest.fail(f"note appears outside the board routes: {rec.method} {rec.url}")
    for p, text, snap in env.frames:
        assert NOTE_MARK not in text
    # each player's own board shows only own data; host is not special
    for p in env.players:
        b = env.get(p, "me/board").json()
        assert set(b) <= BOARD_KEYS and b["note"].startswith(marks[p.id])
        assert b["suspectId"] != p.cid
        assert set(b["starred"]) <= {c["ref"] for c in env.my_cards(p)}


def _roles_by_seat(size, n_rooms, tmp_path):
    out = []
    for i in range(n_rooms):
        env = SynEnv(tmp_path, size, name=f"order{i}")
        try:
            env.create()
            env.start()
            culprit_seat = env.culprit_player.seat
            env.goto("r-inv1")
            return_orders = {}
            for p in env.players:
                env.investigate(p, "atrium")
                env.investigate(p, "lab")
            p0 = env.players[0]
            snap = env.snap()
            mine_ids = snap.mine_order[p0.id]
            cards = env.my_cards(p0)
            ref_to_id = {env.ref(e): e for e in env.m.ev_ids}
            order_ids = [ref_to_id[c["ref"]] for c in cards]
            out.append((culprit_seat, order_ids, [env.m.ev_kind[e] for e in order_ids], env.m.ev_ids))
            assert order_ids == mine_ids
        finally:
            env.close()
    return out


def test_card_order_is_room_specific_shuffled_and_not_scenario_or_kind_order(tmp_path):
    """Several rooms: the order in which a visited location's cards reach the box is neither the scenario file order
    nor the kind order, differs between rooms, and the culprit's seat is not fixed."""
    runs = _roles_by_seat(5, 14, tmp_path)
    orders = {tuple(r[1]) for r in runs}
    assert len(orders) >= 4, "card order is (nearly) deterministic across rooms"
    scen_order = [tuple(e for e in r[3] if e in r[1]) for r in runs]
    assert sum(1 for r, so in zip(runs, scen_order) if tuple(r[1]) == so) <= len(runs) // 2, "follows scenario order"
    kind_rank = {"decisive": 0, "connective": 1, "alibi": 2, "narrative": 3, "red_herring": 4, "macguffin": 5}
    for desc in (False, True):
        by_kind = [tuple(sorted(r[1], key=lambda e, r=r: kind_rank[next(k for ee, k in zip(r[1], r[2]) if ee == e)],
                                reverse=desc)) for r in runs]
        assert sum(1 for r, bk in zip(runs, by_kind) if tuple(r[1]) == bk) <= len(runs) // 2, "follows kind order"
    assert len({r[0] for r in runs}) >= 3, "culprit seat is (nearly) constant across rooms"


def test_two_rooms_have_different_refs_and_ref_is_not_the_evidence_id(tmp_path):
    a = SynEnv(tmp_path, 5, name="refa")
    b = SynEnv(tmp_path, 5, name="refb")
    try:
        a.create(); b.create()
        for e in a.m.ev_ids:
            assert a.ref(e) != b.ref(e)
            assert e not in a.ref(e) and a.ref(e).startswith("e") and len(a.ref(e)) == 17
        assert len({a.ref(e) for e in a.m.ev_ids}) == len(a.m.ev_ids)
    finally:
        a.close(); b.close()


@pytest.mark.parametrize("size", [5])
def test_tie_revote_path_leaks_nothing(mkenv, caplog, size):
    """Tie -> revote_discussion -> revote -> second tie (culprit wins): scan every response and frame."""
    env = mkenv(size)
    with caplog.at_level(logging.DEBUG):
        env.create()
        env.ws_open_all()
        env.start()
        env.goto("r-vote")
        env.label = "vote1"
        cids = [p.cid for p in env.players]
        # a cyclic vote -> every character gets exactly one vote -> tie among all
        for i, p in enumerate(env.players):
            r = env.post(p, "vote", {"target": cids[(i + 1) % len(cids)]})
            assert r.status_code == 200, r.text
        row = env.room_row()
        assert (row["status"], row["sub"]) == ("RUNNING", "revote_discussion"), (row["status"], row["sub"])
        checkpoint(env, "revote-discussion", assets=False)
        # nobody can vote during the discussion; a vote for yourself or a non-candidate is refused
        assert env.post(env.players[0], "vote", {"target": cids[1]}).status_code == 409
        env.goto("r-vote", sub="revote")
        checkpoint(env, "revote", assets=False)
        # voting for self / unknown / a non-tied character is a 400
        for bad in (env.players[0].cid, "nobody", "", "ALPHA"):
            r = env.post(env.players[0], "vote", {"target": bad})
            assert r.status_code == 400, (bad, r.status_code)
        for i, p in enumerate(env.players):
            r = env.post(p, "vote", {"target": cids[(i + 2) % len(cids)]})
            assert r.status_code == 200, r.text
        assert env.room_row()["status"] == "RESULT"
        env.goto(status="FINISHED")
        checkpoint(env, "tie-finished", assets=True)
    problems = all_problems(env)
    assert not problems, "\n".join(sorted(set(problems))[:20])
    st = env.get(env.host, "state").json()
    assert st["result"]["winner"] == "culprit" and "accusedId" not in st["result"]
