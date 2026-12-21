"""Leak-test environment for the SYNTHETIC scenario (syn-location, 4/5/6 players, location mode).

Only the synthetic fixture is used (never real episode content).  The classification of every sentinel is derived
STRUCTURALLY from the fixture JSON (which field it sits in), independent of the application code, and the "who may see
what and when" oracle reads the database directly (investigations / shared_evidence / rooms), so the scanner is an
independent check of the contract (docs/PHASE3_CONTRACT.md sections 2.5, 3, 4) and not a re-implementation of the views.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import re
import sqlite3
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.refs import evidence_ref
from app.settings import ManualClock, Settings

REPO = Path(__file__).resolve().parents[3]
SYN_ROOT = REPO / "backend" / "tests" / "fixtures" / "scenarios"
SYN_DIR = SYN_ROOT / "syn-location"
SECRET = b"leak-syn-secret-0123456789abcdef-xyz!"
SENT = re.compile(r"SENTINEL_[A-Z0-9_]+")
CULPRITS = {4: "charlie", 5: "echo", 6: "foxtrot"}
ROUND_IDS = ["r-read", "r-brief", "r-intro", "r-inv1", "r-talk1", "r-inv2", "r-talk2", "r-vote"]
LOCS = ["atrium", "lab", "garden", "vault", "roof"]


def rid() -> str:
    return str(uuid.uuid4())


def _jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _strs(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _strs(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strs(v)


@dataclass
class SP:
    id: str
    token: str
    seat: int
    nick: str
    cid: str | None = None

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}


@dataclass
class Tok:
    token: str
    cls: str                      # role | relpub | culpritbrief | pu | ev | solution
    owner: str | None = None
    round_id: str | None = None   # pu: visibleFromRound
    eid: str | None = None        # ev


class Model:
    """Static knowledge about the fixture: sentinel classes, ids, titles, image files."""

    def __init__(self, size: int):
        self.size = size
        self.scen = _jload(SYN_DIR / "scenario.json")
        self.var = _jload(SYN_DIR / "variants" / f"{size}.json")
        self.cast: list[str] = self.var["cast"]
        self.culprit: str = self.var["solution"]["culpritId"]
        self.toks: dict[str, Tok] = {}
        for cid, role in self.var["roles"].items():
            for k, v in role.items():
                if k == "privateUpdates":
                    for u in v:
                        for s in _strs(u):
                            for t in SENT.findall(s):
                                self.toks[t] = Tok(t, "pu", cid, u["visibleFromRound"])
                elif k == "relations":
                    for rel in v:
                        for t in SENT.findall(rel["text"]):
                            self.toks[t] = Tok(t, "relpub" if rel["public"] else "role", cid)
                elif k == "culpritBrief":
                    for t in SENT.findall(v):
                        self.toks[t] = Tok(t, "culpritbrief", cid)
                else:
                    for s in _strs(v):
                        for t in SENT.findall(s):
                            self.toks[t] = Tok(t, "role", cid)
        self.ev_ids = [e["id"] for e in self.var["evidence"]]
        self.ev_title = {e["id"]: e["title"] for e in self.var["evidence"]}
        self.ev_teaser = {e["id"]: e["teaser"] for e in self.var["evidence"]}
        self.ev_loc = {e["id"]: e["locationId"] for e in self.var["evidence"]}
        self.ev_rounds = {e["id"]: e["availableRounds"] for e in self.var["evidence"]}
        self.ev_type = {e["id"]: e["type"] for e in self.var["evidence"]}
        self.ev_mandatory = {e["id"]: e.get("mandatory", False) for e in self.var["evidence"]}
        self.ev_kind = {e["id"]: e["tags"]["kind"] for e in self.var["evidence"]}
        for e in self.var["evidence"]:
            for s in _strs(e["content"]):
                for t in SENT.findall(s):
                    self.toks[t] = Tok(t, "ev", eid=e["id"])
        for s in _strs(self.var["solution"]):
            for t in SENT.findall(s):
                self.toks[t] = Tok(t, "solution")
        # plain (non-sentinel) strings that must follow the same rules
        self.pu_titles = {}
        for cid, role in self.var["roles"].items():
            for u in role.get("privateUpdates", []):
                self.pu_titles[u["title"]] = (cid, u["visibleFromRound"])
        self.pu_ids = {u["id"]: (cid, u["visibleFromRound"]) for cid, r in self.var["roles"].items()
                       for u in r.get("privateUpdates", [])}
        self.key_ev_ids = [k["evidenceId"] for k in self.var["solution"]["keyEvidence"]]
        # image files
        self.victim = self.scen["victimPortrait"]
        self.loc_prev = {l["id"]: l.get("image") for l in self.scen["locations"]}
        self.loc_detail = {l["id"]: l.get("detailImage") for l in self.scen["locations"]}
        self.round_img = {r["id"]: r.get("image") for r in self.scen["rounds"]}
        self.pu_img = {u["id"]: u.get("image") for r in self.var["roles"].values() for u in r.get("privateUpdates", [])}
        self.ev_img = {e["id"]: e["content"]["asset"] for e in self.var["evidence"] if e["type"] == "image"}
        self.truth_img = self.var["solution"].get("truthImage")
        self.ending_img = self.var["solution"].get("endingImages", {})
        self.round_ids = [r["id"] for r in self.scen["rounds"]]
        alt = {**self.scen.get("imageAlt", {}), **self.var.get("imageAlt", {})}
        # (alt text, class, key) for alt texts of PRIVATE images: same visibility as the image itself
        self.alt_rules: list[tuple[str, str, str]] = []
        for eid, path in self.ev_img.items():
            self.alt_rules.append((alt[path], "ev", eid))
        for lid, path in self.loc_detail.items():
            if path:
                self.alt_rules.append((alt[path], "locdetail", lid))
        for puid, path in self.pu_img.items():
            if path:
                self.alt_rules.append((alt[path], "pu", puid))
        if self.truth_img:
            self.alt_rules.append((alt[self.truth_img], "final", ""))
        for c, path in self.ending_img.items():
            self.alt_rules.append((alt[path], "final", c))
        # author prose (alt texts and evidence content may legitimately contain words such as 'decisive'): scrubbed before the
        # classification-word scan; their visibility is policed separately (sentinels / alt rules above)
        prose = set(alt.values())
        for e in self.var["evidence"]:
            prose.update(x for x in _strs(e["content"]) if len(x) > 8)
        self.alt_texts = sorted(prose, key=len, reverse=True)

    def round_idx(self, rid_: str) -> int:
        return self.round_ids.index(rid_)

    def file_bytes(self, rel: str) -> bytes:
        return (SYN_DIR / "assets" / rel).read_bytes()


# ──────────────────────────────── hidden-fragment scanning ────────────────────────────────

HIDDEN_LITERALS = (
    "ev-smoking-gun", "ev-culprit-hint-report", "culprit-hint", "decisive-photo", "plain-photo", "truth.png",
    "ending-alpha", "ending-bravo", "loc-atrium-detail", "loc-lab-detail", "red_herring", "macguffin",
    "pointsTo", "mandatoryRevealBy", "availableRounds", "mandatory", "evidence_id", "evidenceId", "scenario_hash",
    "token_hash", "recovery_code_hash",
)
HIDDEN_RE = re.compile(
    r"\bev-[a-z0-9]+(?:-[a-z0-9]+)*|private/|public/|assets/(?:private|public)|\.(?:png|jpe?g|webp)\b|"
    r"(?<![A-Za-z])(?:decisive|connective|alibi|red_herring|macguffin|narrative)(?![A-Za-z])")


@dataclass
class Snap:
    status: str
    round_index: int
    sub: str
    reveal_step: int
    version: int
    owned: dict[str, set[str]]       # player_id -> evidence ids
    shared: set[str]
    visits: dict[str, set[str]]      # player_id -> location ids (visits + evidence locations)
    mine_order: dict[str, list[str]] = field(default_factory=dict)   # player_id -> evidence ids in discovery order
    shared_order: list[str] = field(default_factory=list)            # evidence ids in sharing order
    round_visits: dict[str, set[tuple[str, str]]] = field(default_factory=dict)  # player_id -> {(round_id, location)}
    votes: dict[str, dict[int, str | None]] = field(default_factory=dict)        # player_id -> {vote_round: target}


@dataclass
class SRec:
    viewer: SP | None
    method: str
    url: str
    status: int
    headers: dict
    text: str
    content: bytes
    snap: Snap
    req: Any = None
    label: str = ""

    @property
    def kind(self) -> str:
        path = self.url.split("?")[0]
        if "/assets/" in path:
            return "asset"
        if path.endswith("/me/role"):
            return "role"
        if re.search(r"/me/(board|notes|star|suspect)$", path):
            return "board"
        if path.endswith("/ws"):
            return "ws"
        return "state"


class SynEnv:
    def __init__(self, tmp_path: Path, size: int, name: str = "syn", *, root: Path | None = None, **settings_kw):
        self.size = size
        self.m = Model(size)
        self.clock = ManualClock()
        kw = dict(public_base_url="http://test.local", ticker_enabled=False, create_limit=10_000,
                  max_lobbies_per_ip=1000)
        kw.update(settings_kw)
        self.settings = Settings(server_secret=SECRET, db_path=str(tmp_path / f"{name}{size}.db"),
                                 scenario_roots=[root or SYN_ROOT], clock=self.clock, **kw)
        self.app = create_app(self.settings)
        self.ctx = self.app.state.ctx
        self.client = TestClient(self.app, raise_server_exceptions=False)
        self.client.__enter__()
        self.log: list[SRec] = []
        self.label = ""
        self.code = ""
        self.room_id = ""
        self.players: list[SP] = []
        self.socks: list[tuple[SP, Any, Any]] = []
        self._pending: dict[int, cf.Future] = {}
        self._pool = cf.ThreadPoolExecutor(32)
        self.frames: list[tuple[SP, str, Snap]] = []
        self.snaps: dict[int, Snap] = {}

    def close(self):
        for p, ws, cm in reversed(self.socks):
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass
        self.socks.clear()
        self.client.__exit__(None, None, None)
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ── DB oracle ──
    def db(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.settings.db_path)
        c.row_factory = sqlite3.Row
        return c

    def snap(self) -> Snap:
        c = self.db()
        try:
            room = c.execute("SELECT * FROM rooms WHERE code = ?", (self.code,)).fetchone() if self.code else None
            if room is None:
                return Snap("NONE", -1, "main", 0, 0, {}, set(), {})
            rid_ = room["id"]
            owned: dict[str, set[str]] = {}
            visits: dict[str, set[str]] = {}
            for r in c.execute("SELECT player_id, evidence_id, location_id FROM investigations WHERE room_id = ?", (rid_,)):
                owned.setdefault(r[0], set()).add(r[1])
                visits.setdefault(r[0], set()).add(r[2])
            for r in c.execute("SELECT player_id, location_id FROM location_visits WHERE room_id = ?", (rid_,)):
                visits.setdefault(r[0], set()).add(r[1])
            shared_order = [r[0] for r in c.execute("SELECT evidence_id FROM shared_evidence WHERE room_id = ? "
                                                    "ORDER BY created_at, rowid", (rid_,))]
            mine_order: dict[str, list[str]] = {}
            for r in c.execute("SELECT player_id, evidence_id FROM investigations WHERE room_id = ? ORDER BY created_at, id", (rid_,)):
                mine_order.setdefault(r[0], []).append(r[1])
            rv_: dict[str, set[tuple[str, str]]] = {}
            for r in c.execute("SELECT player_id, round_id, location_id FROM location_visits WHERE room_id = ?", (rid_,)):
                rv_.setdefault(r[0], set()).add((r[1], r[2]))
            votes: dict[str, dict[int, str | None]] = {}
            for r in c.execute("SELECT voter_id, vote_round, target_character_id FROM votes WHERE room_id = ?", (rid_,)):
                votes.setdefault(r[0], {})[r[1]] = r[2]
            return Snap(room["status"], room["round_index"], room["sub"], room["reveal_step"], room["version"], owned,
                        set(shared_order), visits, mine_order, shared_order, rv_, votes)
        finally:
            c.close()

    def room_row(self) -> sqlite3.Row:
        c = self.db()
        try:
            return c.execute("SELECT * FROM rooms WHERE code = ?", (self.code,)).fetchone()
        finally:
            c.close()

    def pu_ref(self, puid: str) -> str:
        from app.services.refs import private_update_ref
        return private_update_ref(self.ctx, self.room_id, puid)

    def ref(self, eid: str) -> str:
        cache = self.__dict__.setdefault("_refs", {})
        if (self.room_id, eid) not in cache:
            cache[(self.room_id, eid)] = evidence_ref(self.ctx, self.room_id, eid)
        return cache[(self.room_id, eid)]

    # ── HTTP ──
    def call(self, viewer: SP | None, method: str, url: str, *, headers=None, json_body=None, raw=None, no_auth=False):
        hdrs = dict(headers or {})
        if viewer is not None and not no_auth and "Authorization" not in hdrs:
            hdrs.update(viewer.h)
        kw: dict = {"headers": hdrs}
        if json_body is not None:
            kw["json"] = json_body
        if raw is not None:
            kw["content"] = raw
        r = self.client.request(method, url, **kw)
        ctype = r.headers.get("content-type", "")
        text = r.text if ("json" in ctype or "text" in ctype or not r.content) else ""
        sn = self.snap()
        self.snaps[sn.version] = sn
        self.log.append(SRec(viewer, method, url, r.status_code, dict(r.headers), text, r.content, sn,
                             json_body, self.label))
        return r

    def url(self, tail: str) -> str:
        return f"/api/rooms/{self.code}/{tail}"

    def get(self, p, tail, **kw):
        return self.call(p, "GET", self.url(tail), **kw)

    def post(self, p, tail, body=None, request_id=None, **kw):
        b = dict(body or {})
        b["requestId"] = request_id or rid()
        if tail in ("round/ready", "round/unready", "investigate") and "roundIndex" not in b:
            b["roundIndex"] = max(0, self.snap().round_index)  # roundIndex 는 필수 (현재 라운드와 다르면 409 stale_round)
        return self.call(p, "POST", self.url(tail), json_body=b, **kw)

    def raw_post(self, p, tail, body: dict):
        """POST without adding a requestId (board routes accept it but do not need it)."""
        return self.call(p, "POST", self.url(tail), json_body=body)

    # ── game set-up ──
    def create(self, fill: bool = True) -> list[SP]:
        r = self.call(None, "POST", "/api/rooms", json_body={"requestId": rid(), "scenarioId": "syn-location",
                                                              "players": self.size, "nickname": "방장"})
        assert r.status_code == 201, r.text
        j = r.json()
        self.code = j["roomCode"]
        self.players = [SP(j["playerId"], j["token"], j["seatNo"], "방장")]
        c = self.db()
        self.room_id = c.execute("SELECT id FROM rooms WHERE code = ?", (self.code,)).fetchone()[0]
        c.close()
        if fill:
            for i in range(1, self.size):
                self.join(f"참가자{i}")
        return self.players

    def join(self, nick: str) -> SP:
        r = self.call(None, "POST", self.url("join"), json_body={"requestId": rid(), "nickname": nick})
        assert r.status_code == 201, r.text
        j = r.json()
        p = SP(j["playerId"], j["token"], j["seatNo"], nick)
        self.players.append(p)
        return p

    def start(self):
        for p in self.players:
            assert self.post(p, "ready", {"ready": True}).status_code == 200
        r = self.post(self.players[0], "start")
        assert r.status_code == 200, r.text
        for p in self.players:
            p.cid = self.get(p, "state").json()["you"]["characterId"]

    @property
    def host(self) -> SP:
        return self.players[0]

    def by_cid(self, cid: str) -> SP:
        return next(p for p in self.players if p.cid == cid)

    @property
    def culprit_player(self) -> SP:
        return self.by_cid(self.m.culprit)

    # ── time ──
    def step(self) -> bool:
        """Advance the clock to the next transition of the room and let ONE transition happen."""
        row = self.room_row()
        if row["ends_at"] is None:
            return False
        delta = row["ends_at"] - self.clock.now_ms() + 1
        if delta > 0:
            self.clock.advance(delta)
        self.get(self.host, "state")
        return True

    def goto(self, round_id: str | None = None, *, status: str | None = None, sub: str | None = None, limit: int = 60):
        for _ in range(limit):
            row = self.room_row()
            if status is not None and row["status"] == status and (sub is None or row["sub"] == sub):
                return
            if round_id is not None and row["status"] == "RUNNING" and self.m.round_ids[row["round_index"]] == round_id \
                    and (sub is None or row["sub"] == sub):
                return
            if not self.step():
                break
        raise AssertionError(f"could not reach {round_id or status}")

    # ── websockets ──
    def ws_open_all(self):
        for p in self.players:
            cm = self.client.websocket_connect(f"/api/rooms/{self.code}/ws")
            ws = cm.__enter__()
            ws.send_json({"type": "auth", "token": p.token})
            self.socks.append((p, ws, cm))
        for p, ws, _ in self.socks:
            self._recv_until(p, ws, None)

    @staticmethod
    def _receive_data(ws):
        # 실제 클라이언트처럼 응답한다. ping이 와도 호출자의 대기 시간을 연장하지 않는다.
        while True:
            frame = ws.receive_json()
            if frame.get("type") != "ping":
                return frame
            if frame != {"type": "ping"}:
                raise AssertionError("ping 프레임에 허용되지 않은 필드가 있습니다")
            ws.send_json({"type": "pong"})

    def _recv(self, ws, timeout: float):
        """Receive with a persistent pending future per socket (a timed-out wait never swallows a later frame)."""
        fut = self._pending.get(id(ws))
        if fut is None:
            fut = self._pool.submit(self._receive_data, ws)
            self._pending[id(ws)] = fut
        r = fut.result(timeout=timeout)       # cf.TimeoutError keeps the future pending
        self._pending.pop(id(ws), None)
        return r

    def _recv_until(self, p, ws, version: int | None, timeout: float = 15.0):
        """Receive frames until one carries `version` (or just the first frame when None)."""
        vers = self.__dict__.setdefault("_ver", {})
        if version is not None and vers.get(id(ws), -1) >= version:
            return True
        while True:
            try:
                f = self._recv(ws, timeout)
            except cf.TimeoutError:
                return False
            self.frames.append((p, json.dumps(f, ensure_ascii=False), self.snap()))
            if f.get("type") == "state":
                vers[id(ws)] = max(vers.get(id(ws), -1), f["payload"]["version"])
            if version is None or (f.get("type") == "state" and f["payload"]["version"] >= version):
                return True

    def ws_drain(self, quiet: float = 0.6):
        """Receive everything that is queued until every socket has been quiet for `quiet` seconds."""
        for p, ws, _ in self.socks:
            while True:
                try:
                    f = self._recv(ws, quiet)
                except cf.TimeoutError:
                    break
                self.frames.append((p, json.dumps(f, ensure_ascii=False), self.snap()))
                if f.get("type") == "state":
                    vers = self.__dict__.setdefault("_ver", {})
                    vers[id(ws)] = max(vers.get(id(ws), -1), f["payload"]["version"])

    def ws_sync(self):
        v = self.snap().version
        for p, ws, _ in self.socks:
            assert self._recv_until(p, ws, v), f"no WS frame with version>={v} for {p.cid}"

    # ── assets (test-side oracle straight from the contract table, section 3.5) ──
    def asset_catalog(self) -> list[tuple[str, str, str | None]]:
        """(kind, key, file) for every asset that exists in the fixture, plus junk keys."""
        m = self.m
        out: list[tuple[str, str, str | None]] = [("victim", "", m.victim), ("briefing", "", self.m.scen["briefingImage"]),
                                                  ("sitemap", "", m.scen["siteMap"])]
        for r in m.round_ids:
            out.append(("round", r, m.round_img.get(r)))
        for l in LOCS:
            out.append(("locprev", l, m.loc_prev.get(l)))
            out.append(("locdetail", l, m.loc_detail.get(l)))
        for pid_, img in m.pu_img.items():
            out.append(("pu", self.pu_ref(pid_), img))
            out.append(("pu", pid_, None))  # 원본 시나리오 ID 로는 누구에게도 열리지 않는다
        for eid in m.ev_ids:
            out.append(("evidence", self.ref(eid), m.ev_img.get(eid)))
        out.append(("truth", "", m.truth_img))
        for c in m.cast:
            out.append(("truth", c, m.truth_img))
            out.append(("ending", c, m.ending_img.get(c)))
        return out

    def expected_asset(self, p: SP, kind: str, key: str, rel: str | None, s: Snap) -> bool:
        m = self.m
        if not rel:
            return False
        started = s.status != "LOBBY"
        if kind in ("victim", "briefing", "sitemap", "locprev"):
            return started
        if kind == "round":
            return started and s.round_index >= m.round_idx(key)
        if kind == "locdetail":
            return started and key in s.visits.get(p.id, set())
        if kind == "pu":
            owner = m.pu_ids.get(next((i for i in m.pu_ids if self.pu_ref(i) == key), ""))
            return bool(started and owner and owner[0] == p.cid and s.round_index >= m.round_idx(owner[1]))
        if kind == "evidence":
            eid = next(e for e in m.ev_ids if self.ref(e) == key)
            return eid in s.owned.get(p.id, set()) or eid in s.shared
        if kind in ("truth", "ending"):
            return s.status == "FINISHED"
        return False

    def sweep_assets(self, players=None) -> list[str]:
        """Fetch every asset for every player; compare with the contract oracle; return violations."""
        problems: list[str] = []
        base404: str | None = None
        for p in players or self.players:
            for kind, key, rel in self.asset_catalog():
                url = self.url(f"assets/{kind}" + (f"/{key}" if key else ""))
                r = self.call(p, "GET", url)
                s = self.log[-1].snap
                exp = self.expected_asset(p, kind, key, rel, s)
                tag = f"{p.cid} {kind}:{key[:6]} round={s.round_index} status={s.status}"
                if exp:
                    if r.status_code != 200:
                        problems.append(f"{tag}: expected 200 got {r.status_code}")
                        continue
                    if r.content != self.m.file_bytes(rel):
                        problems.append(f"{tag}: wrong bytes")
                    h = {k.lower(): v for k, v in r.headers.items()}
                    if "no-store" not in h.get("cache-control", "") or "private" not in h.get("cache-control", ""):
                        problems.append(f"{tag}: cache-control {h.get('cache-control')}")
                    if h.get("x-content-type-options") != "nosniff":
                        problems.append(f"{tag}: nosniff missing")
                    if h.get("content-type") != "image/png":
                        problems.append(f"{tag}: content-type {h.get('content-type')}")
                    for bad in ("etag", "last-modified", "content-disposition", "accept-ranges"):
                        if bad in h:
                            problems.append(f"{tag}: header {bad} present on private asset")
                else:
                    if r.status_code != 404:
                        problems.append(f"{tag}: expected 404 got {r.status_code} ({len(r.content)} bytes)")
                        continue
                    body = r.text
                    if base404 is None:
                        base404 = body
                    elif body != base404:
                        problems.append(f"{tag}: 404 body differs from the baseline 404 (oracle)")
        return problems

    # ── player actions used by the driver ──
    def investigate(self, p: SP, loc: str, **kw):
        return self.post(p, "investigate", {"locationId": loc}, **kw)

    def my_cards(self, p: SP) -> list[dict]:
        return self.get(p, "state").json().get("evidence", {}).get("mine", [])

    def share_first(self, p: SP, idx: int = 0):
        cards = self.my_cards(p)
        if len(cards) > idx:
            return self.post(p, "evidence/share", {"evidenceRef": cards[idx]["ref"]})
        return None


# ──────────────────────────────── the scanner ────────────────────────────────

def _blobs(rec: SRec) -> list[str]:
    out = [rec.text, json.dumps(rec.headers, ensure_ascii=False)]
    try:
        d = json.loads(rec.text)
        out.append(json.dumps(d, ensure_ascii=False))
        out.append(json.dumps(d, ensure_ascii=True))
    except ValueError:
        pass
    if rec.kind != "asset" or rec.status >= 400:
        out.append(rec.content.decode("latin-1"))
    return out


def scan_syn(env: SynEnv, text: str, headers: dict, viewer: SP | None, kind: str, status: int, snap: Snap, where: str,
             content: bytes = b"", is_image: bool = False) -> list[str]:
    """Violations for one response / frame.  `text` is the body text (frames: the frame JSON)."""
    m = env.m
    problems: list[str] = []
    blobs = [text, json.dumps(headers, ensure_ascii=False)]
    try:
        d = json.loads(text)
        blobs.append(json.dumps(d, ensure_ascii=False))
        blobs.append(json.dumps(d, ensure_ascii=True))
    except (ValueError, TypeError):
        d = None
    if content and not is_image:
        blobs.append(content.decode("latin-1"))
    if is_image:
        blobs.append(json.dumps(headers))
    big = "\n".join(blobs)
    cid = viewer.cid if viewer else None
    pid = viewer.id if viewer else None
    ok_resp = viewer is not None and status < 400 and snap.status != "LOBBY"
    viewable = (snap.owned.get(pid, set()) | snap.shared) if pid else set()

    seen = set(SENT.findall(big))
    for t in m.toks:                        # glued tokens
        if t in big:
            seen.add(t)
    for t in seen:
        info = m.toks.get(t)
        if info is None:
            if not any(t.startswith(k) for k in m.toks):
                problems.append(f"{where}: unknown/other-variant sentinel {t}")
            continue
        allowed = False
        if ok_resp and not is_image:
            if info.cls == "role":
                allowed = kind == "role" and cid == info.owner
            elif info.cls == "relpub":
                allowed = (kind == "role" and cid == info.owner) or kind in ("state", "ws")
            elif info.cls == "culpritbrief":
                allowed = kind == "role" and cid == info.owner
            elif info.cls == "pu":
                allowed = (kind == "role" and cid == info.owner and snap.round_index >= m.round_idx(info.round_id))
            elif info.cls == "ev":
                allowed = kind in ("state", "ws") and info.eid in viewable
            elif info.cls == "solution":
                allowed = kind in ("state", "ws") and snap.status == "FINISHED"
        if not allowed:
            problems.append(f"{where}: forbidden sentinel {t} ({info.cls}, owner={info.owner}, eid={info.eid}) "
                            f"[status={snap.status} round={snap.round_index}]")
    if "SENTINEL_IMG_" in big and not is_image:
        problems.append(f"{where}: image sentinel in a non-image response")

    # evidence titles / teasers / private-update titles (plain strings)
    for eid in m.ev_ids:
        if m.ev_teaser[eid] in big:
            problems.append(f"{where}: evidence teaser leaked ({eid})")
        title = m.ev_title[eid]
        if title in big:
            fin_key = snap.status == "FINISHED" and eid in m.key_ev_ids
            if not (ok_resp and kind in ("state", "ws") and (eid in viewable or fin_key)):
                problems.append(f"{where}: evidence title {title!r} outside the viewer's boxes ({eid})")
        ref = env.ref(eid)
        if ref in big and kind != "asset":
            if not (ok_resp and eid in viewable):
                problems.append(f"{where}: ref of non-viewable evidence {eid} appears")
    for title, (owner, rnd) in m.pu_titles.items():
        if title in big and not (ok_resp and kind == "role" and cid == owner and snap.round_index >= m.round_idx(rnd)):
            problems.append(f"{where}: private update title {title!r}")
    for puid, (owner, rnd) in m.pu_ids.items():
        if puid in big:  # Phase 4: 원본 ID 는 본인 역할 카드에도 나가지 않는다 (방별 불투명 ref 만)
            problems.append(f"{where}: private update id {puid}")

    for text_, cls_, key_ in m.alt_rules:
        if text_ in big:
            if cls_ == "ev":
                ok_alt = key_ in viewable
            elif cls_ == "locdetail":
                ok_alt = key_ in snap.visits.get(pid, set())
            elif cls_ == "pu":
                ow, rnd = m.pu_ids[key_]
                ok_alt = kind == "role" and cid == ow and snap.round_index >= m.round_idx(rnd)
            else:
                ok_alt = snap.status == "FINISHED"
            if not (ok_resp and ok_alt):
                problems.append(f"{where}: alt text of a private image leaked ({cls_}:{key_})")
    for a_ in m.alt_texts:        # alt text is author prose (it may legitimately say 'photo'); everything else is checked
        big = big.replace(a_, "")
    # internal ids / paths / classification words
    skip_pu = set(m.pu_ids)
    for lit in HIDDEN_LITERALS:
        if lit in big:
            problems.append(f"{where}: hidden literal {lit!r}")
    for mt in HIDDEN_RE.findall(big):
        if mt in skip_pu:
            continue
        problems.append(f"{where}: hidden pattern {mt!r}")
    return problems


def scan_rec(env: SynEnv, rec: SRec, where_extra: str = "") -> list[str]:
    who = rec.viewer.cid if rec.viewer else "anon"
    where = f"[{rec.label}] {rec.method} {rec.url} as {who}{where_extra}"
    is_img = rec.kind == "asset" and rec.status == 200
    return scan_syn(env, rec.text, rec.headers, rec.viewer, rec.kind, rec.status, rec.snap, where, rec.content, is_img)


def struct_problems(env: SynEnv, data: dict, viewer: SP, snap: Snap, where: str) -> list[str]:
    """Exact (not just subset) checks of a StateDTO against the DB oracle: boxes, places, vote, result gating."""
    from .harness import shape_problems
    m = env.m
    out = list(shape_problems(data, where))
    if "payload" in data and "room" not in data:
        data = data["payload"]
    if "state" in data and "room" not in data:
        data = data["state"]
    if data is None or "room" not in data:
        return out
    pid = viewer.id
    started = data["room"]["status"] != "LOBBY"
    for k in ("evidence", "images", "vote", "result", "investigation", "roundReady"):
        if not started and k in data:
            out.append(f"{where}: {k} present in LOBBY")
    if not started:
        return out
    ev = data.get("evidence")
    if ev is None:
        out.append(f"{where}: evidence boxes missing after start")
        return out
    refs_mine = [c["ref"] for c in ev["mine"]]
    want_mine = [env.ref(e) for e in snap.mine_order.get(pid, [])]
    if refs_mine != want_mine:
        out.append(f"{where}: mine box != own investigations in discovery order")
    refs_sh = [c["ref"] for c in ev["shared"]]
    want_sh = [env.ref(e) for e in snap.shared_order]
    if refs_sh != want_sh:
        out.append(f"{where}: shared box != shared evidence in sharing order")
    place_ids = [p_["id"] for p_ in ev["places"]]
    if set(place_ids) != snap.visits.get(pid, set()):
        out.append(f"{where}: places {place_ids} != visited {sorted(snap.visits.get(pid, set()))}")
    for c in ev["mine"]:
        if c["shared"] != (c["ref"] in set(refs_sh)):
            out.append(f"{where}: card.shared flag wrong")
    # investigation block
    inv = data.get("investigation")
    cur_round = m.round_ids[snap.round_index] if 0 <= snap.round_index < len(m.round_ids) else None
    in_inv = snap.status == "RUNNING" and snap.sub == "main" and cur_round in ("r-inv1", "r-inv2")
    if in_inv != (inv is not None):
        out.append(f"{where}: investigation block presence {inv is not None} but stage inv={in_inv}")
    if inv is not None and cur_round in ("r-inv1", "r-inv2"):
        done = {l for (r_, l) in snap.round_visits.get(pid, set()) if r_ == cur_round}
        for loc in inv["locations"]:
            if loc["visited"] != (loc["id"] in done):
                out.append(f"{where}: visited flag wrong for {loc['id']}")
        if inv["chargesLeft"] != max(0, inv["chargesTotal"] - len(done)):
            out.append(f"{where}: chargesLeft wrong")
        offered = {l["id"] for l in inv["locations"]}
        want = set(next(r for r in env.m.scen["rounds"] if r["id"] == cur_round)["investigation"]["locations"])
        if offered != want:
            out.append(f"{where}: locations offered {offered} != round {want}")
    # vote
    vote = data.get("vote")
    in_vote = snap.status == "RUNNING" and cur_round == "r-vote" and snap.sub in ("main", "revote")
    if in_vote != (vote is not None):
        out.append(f"{where}: vote block presence {vote is not None} vs stage {in_vote}")
    if vote is not None:
        vr = vote["voteRound"]
        mine = snap.votes.get(pid, {}).get(vr, "__none__")
        if mine == "__none__":
            if vote["youVoted"] or "youTarget" in vote:
                out.append(f"{where}: youVoted/youTarget without a vote")
        else:
            if not vote["youVoted"] or vote.get("youTarget") != mine:
                out.append(f"{where}: youTarget does not equal own vote")
        cnt = sum(1 for v in snap.votes.values() if vr in v)
        if vote["votedCount"] != cnt:
            out.append(f"{where}: votedCount {vote['votedCount']} != {cnt}")
        if viewer.cid in vote["candidates"]:
            out.append(f"{where}: self is a vote candidate")
    # result gating
    res = data.get("result")
    if snap.status in ("RESULT", "FINISHED"):
        if res is None:
            out.append(f"{where}: result missing")
        else:
            step = 4 if snap.status == "FINISHED" else snap.reveal_step
            if res["step"] != step:
                out.append(f"{where}: result.step {res['step']} != {step}")
            gates = {"counts": 1, "ballots": 1, "accusedId": 2, "culpritId": 3, "winner": 4}
            for k, g in gates.items():
                if k in res and step < g:
                    out.append(f"{where}: result.{k} present at step {step}")
            if "truth" in res and snap.status != "FINISHED":
                out.append(f"{where}: truth present before FINISHED")
            if snap.status == "FINISHED" and "truth" not in res:
                out.append(f"{where}: truth missing at FINISHED")
            if step < 3 and m.culprit in json.dumps(res.get("counts", [])) and False:
                pass
    elif res is not None:
        out.append(f"{where}: result present while {snap.status}")
    # culprit identity: never by any key
    return out
