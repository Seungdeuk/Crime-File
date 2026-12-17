"""Phase 6 공개 정책 시험 도구. syn-location 을 임시 폴더에 복사해 새 선택 필드를 채운다(합성 센티널만 사용).

센티널: `SECRETMARK_P6_*` 는 FINISHED 전에는 어떤 응답에도 없어야 한다. `PUBLICMARK_P6_*` 는 공개 시점이 정해진 공개 정보다.
"""
import json
import shutil
from pathlib import Path

from tests.investigation.helpers import SYN, make_env, new_game, rid

SENT = "SECRETMARK_P6"
NEW_KEYS = ("evidenceRecord", "characterSecrets")


def _edit(path: Path, fn) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def build(tmp_path: Path, *, reveal: bool = True, secrets: bool = True) -> Path:
    root = tmp_path / ("root-on" if reveal else "root-off")
    dest = root / "syn-location"
    shutil.copytree(SYN, dest)

    def scen(d):
        if reveal:
            d["options"]["revealAllEvidenceAfterGame"] = True
        d["caseRecords"] = [
            {"id": "rec-forensic", "title": "PUBLICMARK_P6_FORENSIC", "paragraphs": ["PUBLICMARK_P6_FORENSIC_BODY"]},
            {"id": "rec-late", "title": "PUBLICMARK_P6_LATE", "paragraphs": ["PUBLICMARK_P6_LATE_BODY"], "visibleFromRound": "r-inv2"},
        ]

    _edit(dest / "scenario.json", scen)

    for n in (4, 5, 6):
        def var(d):
            for e in d["evidence"]:  # 자동 공개는 영수증 1개만 남긴다 ("auto" 상태 확인용)
                if e["id"] != "ev-vault-receipt":
                    e.pop("mandatory", None)
                    e.pop("mandatoryRevealBy", None)
            ids = [e["id"] for e in d["evidence"]]
            d["solution"]["evidenceNotes"] = {
                i: {"meaning": f"{SENT}_NOTE_{i}", "links": [ids[(k + 1) % len(ids)]],
                    "category": "red_herring" if k % 2 else "decisive"}
                for k, i in enumerate(ids)}
            if secrets:
                d["solution"]["characterReveals"] = {
                    c: {"secrets": [f"{SENT}_SECRET_{c}"], "relationships": [f"{SENT}_REL_{c}"],
                        "motive": f"{SENT}_MOTIVE_{c}", "notes": [f"{SENT}_COMMENT_{c}"]}
                    for c in d["cast"]}

        _edit(dest / "variants" / f"{n}.json", var)
    return root


def env(tmp_path: Path, name: str = "p6", **kw):
    root = build(tmp_path, **kw)
    app, clock = make_env(tmp_path, root, name)
    return app, clock, root / "syn-location"


def game(client, app, clock, scen_dir: Path, size: int = 5, start: bool = True):
    return new_game(client, app, clock, "syn-location", scen_dir, size, start)


def all_evidence_ids(g) -> list[str]:
    return [e["id"] for e in g.variant["evidence"]]


def image_ids(g) -> list[str]:
    return [e["id"] for e in g.variant["evidence"] if e["type"] == "image"]


def cast_votes(g, split: bool = False) -> None:
    """실제 투표 API. split=True 면 동률(모두 기권)을 만들어 재토론으로 보낸다."""
    cur = g.state(g.players[0])["vote"]
    first = cur["candidates"][0]
    for p in g.players:
        v = g.state(p)["vote"]
        target = None if split else (first if first in v["candidates"] else v["candidates"][0])
        r = g.post(p, "vote", {"target": target})
        assert r.status_code == 200, r.text


def tick(g, ms: int) -> None:
    g.clock.advance(ms)
    g.state(g.players[0])


def finish(g) -> None:
    g.goto("r-vote")
    cast_votes(g)
    for _ in range(12):
        if g.state(g.players[0])["room"]["status"] == "FINISHED":
            return
        tick(g, 1100)
    raise AssertionError("not finished")


__all__ = ["SENT", "NEW_KEYS", "env", "game", "finish", "cast_votes", "tick", "all_evidence_ids", "image_ids", "rid"]
