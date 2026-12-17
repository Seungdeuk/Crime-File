"""시나리오 파일을 오라클로 삼아 어떤 합성 시나리오든 방 생성부터 FINISHED 까지 진행한다 (공개 API 만 사용)."""
import json
from pathlib import PurePosixPath

from tests.e2e import flows
from tests.e2e.harness import G

from .conftest import ContentLeaks

TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}


def image_dtos(node):
    if isinstance(node, dict):
        if isinstance(node.get("url"), str) and node["url"].startswith("/api/"):
            yield node
        for v in node.values():
            yield from image_dtos(v)
    elif isinstance(node, list):
        for v in node:
            yield from image_dtos(v)


class ImageCheck:
    """응답에 나타난 모든 이미지 URL 을 받아 파일 원본과 바이트·형식·헤더를 비교한다. 대체 텍스트로 원본 경로를 찾는다."""

    def __init__(self, g: G):
        self.g = g
        alt = {**g.scen.get("imageAlt", {}), **g.variant.get("imageAlt", {})}
        self.by_alt = {text: rel for rel, text in alt.items()}
        assert len(self.by_alt) == len(alt)
        self.declared = set(alt)
        self.seen: set[str] = set()
        self.done: set[str] = set()

    def sweep(self, player, payload: dict):
        for dto in image_dtos(payload):
            url = dto["url"]
            if url in self.done:
                continue
            rel = self.by_alt[dto["alt"]]
            r = self.g.client.get(url, headers=player.h)
            assert r.status_code == 200, (rel, r.status_code)
            assert r.headers["content-type"] == TYPES[PurePosixPath(rel).suffix]
            assert r.headers["cache-control"] == "private, no-store" and r.headers["x-content-type-options"] == "nosniff"
            assert r.content == (self.g.dir / "assets" / rel).read_bytes(), f"bytes differ: {rel}"
            assert self.g.client.get(url).status_code == 401
            self.done.add(url)
            self.seen.add(rel)


def create(env, scenario_id: str, size: int) -> G:
    g = G.create(env, scenario_id, size, start=False, leaks=False)
    g.leaks = ContentLeaks(g)
    g.start()
    return g


def _titles(g, ids):
    return sorted(flows.title_of(g, e) for e in ids)


def _investigate(g: G, rnd: dict, held: dict[str, set[str]]):
    rid, inv = rnd["id"], rnd["investigation"]
    mode, charges, locs = inv.get("mode", "evidence"), inv["charges"], inv["locations"]
    pool = flows.evidence_in_round(g, rid)
    for i, p in enumerate(g.players):
        s = g.state(p)
        assert s["investigation"]["mode"] == mode and s["investigation"]["chargesLeft"] == charges
        if mode == "location":
            order = locs[i % len(locs):] + locs[:i % len(locs)]
            for k, loc in enumerate(order[:charges]):
                r = g.inv(p, location=loc)
                assert r.status_code == 200, r.text
                held[p.id] |= set(flows.ev_ids_for(g, loc, rid))
                assert r.json()["state"]["investigation"]["chargesLeft"] == charges - k - 1
            if len(order) > charges:
                r = g.inv(p, location=order[charges])
                assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
        else:
            cards = {c["title"]: c["ref"] for loc in s["investigation"]["locations"] for c in loc["cards"]}
            assert sorted(cards) == sorted(e["title"] for e in pool)
            fresh = [e for e in pool if e["id"] not in held[p.id]]
            fresh = fresh[(i * 3) % len(fresh):] + fresh[:(i * 3) % len(fresh)]
            for e in fresh[:charges]:
                r = g.inv(p, ref=cards[e["title"]])
                assert r.status_code == 200, r.text
                held[p.id].add(e["id"])
            if len(fresh) > charges:
                r = g.inv(p, ref=cards[fresh[charges]["title"]])
                assert r.status_code == 409 and r.json()["error"]["code"] == "no_charges"
        assert sorted(flows.mine_titles(g.state(p))) == _titles(g, held[p.id])


def play(g: G, outcome: str, *, share_per_round: int = 2, images: ImageCheck | None = None, on_round=None):
    rounds = g.scen["rounds"]
    held: dict[str, set[str]] = {p.id: set() for p in g.players}
    flows.check_roles_and_cast(g)
    g.connect_all()
    mandatory = [e for e in g.variant["evidence"] if e.get("mandatory")]
    order = [r["id"] for r in rounds]

    def sweep():
        if images:
            for p in g.players:
                images.sweep(p, g.state(p))
                images.sweep(p, g.role(p))

    for idx, rnd in enumerate(rounds[:-1]):
        s = g.state(g.host)
        mode = rnd.get("advance", {}).get("mode", "timer")
        flows.check_phase(s, rnd["id"], rnd["type"], mode)
        flows.check_private_updates(g)
        shared = set(flows.shared_titles(s))
        for e in mandatory:
            if order.index(e["mandatoryRevealBy"]) < idx:
                assert e["title"] in shared, f"mandatory not revealed by {rnd['id']}"
        if rnd["type"] == "investigation":
            _investigate(g, rnd, held)
            for p in g.players:
                for card in g.state(p)["evidence"]["mine"][:share_per_round]:
                    assert g.share(p, card["ref"]).status_code == 200
        else:
            assert "investigation" not in s
            r = g.inv(g.players[0], location=g.scen["locations"][0]["id"])
            assert r.status_code == 409 and r.json()["error"]["code"] == "not_investigation_stage"
        if on_round:
            on_round(g, rnd, held)
        sweep()
        if mode == "all_ready":
            g.ready_all()
        else:
            g.step()
    s = g.state(g.host)
    flows.check_phase(s, "r-vote", "vote", "timer")
    flows.check_private_updates(g)
    final = flows.vote_phase(g, outcome)
    sweep()
    return final, held


def biggest(g: G) -> dict[str, int]:
    """경로 종류별 가장 큰 JSON 응답 크기(바이트)."""
    out: dict[str, int] = {}
    for _, path, text in g.responses:
        key = "role" if path == "me/role" else "state" if path == "state" else None
        if key:
            out[key] = max(out.get(key, 0), len(text.encode("utf-8")))
    return out


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))
