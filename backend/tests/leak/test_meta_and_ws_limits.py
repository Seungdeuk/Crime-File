"""Meta-tests proving the scanners can fail, plus WS resource-limit probes."""
import json

import pytest

from .harness import P, Rec, scan_keys, scan_record


def _rec(viewer, url, text, phase="post", status=200, method="GET"):
    return Rec(viewer, method, url, status, {}, text, text.encode(), phase)


def test_scanner_flags_foreign_role_and_solution_sentinels(reg):
    me = P("p1", "t", 1, "n", cid="owner")
    other_secret = "SENTINEL_secrets_5_runnerup_0"
    own_secret = "SENTINEL_secrets_5_owner_0"
    assert other_secret in reg.toks and own_secret in reg.toks
    ok = _rec(me, "/api/rooms/AAAAAA/me/role", json.dumps({"secrets": [own_secret]}))
    assert scan_record(reg, ok, 5) == []
    bad = _rec(me, "/api/rooms/AAAAAA/me/role", json.dumps({"secrets": [own_secret, other_secret]}))
    assert scan_record(reg, bad, 5)
    for tok in ("SENTINEL_solution_motive_5", "SENTINEL_culpritBrief_5_runnerup", "SENTINEL_asset_file",
                "SENTINEL_evcontent_5_evkeylog", "SENTINEL_pu_body_5_owner_x"):
        assert scan_record(reg, _rec(me, "/api/rooms/AAAAAA/me/role", f'{{"x": "{tok}"}}'), 5), tok
    # own-state endpoint must not carry role secrets, even own ones
    assert scan_record(reg, _rec(me, "/api/rooms/AAAAAA/state", json.dumps({"x": own_secret})), 5)
    # pre-start nothing at all is allowed
    assert scan_record(reg, _rec(me, "/api/rooms/AAAAAA/state", "SENTINEL_publicBio_owner", phase="pre"), 5)
    # headers are scanned too
    r = _rec(me, "/api/rooms/AAAAAA/state", "{}")
    r.headers = {"x-leak": other_secret}
    assert scan_record(reg, r, 5)
    # original (non-sentinel) private text is caught
    orig = max(reg.private_strings[5]["*"] - reg.public_strings, key=lambda s: (len(s), s))  # deterministic, long enough for the scanner
    assert scan_record(reg, _rec(me, "/api/rooms/AAAAAA/state", json.dumps({"x": orig}, ensure_ascii=False)), 5)


def test_key_scanner_flags_forbidden_keys():
    me = P("p1", "t", 1, "n", cid="owner")
    for payload in ({"tags": {}}, {"a": {"pointsTo": []}}, {"hash": "x"}, {"isCulprit": False}, {"x": [{"asset": "p"}]},
                    {"culpritBrief": "x"}):
        assert scan_keys(_rec(me, "/api/rooms/AAAAAA/state", json.dumps(payload)))
    assert not scan_keys(_rec(me, "/api/rooms/AAAAAA/me/role", json.dumps({"culpritBrief": "x"})))


def test_ws_connection_count_per_player_is_capped(client, mk):
    g = mk(5, start=True)
    opened = []
    try:
        closed_early = False
        for i in range(25):
            cm = client.websocket_connect(f"/api/rooms/{g.code}/ws")
            ws = cm.__enter__()
            opened.append(cm)
            ws.send_json({"type": "auth", "token": g.host.token})
            m = ws.receive()
            if m["type"] == "websocket.close":
                closed_early = True
                break
        assert closed_early, "25 concurrent sockets for one player were all accepted"
    finally:
        for cm in reversed(opened):
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass
