"""손상·누락·잘못된 형식·과대 이미지 처리.

내용·확장자·용량 결함(C-1)은 검증기가 거부한다.
"""
import pytest

from app.scenario.loader import load_package

from . import driver
from .conftest import generate

@pytest.fixture(scope="module")
def broken(tmp_path_factory):
    return generate.build_broken(tmp_path_factory.mktemp("syn-broken"), "normal")


@pytest.mark.parametrize("case", ["missing-file", "case-mismatch"])
def test_validator_rejects_bad_reference_and_server_excludes_it(broken, make_env, case):
    pkg = load_package(broken[case])
    assert not pkg.ok
    assert {i.code for i in pkg.errors} <= {"ASSET_MISSING", "ASSET_PATH_INVALID"}
    env = make_env(broken[case].parent)
    assert env.client.get("/api/scenarios").json() == []
    r = env.client.post("/api/rooms", json={"requestId": "00000000-0000-4000-8000-000000000001", "scenarioId": "syn-defense",
                                            "players": 4, "nickname": "방장"})
    assert 400 <= r.status_code < 500


@pytest.mark.parametrize("case", ["truncated", "garbage", "zero-byte", "ext-gif", "ext-svg", "oversize"])
def test_validator_should_reject(broken, case):
    assert not load_package(broken[case]).ok


def test_files_removed_after_load_give_plain_404_and_game_finishes(tmp_path, make_env):
    root = tmp_path / "live"
    scen = generate.build_one(root, "syn-defense", "normal", None)
    env = make_env(root)
    g = driver.create(env, "syn-defense", 4)
    for f in (scen / "assets").rglob("*.png"):
        f.unlink()
    assert env.client.get("/api/scenarios/syn-defense/poster").status_code == 404
    p = g.players[0]
    urls = [d["url"] for d in driver.image_dtos(g.state(p))]
    assert urls
    for url in urls:
        r = g.client.get(url, headers=p.h)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
        assert "assets" not in r.json()["error"]["message"]
    final, _ = driver.play(g, "caught")
    assert final["room"]["status"] == "FINISHED"
