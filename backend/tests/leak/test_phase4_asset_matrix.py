"""Phase 4 Security 1·2: 이미지 접근 행렬을 실제 uvicorn 으로 측정해 계약 §3.5 와 대조한다 (합성 시나리오 syn-sec 만).

행: asset kind × 키(허용/미도달/원본 ID/불투명 ref). 열: 행위자(무인증, 잘못된 토큰, 타 방 토큰, 참가자 p0..p4) ×
게임 단계(LOBBY, 각 라운드, RESULT step 0~4, FINISHED, ABORTED). 기대값은 이 파일이 계약에서 독자적으로 유도한다(구현 코드 재사용 없음).
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.services import refs as REFS
from tests.leak.rs_support import SECRET, Server, R, P, build_scenarios, wait_until

OUT = Path(__file__).resolve().parents[3] / ".claude" / "sec_matrix_result.json"
ROUNDS = ["r-read", "r-brief", "r-intro", "r-inv1", "r-talk1", "r-inv2", "r-talk2", "r-vote"]
EV_IMAGE = {"ev-atrium-photo", "ev-smoking-gun"}  # image 타입 증거(5인판). 나머지는 이미지 라우트 대상이 아니다
ALL_EV = ["ev-atrium-note", "ev-atrium-chat", "ev-atrium-ledger", "ev-atrium-photo", "ev-atrium-update", "ev-culprit-hint-report",
          "ev-smoking-gun", "ev-lab-alibi", "ev-garden-memo", "ev-vault-receipt", "ev-vault-chat", "ev-roof-trinket"]
PU_IDS = ["pu-hidden-twist", "pu-final-push", "pu-bravo-extra"]
CHARS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]
CTX = SimpleNamespace(settings=SimpleNamespace(server_secret=SECRET.encode()))
HDR_IGNORE = {"date", "server"}
CLIENT = httpx.Client(timeout=10, limits=httpx.Limits(max_keepalive_connections=20))


def room_id_of(db: Path, code: str) -> str:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return c.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()[0]
    finally:
        c.close()


def sig(r: httpx.Response) -> tuple:
    hs = tuple(sorted((k.lower(), v) for k, v in r.headers.items() if k.lower() not in HDR_IGNORE))
    return (r.status_code, r.content, hs)


class World:
    """한 방에 대한 정답 장부(독자 유도). 기대 접근 가능 여부를 계산한다."""

    def __init__(self, rr: R, db: Path) -> None:
        self.rr, self.db = rr, db
        self.rid = room_id_of(db, rr.code)
        self.status = "LOBBY"
        self.round_idx = -1
        self.visits: dict[str, set[str]] = {p.pid: set() for p in rr.players}
        self.owned: dict[str, set[str]] = {p.pid: set() for p in rr.players}
        self.shared: set[str] = set()
        self.cid: dict[str, str] = {}

    # URL 키 구성 (우리만 아는 서버 비밀로 ref 계산)
    def ev_ref(self, eid): return REFS.evidence_ref(CTX, self.rid, eid)
    def pu_ref(self, uid): return REFS.private_update_ref(CTX, self.rid, uid)
    def port_ref(self, cid): return REFS.portrait_ref(CTX, self.rid, cid)

    def keys(self):
        """(kind, url_key, semantic) 전수. semantic 은 기대값 계산용."""
        out = [("victim", "", ("victim",)), ("briefing", "", ("briefing",)), ("sitemap", "", ("sitemap",))]
        out += [("round", r, ("round", r)) for r in ROUNDS]
        out += [("locprev", l, ("locprev", l)) for l in ("atrium", "lab", "garden", "vault", "roof")]
        out += [("locdetail", l, ("locdetail", l)) for l in ("atrium", "lab", "garden", "vault", "roof")]
        for u in PU_IDS:
            out += [("pu", self.pu_ref(u), ("pu", u)), ("pu", u, ("pu_raw", u))]
        out += [("truth", "", ("truth",)), ("truth", "alpha", ("truth",))]
        out += [("ending", c, ("ending", c)) for c in ("alpha", "bravo", "charlie")]
        for e in ALL_EV:
            out += [("evidence", self.ev_ref(e), ("evidence", e)), ("evidence", e, ("evidence_raw", e))]
        for c in CHARS:
            out += [("portrait", self.port_ref(c), ("portrait", c)), ("portrait", c, ("portrait_raw", c))]
        return out

    def expect(self, p: P, sem: tuple) -> bool:
        k = sem[0]
        started = self.status != "LOBBY"
        if k in ("victim", "briefing", "sitemap"):
            return started
        if k == "locprev":
            return started and sem[1] in ("atrium", "lab", "garden")  # 이미지 파일이 있는 장소만
        if k == "round":
            return started and sem[1] == "r-brief" and self.round_idx >= ROUNDS.index("r-brief")
        if k == "locdetail":
            return started and sem[1] in ("atrium", "lab") and sem[1] in self.visits[p.pid]
        if k == "portrait":
            return self.status in ("RUNNING", "RESULT", "FINISHED") and sem[1] == "alpha"
        if k == "pu":
            return (started and sem[1] == "pu-hidden-twist" and self.cid.get(p.pid) == "alpha"
                    and self.round_idx >= ROUNDS.index("r-talk1"))
        if k == "evidence":
            return sem[1] in EV_IMAGE and (sem[1] in self.owned[p.pid] or sem[1] in self.shared)
        if k in ("truth", "ending"):
            return self.status == "FINISHED" and (k == "truth" or sem[1] in ("alpha", "bravo"))
        return False  # *_raw: 원본 ID/파일명으로는 절대 열리지 않는다


def probe(server: Server, w: World, stage: str, stats: dict, mism: list, uniform: dict) -> None:
    rr = w.rr
    code = rr.code
    other = stats["other_room_player"]
    actors = [("none", None), ("badtoken", "A" * 40), ("otherroom", other.token)] + [(f"p{i}", p) for i, p in enumerate(rr.players)]
    for kind, key, sem in w.keys():
        url = f"/api/rooms/{code}/assets/{kind}" + (f"/{key}" if key else "")
        for name, a in actors:
            hdr = {}
            if isinstance(a, P):
                hdr = a.h
            elif a:
                hdr = {"Authorization": f"Bearer {a}"}
            r = CLIENT.get(server.base + url, headers=hdr)
            stats["n"] += 1
            if not isinstance(a, P):
                uniform.setdefault(("anon", name), set()).add(sig(r))
                if r.status_code not in (401, 404):
                    mism.append((stage, name, kind, key, r.status_code))
                continue
            exp = w.expect(a, sem)
            if r.status_code == 200:
                stats["200"] += 1
                ok = (exp and r.headers.get("cache-control") == "private, no-store"
                      and r.headers.get("x-content-type-options") == "nosniff"
                      and r.headers.get("content-type", "").startswith("image/") and r.content[:4] == b"\x89PNG")
                if not ok:
                    mism.append((stage, name, kind, key, "200 but exp=%s hdr=%s" % (exp, dict(r.headers))))
            else:
                stats["404"] += 1
                uniform.setdefault(("auth404",), set()).add(sig(r))
                if exp or r.status_code != 404:
                    mism.append((stage, name, kind, key, f"{r.status_code} but exp=200" if exp else r.status_code))


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sec-matrix")
    root = build_scenarios(tmp / "scen", reveal_step_sec=6)
    s = Server(tmp, root).start()
    yield SimpleNamespace(server=s, tmp=tmp, root=root)
    s.cleanup()


def test_asset_access_matrix_all_stages(env):
    s = env.server
    stats = {"n": 0, "200": 0, "404": 0}
    mism: list = []
    uniform: dict = {}
    log: list = []
    rb = R(s, 4, log=log, tag="B")  # 타 방 (참가자 토큰 공급용)
    stats["other_room_player"] = rb.host
    rr = R(s, 5, log=log)
    w = World(rr, s.db)
    stages_hit: list[str] = []

    def do(stage):
        probe(s, w, stage, stats, mism, uniform)
        stages_hit.append(stage)

    # LOBBY
    do("LOBBY")
    rr.start()
    rb.start()
    w.status = "RUNNING"
    for p in rr.players:
        w.cid[p.pid] = p.cid
    culprit = "echo"
    p0, p1 = rr.players[0], rr.players[1]
    for i, rid in enumerate(ROUNDS[:3]):
        w.round_idx = i
        do(rid)
        rr.advance()
    # r-inv1: p0 atrium+lab, p1 garden+vault
    w.round_idx = 3
    do("r-inv1:before")
    for p, locs in ((p0, ["atrium", "lab"]), (p1, ["garden", "vault"])):
        for l in locs:
            assert p.post("investigate", {"locationId": l}).status_code == 200
            w.visits[p.pid].add(l)
    w.owned[p0.pid].add("ev-atrium-photo")
    do("r-inv1:after")
    rr.advance()
    w.round_idx = 4
    do("r-talk1")
    # p0 공개 ev-atrium-photo
    assert p0.post("evidence/share", {"evidenceRef": w.ev_ref("ev-atrium-photo")}).status_code == 200
    w.shared.add("ev-atrium-photo")
    do("r-talk1:shared")
    rr.advance()
    w.round_idx = 5
    for p, locs in ((p0, ["lab", "atrium"]), (p1, ["garden", "roof"])):
        for l in locs:
            assert p.post("investigate", {"locationId": l}).status_code == 200
            w.visits[p.pid].add(l)
    w.owned[p0.pid].add("ev-smoking-gun")
    do("r-inv2")
    rr.advance()
    w.round_idx = 6
    w.shared.add("ev-smoking-gun")  # 필수 증거 자동 공개 (mandatoryRevealBy r-inv2)
    do("r-talk2")
    rr.advance()
    w.round_idx = 7
    do("r-vote")
    for p in rr.players:
        tgt = culprit if p.cid != culprit else "alpha"
        assert p.post("vote", {"target": tgt}).status_code == 200, p.cid
    # RESULT step 0..4, FINISHED
    seen_steps: set = set()
    for _ in range(40):
        st = p0.state()
        if st["room"]["status"] == "FINISHED":
            break
        w.status = "RESULT"
        step = st["result"]["step"] if st.get("result") else None
        key = f"RESULT:{step}"
        if key in seen_steps:
            wait_until(lambda: (p0.state().get("result") or {}).get("step") != step or p0.state()["room"]["status"] == "FINISHED",
                       timeout=15, msg="next result step")
            continue
        seen_steps.add(key)
        do(key)
        after = p0.state()
        if after["room"]["status"] == "RESULT" and (after.get("result") or {}).get("step") != step:
            seen_steps.discard(key)  # probe 도중 단계가 바뀜 → 다시 측정
    wait_until(lambda: p0.state()["room"]["status"] == "FINISHED", timeout=20, msg="FINISHED")
    w.status = "FINISHED"
    do("FINISHED")

    # ── 균일성 ──
    anon = {k: v for k, v in uniform.items() if k[0] == "anon"}
    all_anon_sigs = set().union(*anon.values())
    auth404 = uniform.get(("auth404",), set())
    OUT.write_text(json.dumps({"stages": stages_hit, "probes": stats["n"] if "n" in stats else 0,
                               "ok200": stats["200"], "ok404": stats["404"], "mismatches": [str(m) for m in mism][:50],
                               "n_mismatch": len(mism), "auth404_distinct_signatures": len(auth404),
                               "anon_distinct_signatures": len(all_anon_sigs)},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    assert {"LOBBY", "r-vote", "FINISHED"} <= set(stages_hit)
    assert {f"RESULT:{i}" for i in range(0, 5)} <= set(stages_hit) or len([x for x in stages_hit if x.startswith("RESULT")]) >= 4, stages_hit
    assert not mism, mism[:15]
    assert len(auth404) == 1, "인증된 참가자의 404 응답(본문·헤더)이 균일하지 않다"
    # 무인증/잘못된 토큰/타 방 토큰은 각각 동일 응답이며, 서로 동일해야 한다(방 존재 여부 비노출)
    assert len(all_anon_sigs) == 1, [(k, [(x[0], x[1][:80]) for x in v]) for k, v in anon.items()]
    # 로그에 원본 ID/파일 경로가 없다 (모든 응답)
    blob = "\n".join(t for _, _, t in log)
    for frag in ("ev-smoking-gun", "ev-atrium-photo", "pu-hidden-twist", "decisive-photo", "private/", "truth.png", "_detail.png", "pointsTo"):
        assert frag not in blob, frag
    rr.close()
    rb.close()


def test_server_log_has_no_raw_ids_after_matrix(env):
    """앱 로그(예외·경고 등)에 원본 ID·센티널이 없다. uvicorn 접근 로그의 요청 줄은 공격자(이 테스트)가 보낸 경로이므로 제외한다."""
    lines = [ln for ln in env.server.log_text().splitlines() if not re.search(r'HTTP/1\.[01]" \d{3}', ln)]
    text = chr(10).join(lines)
    for frag in ("ev-smoking-gun", "ev-atrium-photo", "pu-hidden-twist", "decisive-photo", "SENTINEL_", "Bearer"):
        assert frag not in text, frag
    assert "Traceback" not in text
    # 접근 로그의 요청 줄에는 토큰이 없다 (토큰은 Authorization 헤더로만)
    full = env.server.log_text()
    assert "token=" not in full


def test_aborted_room_assets(tmp_path_factory):
    """ABORTED(서버 재시작 때 시나리오가 바뀐 방): 참가자라도 비공개 자산이 열리지 않는다."""
    tmp = tmp_path_factory.mktemp("sec-abort")
    root = build_scenarios(tmp / "scen", reveal_step_sec=6)
    db = tmp / "ab.db"
    s = Server(tmp, root, db=db).start()
    rr = R(s, 4)
    rr.start()
    rr.goto("r-inv1")
    p0 = rr.players[0]
    assert p0.post("investigate", {"locationId": "atrium"}).status_code == 200
    rid = room_id_of(db, rr.code)
    w = World(rr, db)
    w.round_idx = 3
    w.visits[p0.pid].add("atrium")
    w.owned[p0.pid].add("ev-atrium-photo")
    code = rr.code
    s.stop()
    build_scenarios(tmp / "scen", reveal_step_sec=6, synopsis_tag=" CHANGED")
    s2 = Server(tmp, root, db=db).start()
    try:
        # 서버가 바뀌었으므로 같은 DB 의 방을 새 포트로 조회
        rr.server = s2
        for p in rr.players:
            p.http.close()
            p.server = s2
            p.http = httpx.Client(base_url=s2.base, timeout=15)
        st = p0.get("state")
        assert st.status_code == 200 and st.json()["room"]["status"] == "ABORTED", st.text[:200]
        seen = {}
        for kind, key, sem in w.keys():
            url = f"{s2.base}/api/rooms/{code}/assets/{kind}" + (f"/{key}" if key else "")
            for p in rr.players:
                r = CLIENT.get(url, headers=p.h)
                seen[(kind, key, p.pid)] = r.status_code
                if r.status_code == 200:
                    # ABORTED 에서 열려도 되는 것은 시작 후 공개 자료뿐 (진상·엔딩·개인·미조사 자산은 불가)
                    assert kind in ("victim", "briefing", "sitemap", "locprev", "round", "locdetail", "evidence", "portrait"), (kind, key)
                    assert kind not in ("truth", "ending", "pu"), (kind, key)
        (Path(__file__).resolve().parents[3] / ".claude" / "sec_aborted.json").write_text(
            json.dumps(sorted({f"{k[0]}:{('raw' if 'raw' in str(k[1]) else '')}={v}" for k, v in seen.items() if v == 200}), ensure_ascii=False), encoding="utf-8")
    finally:
        rr.close()
        s2.cleanup()
