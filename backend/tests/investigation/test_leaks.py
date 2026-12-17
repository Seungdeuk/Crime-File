"""센티널·비노출 검사: 증거 kind/tags/pointsTo/내부 ID/파일 경로/남의 증거가 어떤 플레이어의 응답에도 없다."""
import json
import re
from contextlib import closing

from .helpers import rid

FORBIDDEN_KEYS = {"kind", "tags", "pointsTo", "mandatory", "mandatoryRevealBy", "availableRounds", "asset", "evidenceId",
                  "evidence_id", "solution", "isCulprit", "secrets", "knownFacts", "culpritBrief", "sharedBy", "shared_by",
                  "playerId_of_sharer", "createdAt", "hash", "scenarioHash"}
SENT = re.compile(r"SENTINEL_EV[A-Z]*_V\d_[A-Z0-9_]+")
HIDDEN_WORDS = ("decisive", "red_herring", "macguffin", "connective", "narrative", "alibi", "pointsTo")


def keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from keys(v)


def ev_sentinels(g):
    """증거 ID -> 그 증거 본문에 심은 센티널."""
    out = {}
    for e in g.variant["evidence"]:
        out[e["id"]] = set(SENT.findall(json.dumps(e, ensure_ascii=False)))
    return out


def viewable_ids(g, p):
    mine = {r["evidence_id"] for r in g.q("SELECT evidence_id FROM investigations WHERE player_id = ?", p.id)}
    shared = {r["evidence_id"] for r in g.q("SELECT evidence_id FROM shared_evidence WHERE room_id = ?", g.room_id)}
    return mine | shared


def check_state(g, p, st):
    blob = json.dumps(st, ensure_ascii=False)
    assert not set(keys(st)) & FORBIDDEN_KEYS, set(keys(st)) & FORBIDDEN_KEYS
    sent = ev_sentinels(g)
    allowed = viewable_ids(g, p)
    found = set(SENT.findall(blob))
    expected = set().union(*(sent[i] for i in allowed)) if allowed else set()
    assert found == expected, (found ^ expected)
    for eid in sent:
        assert eid not in blob, eid
    for other_p in g.players:
        if other_p.id != p.id:
            assert other_p.token not in blob
    for w in HIDDEN_WORDS:
        assert f'"{w}"' not in blob and w.replace("_", "") + "-" not in blob, w  # 값(정확히 일치)·ID 조각으로 노출되지 않는다
    for frag in ("private/", "public/", ".png", "SENTINEL_KEYEXPL", "SENTINEL_MOTIVE", "SENTINEL_ENDING",
                 "SENTINEL_CULPRITBRIEF"):
        assert frag not in blob, frag


def test_state_never_leaks_across_the_whole_game(syn):
    g = syn
    a, b, c = g.players[1:4]
    plan = [("r-read", []), ("r-brief", []), ("r-inv1", [(a, "atrium"), (b, "lab"), (c, "vault"), (a, "garden")]),
            ("r-talk1", "share"), ("r-inv2", [(a, "lab"), (b, "roof")]), ("r-talk2", "share2"), ("r-vote", [])]
    for rnd, acts in plan:
        g.goto(rnd)
        if acts == "share":
            for p in (a, b):
                mine = g.state(p)["evidence"]["mine"]
                if mine:
                    assert g.share(p, mine[0]["ref"]).status_code == 200
        elif acts == "share2":
            mine = g.state(a)["evidence"]["mine"]
            assert g.share(a, mine[-1]["ref"]).status_code == 200
        else:
            for p, loc in acts:
                assert g.inv(p, loc).status_code in (200, 409)
        for p in g.players:
            check_state(g, p, g.state(p))


def test_state_before_any_investigation_has_no_evidence_text(syn):
    g = syn
    for rnd in ("r-read", "r-inv1", "r-talk1", "r-inv2"):
        g.goto(rnd)
        for p in g.players:
            blob = json.dumps(g.state(p), ensure_ascii=False)
            assert "SENTINEL_EV" not in blob
            for e in g.variant["evidence"]:
                assert e["title"] not in blob


def test_error_bodies_do_not_reveal_hidden_things(syn):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    outs = []
    for loc in ("roof", "nope", "vault-secret"):
        outs.append(g.inv(p, loc))
    outs.append(g.share(p, g.ref("ev-smoking-gun")))
    outs.append(g.share(p, "e" + "f" * 16))
    for r in outs:
        assert r.status_code == 404
        assert r.json() == {"error": {"code": "not_found", "message": "찾을 수 없습니다."}}
    for r in [g.inv(p, "atrium"), g.inv(p, "lab"), g.inv(p, "garden")]:
        blob = r.text
        assert not any(e["id"] in blob for e in g.variant["evidence"])
        if r.status_code == 409:
            assert r.json()["error"]["code"] == "no_charges"
            assert "atrium" not in blob and "garden" not in blob


def test_events_and_logs_have_no_evidence_ids(syn, caplog):
    g = syn
    g.goto("r-inv1")
    p = g.players[0]
    g.inv(p, "atrium")
    ref = g.state(p)["evidence"]["mine"][0]["ref"]
    g.share(p, ref)
    g.inv(p, "garden")
    g.inv(p, "vault")  # no_charges
    events = json.dumps(g.q("SELECT type, meta_json FROM events WHERE room_id = ?", g.room_id))
    assert "investigated" in events and "evidence_shared" in events
    for e in g.variant["evidence"]:
        assert e["id"] not in events
    assert ref not in events
    assert ref not in caplog.text and not any(e["id"] in caplog.text for e in g.variant["evidence"])


def test_ep00_state_has_no_internal_ids_or_kinds(ep):
    g = ep
    p = g.players[0]
    for rnd in ("r-inv1", "r-talk1", "r-inv2"):
        g.goto(rnd)
        if rnd != "r-talk1":
            ids = [e["id"] for e in g.variant["evidence"] if rnd in e["availableRounds"]]
            g.inv(p, ref=g.ref(ids[0]))
            g.inv(p, ref=g.ref(ids[-1]))
        for q in g.players:
            blob = json.dumps(g.state(q), ensure_ascii=False)
            assert not set(keys(json.loads(blob))) & FORBIDDEN_KEYS
            for e in g.variant["evidence"]:
                assert e["id"] not in blob
            for frag in ("private/", ".png", "ep00-photo", "pointsTo", "mandatory"):
                assert frag not in blob
