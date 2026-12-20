"""Leak-test harness: sentinel planting, recording HTTP client, scanning helpers.

Nothing here touches application code or the real EP.00 files (a tmp copy is mutated).
"""
from __future__ import annotations

import json
import re
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
EP00 = REPO / "backend" / "scenarios" / "ep00-lost-trophy"
SERVER_SECRET = b"leak-test-secret-0123456789abcdef-xyz"
SENT_RE = re.compile(r"SENTINEL_[A-Za-z0-9_]+")
ASSET_SENT = "SENTINEL_asset_file"
ASSET_NAME = f"private/{ASSET_SENT}.png"


@dataclass
class Tok:
    token: str
    kind: str                    # secrets / knownFacts / culpritBrief / ... / solution_* / evidence_* / asset
    owner: str | None            # character id that may see it (None: nobody before FINISHED)
    variant: int | None
    public: bool = False         # visible to every player after start (publicBio, public relation)
    from_round: int | None = None  # privateUpdates: visible only when round_index >= this


@dataclass
class Registry:
    toks: dict[str, Tok] = field(default_factory=dict)
    culprit: dict[int, str] = field(default_factory=dict)       # variant -> culprit character id
    cast: dict[int, list[str]] = field(default_factory=dict)
    private_strings: dict[int, dict[str, set[str]]] = field(default_factory=dict)  # variant -> owner|'*' -> original private strings
    public_strings: set[str] = field(default_factory=set)

    def add(self, token, kind, owner, variant, public=False, from_round=None):
        assert token not in self.toks, token
        self.toks[token] = Tok(token, kind, owner, variant, public, from_round)
        return token


def _strings(o: Any):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)


def plant(directory: Path) -> Registry:
    """Inject unique sentinels into EVERY private field of every variant (tmp copy)."""
    reg = Registry()
    # ---- scenario.json (shared): persona is private, publicBio public
    sp = directory / "scenario.json"
    sc = json.loads(sp.read_text(encoding="utf-8"))
    for ch in sc["characters"]:
        cid = ch["id"]
        reg.public_strings.update([ch["name"], ch["job"], ch["publicBio"]])
        ch["persona"] += " " + reg.add(f"SENTINEL_persona_{cid}", "persona", cid, None)
        ch["publicBio"] += " " + reg.add(f"SENTINEL_publicBio_{cid}", "publicBio", cid, None, public=True)
    for r in sc["rounds"]:
        reg.public_strings.update([r["title"], r["mcText"]])
    reg.public_strings.update([sc["title"], sc["publicSynopsis"], *sc["rules"], *sc["props"]])
    sp.write_text(json.dumps(sc, ensure_ascii=False, indent=2), encoding="utf-8")

    for f in sorted((directory / "variants").glob("*.json")):
        n = int(f.stem)
        raw = f.read_text(encoding="utf-8")
        raw = raw.replace("private/ep00-photo.png", ASSET_NAME)  # image asset file name sentinel
        d = json.loads(raw)
        reg.cast[n] = list(d["cast"])
        reg.culprit[n] = d["solution"]["culpritId"]
        priv: dict[str, set[str]] = {"*": set()}
        for cid, role in d["roles"].items():
            mine = priv.setdefault(cid, set())
            for k in ("relationToVictim", "whereabouts", "goal", "actingNotes"):
                mine.add(role[k])
                role[k] += " " + reg.add(f"SENTINEL_{k}_{n}_{cid}", k, cid, n)
            for k in ("secrets", "knownFacts"):
                mine.update(role[k])
                role[k] = [t + " " + reg.add(f"SENTINEL_{k}_{n}_{cid}_{i}", k, cid, n) for i, t in enumerate(role[k])]
                role[k].append(reg.add(f"SENTINEL_{k}_{n}_{cid}_extra", k, cid, n))
            for i, rel in enumerate(role["relations"]):
                if rel["public"]:
                    reg.public_strings.add(rel["text"])
                    rel["text"] += " " + reg.add(f"SENTINEL_pubrel_{n}_{cid}_{i}", "pubrel", cid, n, public=True)
                else:
                    mine.add(rel["text"])
                    rel["text"] += " " + reg.add(f"SENTINEL_privrel_{n}_{cid}_{i}", "privrel", cid, n)
            if role.get("culpritBrief"):
                mine.add(role["culpritBrief"])
                role["culpritBrief"] += " " + reg.add(f"SENTINEL_culpritBrief_{n}_{cid}", "culpritBrief", cid, n)
            for u in role.get("privateUpdates", []):
                mine.update([u["title"], u["body"]])
                u["title"] += " " + reg.add(f"SENTINEL_pu_title_{n}_{cid}_{u['id'].replace('-', '')}", "pu_title", cid, n, from_round=3)
                u["body"] += " " + reg.add(f"SENTINEL_pu_body_{n}_{cid}_{u['id'].replace('-', '')}", "pu_body", cid, n, from_round=3)
        sol = d["solution"]
        g = priv["*"]
        g.update([sol["motive"], *sol["truth"], *[t["text"] for t in sol["timeline"]],
                  *[k["explanation"] for k in sol["keyEvidence"]], *sol["endings"].values()])
        sol["motive"] += " " + reg.add(f"SENTINEL_solution_motive_{n}", "solution", None, n)
        sol["truth"] = [t + " " + reg.add(f"SENTINEL_solution_truth_{n}_{i}", "solution", None, n) for i, t in enumerate(sol["truth"])]
        for i, t in enumerate(sol["timeline"]):
            t["text"] += " " + reg.add(f"SENTINEL_solution_timeline_{n}_{i}", "solution", None, n)
        for i, k in enumerate(sol["keyEvidence"]):
            k["explanation"] += " " + reg.add(f"SENTINEL_solution_keyev_{n}_{i}", "solution", None, n)
        for cid in list(sol["endings"]):
            sol["endings"][cid] += " " + reg.add(f"SENTINEL_solution_ending_{n}_{cid}", "solution", None, n)
        for e in d["evidence"]:
            eid = e["id"].replace("-", "")
            g.update([e["title"], e["teaser"]])
            e["title"] += " " + reg.add(f"SENTINEL_evtitle_{n}_{eid}", "evidence", None, n)
            e["teaser"] += " " + reg.add(f"SENTINEL_evteaser_{n}_{eid}", "evidence", None, n)
            c = e["content"]
            tag = " " + reg.add(f"SENTINEL_evcontent_{n}_{eid}", "evidence", None, n)
            g.update(_strings(c))
            if e["type"] == "text":
                c["paragraphs"].append(tag.strip())
            elif e["type"] == "record":
                c["lines"].append(tag.strip())
            elif e["type"] == "chat":
                c["messages"].append({"from": c["participants"][0], "text": tag.strip()})
            elif e["type"] == "image":
                c["caption"] += tag
        reg.private_strings[n] = priv
        f.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    # asset file rename
    pdir = directory / "assets" / "private"
    (pdir / "ep00-photo.png").rename(pdir / f"{ASSET_SENT}.png")
    return reg


def make_scenario_root(dest: Path) -> tuple[Path, Registry]:
    root = dest / "scenarios"
    d = root / "ep00-lost-trophy"
    shutil.copytree(EP00, d)
    return root, plant(d)


def rid() -> str:
    return str(uuid.uuid4())


@dataclass
class P:
    id: str
    token: str
    seat: int
    nick: str
    cid: str | None = None

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}


@dataclass
class Rec:
    viewer: P | None
    method: str
    url: str
    status: int
    headers: dict
    text: str
    content: bytes
    phase: str        # pre / post (game started)
    req_body: Any = None


class Rec_Client:
    """Wraps TestClient; records every response (body + headers)."""

    def __init__(self, client):
        self.c = client
        self.log: list[Rec] = []
        self.phase = "pre"

    def call(self, viewer: P | None, method: str, url: str, *, headers=None, json_body=None, raw=None, no_auth=False):
        hdrs = dict(headers or {})
        if viewer is not None and not no_auth and "Authorization" not in hdrs:
            hdrs.update(viewer.h)
        kw: dict = {"headers": hdrs}
        if json_body is not None:
            kw["json"] = json_body
        if raw is not None:
            kw["content"] = raw
        r = self.c.request(method, url, **kw)
        ctype = r.headers.get("content-type", "")
        text = r.text if ("json" in ctype or "text" in ctype or not r.content) else ""
        self.log.append(Rec(viewer, method, url, r.status_code, dict(r.headers), text, r.content, self.phase, json_body))
        return r

    def get(self, viewer, url, **kw):
        return self.call(viewer, "GET", url, **kw)

    def post(self, viewer, url, body=None, **kw):
        return self.call(viewer, "POST", url, json_body=body, **kw)


def all_keys(o: Any, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k, f"{path}.{k}"
            yield from all_keys(v, f"{path}.{k}")
    elif isinstance(o, list):
        for v in o:
            yield from all_keys(v, path + "[]")


FORBIDDEN_KEYS = {"tags", "pointsTo", "hash", "isCulprit", "solution", "culpritId", "endings", "keyEvidence",
                  "timeline", "truth", "motive", "asset", "content", "scenario_hash", "scenarioHash", "token_hash",
                  "recovery_code_hash", "visibleFromRound", "caption", "teaser", "evidence", "path", "file",
                  "filename", "isCulpritHint",
                  # Phase 3: evidence classification / internals must never appear under any name
                  "kind", "mandatory", "mandatoryRevealBy", "availableRounds", "evidenceId", "evidence_id", "assetPath",
                  "sharedBy", "sharedByPlayerId", "shared_by", "importance", "decisive", "redHerring"}

# Where a normally-forbidden key IS legitimate (contract section 3.4 / 2.5): exact JSON paths, with an optional
# `.state` (ActionResponse) / `.payload` (WS frame) prefix.  Everything else stays forbidden.
_PFX = r"^(?:\.state|\.payload)?"
KEY_ALLOWED_PATHS = {
    "evidence": [_PFX + r"\.evidence$"],
    "content": [_PFX + r"\.evidence\.(?:mine|shared)\[\]\.content$"],
    "caption": [_PFX + r"\.evidence\.(?:mine|shared)\[\]\.content\.caption$"],
    "teaser": [_PFX + r"\.investigation\.locations\[\]\.cards\[\]\.teaser$"],
    "truth": [_PFX + r"\.result\.truth$"],
    "motive": [_PFX + r"\.result\.truth\.motive$"],
    "endings": [_PFX + r"\.result\.truth\.endings$"],
    "timeline": [_PFX + r"\.result\.truth\.timeline$"],
    "keyEvidence": [_PFX + r"\.result\.truth\.keyEvidence$"],
    "culpritId": [_PFX + r"\.result\.culpritId$"],
}
KEY_ALLOWED_RE = {k: [re.compile(x) for x in v] for k, v in KEY_ALLOWED_PATHS.items()}

# exact key sets (Phase 3 DTOs)
CARD_KEYS = {"ref", "title", "type", "locationId", "locationName", "acquiredRound", "content", "shared"}
CONTENT_KEYS = {"paragraphs", "image", "caption", "transcript", "participants", "messages", "heading", "lines", "presentation"}
SEALED_KEYS = {"ref", "title", "teaser", "opened"}
STATE_KEYS = {"version", "serverTime", "room", "you", "players", "phase", "canStart",
              "images", "roundReady", "investigation", "evidence", "vote", "result", "caseFile"}
CASE_FILE_KEYS = {"synopsis", "rules", "records", "rounds"}
CASE_RECORD_KEYS = {"title", "paragraphs"}
CASE_ROUND_KEYS = {"roundIndex", "title", "mcText"}
ROOM_KEYS = {"code", "status", "scenarioId", "scenarioTitle", "targetPlayers", "joinUrl"}
YOU_KEYS = {"playerId", "seatNo", "nickname", "isHost", "ready", "characterId"}
PLAYER_KEYS = YOU_KEYS | {"connected", "publicName", "job", "age", "publicBio", "publicRelations", "portrait"}
PHASE_KEYS = {"roundIndex", "roundId", "type", "title", "mcText", "durationSec", "endsAt",
              "stage", "advanceMode", "paused", "pausedRemainingMs", "roundCount", "nextType", "investigationCount"}
ROLE_KEYS = {"character", "relationToVictim", "relations", "whereabouts", "knownFacts", "secrets", "goal",
             "actingNotes", "culpritBrief", "privateUpdates",
             "summary", "timeline", "heard", "guesses", "unknowns", "answerGuide", "fullScript"}
BOARD_KEYS = {"note", "noteRev", "suspectId", "starred", "memos"}
VOTE_KEYS = {"voteRound", "candidates", "youVoted", "youTarget", "votedCount", "total"}
RESULT_KEYS = {"step", "final", "counts", "ballots", "accusedId", "culpritId", "winner", "truth"}
TRUTH_KEYS = {"motive", "story", "timeline", "keyEvidence", "endings", "truthImage"}
IMAGE_KEYS = {"url", "alt"}
ROUND_READY_KEYS = {"you", "count", "total", "members"}
ROUND_READY_MEMBER_KEYS = {"characterId", "ready", "connected"}


def endpoint_kind(url: str) -> str:
    path = url.split("?")[0]
    for tail, kind in (("/me/role", "role"), ("/state", "state"), ("/ws", "state"), ("/ready", "state"), ("/start", "state"),
                       ("/leave", "state"), ("/transfer-host", "state"), ("/me/recovery-code", "state")):
        if path.endswith(tail):
            return kind
    return "other"


def allowed_tokens(reg: Registry, rec: Rec, forced_round: int | None = None) -> set[str]:
    """Sentinels this response MAY contain."""
    if rec.viewer is None or rec.phase != "post" or rec.status >= 400:
        return set()
    kind = endpoint_kind(rec.url)
    out: set[str] = set()
    if kind in ("state",):
        out |= {t.token for t in reg.toks.values() if t.public}
    if kind == "role" and rec.viewer.cid:
        for t in reg.toks.values():
            if t.owner != rec.viewer.cid:
                continue
            if t.from_round is not None and (forced_round is None or forced_round < t.from_round):
                continue
            out.add(t.token)
    return out


def scan_record(reg: Registry, rec: Rec, variant: int, forced_round: int | None = None) -> list[str]:
    """Return a list of violations for one response (empty = clean)."""
    problems: list[str] = []
    allowed = {t for t in allowed_tokens(reg, rec, forced_round) if reg.toks[t].variant in (None, variant)}
    blobs = [rec.text]
    try:
        blobs.append(json.dumps(json.loads(rec.text), ensure_ascii=False))
        blobs.append(json.dumps(json.loads(rec.text), ensure_ascii=True))
    except ValueError:
        pass
    blobs.append(json.dumps(rec.headers, ensure_ascii=False))
    blobs.append(rec.content.decode("latin-1"))
    who = rec.viewer.cid if rec.viewer else "anon"
    where = f"{rec.method} {rec.url} as {who}"
    seen = set()
    for b in blobs:
        for m in SENT_RE.findall(b):
            seen.add(m)
        for t in reg.toks:                      # literal substring check as well (catches glued tokens)
            if t in b:
                seen.add(t)
    for m in seen:
        if m not in reg.toks:
            # glued variants like SENTINEL_x_1foo are still a hit on a registered token (handled above);
            # an unregistered SENTINEL_* string means something we did not plant -> still a leak of tmp data
            if not any(m.startswith(t) for t in reg.toks):
                problems.append(f"{where}: unknown sentinel {m}")
            continue
        t = reg.toks[m]
        if t.variant not in (None, variant):
            problems.append(f"{where}: sentinel of other variant {m}")
        elif m not in allowed:
            problems.append(f"{where}: forbidden sentinel {m} (kind={t.kind}, owner={t.owner})")
    # original (non-sentinel) private text of OTHER roles / solution / evidence must not appear either
    blob = "\n".join(blobs[:3])
    corpus = reg.private_strings[variant]
    own = corpus.get(rec.viewer.cid, set()) if (rec.viewer and rec.viewer.cid and endpoint_kind(rec.url) == "role") else set()
    for owner, strs in corpus.items():
        for s in strs:
            if len(s) < 10 or s in reg.public_strings or s in own:
                continue
            if s in blob:
                problems.append(f"{where}: private original text leaked ({owner}): {s[:30]!r}")
    return problems


def scan_keys(rec: Rec) -> list[str]:
    problems = []
    try:
        data = json.loads(rec.text)
    except ValueError:
        return problems
    who = rec.viewer.cid if rec.viewer else "anon"
    where = f"{rec.method} {rec.url} as {who}"
    for k, p in all_keys(data):
        if k in FORBIDDEN_KEYS and not any(rx.match(p) for rx in KEY_ALLOWED_RE.get(k, ())):
            problems.append(f"{where}: forbidden key {p}")
        if k == "culpritBrief" and not (endpoint_kind(rec.url) == "role" and p == ".culpritBrief"):
            problems.append(f"{where}: culpritBrief outside own role card {p}")
    return problems


def shape_problems(data: Any, where: str = "state") -> list[str]:
    """Exact-key-set validation of a StateDTO-shaped dict (REST /state, ActionResponse.state, WS payload).
    `evidence` is accepted only as viewer boxes whose cards have exactly the EvidenceCardDTO keys."""
    out: list[str] = []
    if isinstance(data, dict) and "payload" in data and "type" in data and "room" not in data:
        data = data["payload"]
    if isinstance(data, dict) and "state" in data and "room" not in data:
        data = data["state"]
    if not isinstance(data, dict):
        return out
    def chk(name, obj, allowed):
        if isinstance(obj, dict) and not set(obj) <= allowed:
            out.append(f"{where}: {name} has unexpected keys {sorted(set(obj) - allowed)}")
    chk("state", data, STATE_KEYS)
    chk("room", data.get("room"), ROOM_KEYS)
    chk("you", data.get("you"), YOU_KEYS)
    chk("phase", data.get("phase"), PHASE_KEYS)
    phase = data.get("phase") or {}
    if "nextType" in phase and phase["nextType"] not in (
            "role_read", "briefing", "introduction", "scene", "investigation", "discussion", "vote"):
        out.append(f"{where}: unknown phase.nextType")
    if "investigationCount" in phase:
        count = phase["investigationCount"]
        if type(count) is not int or not 0 <= count <= phase["roundIndex"] + 1:
            out.append(f"{where}: invalid phase.investigationCount")
    for q in data.get("players", []):
        chk("player", q, PLAYER_KEYS)
    ev = data.get("evidence")
    if ev is not None:
        chk("evidence", ev, {"mine", "shared", "places"})
        for box in ("mine", "shared"):
            for c in ev.get(box, []):
                if set(c) != CARD_KEYS:
                    out.append(f"{where}: evidence.{box} card keys {sorted(set(c) ^ CARD_KEYS)}")
                chk("card.content", c.get("content"), CONTENT_KEYS)
                for im in ([c["content"]["image"]] if isinstance(c.get("content"), dict) and "image" in c["content"] else []):
                    chk("card.image", im, IMAGE_KEYS)
        for pl in ev.get("places", []):
            chk("place", pl, {"id", "name", "description", "image", "detailImage"})
    inv = data.get("investigation")
    if inv is not None:
        chk("investigation", inv, {"mode", "chargesTotal", "chargesLeft", "locations"})
        for loc in inv.get("locations", []):
            chk("inv.location", loc, {"id", "name", "description", "image", "visited", "cards"})
            if inv.get("mode") == "location" and "cards" in loc:
                out.append(f"{where}: location-mode location {loc.get('id')} exposes cards before choosing")
            for c in loc.get("cards", []) or []:
                if set(c) != SEALED_KEYS:
                    out.append(f"{where}: sealed card keys {sorted(set(c) ^ SEALED_KEYS)}")
    chk("vote", data.get("vote"), VOTE_KEYS)
    res = data.get("result")
    if res is not None:
        chk("result", res, RESULT_KEYS)
        chk("truth", res.get("truth"), TRUTH_KEYS)
    rr = data.get("roundReady")
    if rr is not None:
        chk("roundReady", rr, ROUND_READY_KEYS)
        if phase.get("type") == "role_read" and rr.get("members") != []:
            out.append(f"{where}: role_read members exposed")
        if not isinstance(rr.get("members"), list):
            out.append(f"{where}: roundReady.members missing or not a list")
        for m in rr.get("members") or []:
            if set(m) != ROUND_READY_MEMBER_KEYS:
                out.append(f"{where}: roundReady.members entry keys {sorted(set(m) ^ ROUND_READY_MEMBER_KEYS)}")
    chk("images", data.get("images"), {"victimPortrait", "briefing", "siteMap", "rounds", "scene"})
    cf = data.get("caseFile")
    if cf is not None:
        chk("caseFile", cf, CASE_FILE_KEYS)
        for r in cf.get("records", []):
            chk("caseFile.record", r, CASE_RECORD_KEYS)
        for r in cf.get("rounds", []):
            chk("caseFile.round", r, CASE_ROUND_KEYS)
        current = (data.get("phase") or {}).get("roundIndex")
        seen = [r.get("roundIndex") for r in cf.get("rounds", [])]
        if current is None or seen != list(range(current + 1)):
            out.append(f"{where}: caseFile.rounds {seen} does not match current round {current}")
    return out
