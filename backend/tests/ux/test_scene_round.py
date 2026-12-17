"""사건 현장(`scene`) 라운드: 그림은 그 라운드에 도달한 뒤에만 열리고, 증거 획득 규칙은 그대로다."""
import json
import struct
import zlib

from fastapi.testclient import TestClient

from app.scenario.loader import load_package
from tests.investigation.helpers import make_env, new_game

from .support import build

def _png() -> bytes:
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    head = bytes([137]) + b"PNG" + bytes([13, 10, 26, 10])
    return (head + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes([0, 16, 16, 16]))) + chunk(b"IEND", b""))


PNG = _png()


def _scene_root(tmp_path, *, image: bool = True, before_investigation: bool = True):
    root = build(tmp_path)
    d = root / "syn-location"
    path = d / "scenario.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    first = next(i for i, r in enumerate(data["rounds"]) if r["type"] == "investigation")
    scene = {"id": "r-scene", "type": "scene", "title": "사건 현장", "mcText": "현장을 살펴보세요.",
             "durationSec": 600, "advance": {"mode": "all_ready"}}
    if image:
        (d / "assets" / "public").mkdir(parents=True, exist_ok=True)
        (d / "assets" / "public" / "scene.png").write_bytes(PNG)
        scene["image"] = "public/scene.png"
    data["rounds"].insert(first if before_investigation else 0, scene)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return root, data


def _codes(root):
    return {i.code for i in load_package(root / "syn-location").issues}


def test_scene_image_is_closed_until_the_round_and_stays_after(tmp_path):
    root, data = _scene_root(tmp_path)
    app, clock = make_env(tmp_path, root, "scene")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-location", root / "syn-location", 4)
        ids = [r["id"] for r in data["rounds"]]
        url = f"/api/rooms/{g.code}/assets/round/r-scene"

        def fetch(p):
            return client.get(url, headers={"Authorization": f"Bearer {p.token}"})

        for p in g.players:
            assert "scene" not in (g.state(p).get("images") or {}) or g.state(p)["images"]["scene"] is None
            assert fetch(p).status_code == 404
        for round_id in ("r-scene", ids[ids.index("r-scene") + 2]):
            g.goto(round_id)
            for p in g.players:
                scene = g.state(p)["images"]["scene"]
                assert scene["url"].endswith("/round/r-scene")
                assert client.get(scene["url"], headers={"Authorization": f"Bearer {p.token}"}).status_code == 200
        assert client.get(url).status_code == 401


def test_scene_round_gives_no_evidence(tmp_path):
    root, _ = _scene_root(tmp_path)
    app, clock = make_env(tmp_path, root, "scene2")
    with TestClient(app) as client:
        g = new_game(client, app, clock, "syn-location", root / "syn-location", 4)
        g.goto("r-scene")
        st = g.state(g.players[0])
        assert st["phase"]["type"] == "scene"
        assert not st.get("investigation")
        assert not (st.get("evidence") or {}).get("mine")


def test_lint_scene_round(tmp_path):
    ok, _ = _scene_root(tmp_path / "a")
    assert not {c for c in _codes(ok) if c.startswith("LINT_SCENE")}
    bad, _ = _scene_root(tmp_path / "b", image=False, before_investigation=False)
    assert {"LINT_SCENE_NO_IMAGE", "LINT_SCENE_NOT_BEFORE_INVESTIGATION"} <= _codes(bad)
