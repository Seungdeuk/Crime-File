"""공개 포스터 API (Phase 4): /api/scenarios/{id}[/poster], hasPoster. 합성 시나리오(syn-location)와 EP.00 만 쓴다."""
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.scenarios import get_package, poster_file
from app.settings import ManualClock, Settings

REPO = Path(__file__).resolve().parents[3]
SYN = REPO / "backend" / "tests" / "fixtures" / "scenarios" / "syn-location"
EP00 = REPO / "backend" / "scenarios" / "ep00-lost-trophy"
SECRET = b"poster-secret-0123456789abcdef-xyz!!"
PNG = SYN / "assets" / "public" / "poster.png"


def _app(tmp_path, roots):
    return create_app(Settings(server_secret=SECRET, db_path=str(tmp_path / "p.db"), scenario_roots=roots,
                               clock=ManualClock(), public_base_url="http://test.local", ticker_enabled=False,
                               show_dev_episodes=True))  # EP.00 도 목록에서 확인한다


@pytest.fixture
def roots(tmp_path):
    root = tmp_path / "scen"
    shutil.copytree(SYN, root / "syn-location")
    shutil.copytree(EP00, root / "ep00-lost-trophy")
    return root


@pytest.fixture
def client(tmp_path, roots):
    with TestClient(_app(tmp_path, [roots])) as c:
        yield c


def test_list_and_detail_have_has_poster_flag_without_paths(client):
    items = {i["id"]: i for i in client.get("/api/scenarios").json()}
    assert items["syn-location"]["hasPoster"] is True
    assert items["ep00-lost-trophy"]["hasPoster"] is False
    d = client.get("/api/scenarios/syn-location")
    assert d.status_code == 200 and d.json() == items["syn-location"]
    assert "poster" not in d.json() and "public/" not in d.text and ".png" not in d.text
    assert "public/" not in client.get("/api/scenarios").text


def test_poster_public_no_auth_cacheable_exact_bytes(client):
    r = client.get("/api/scenarios/syn-location/poster")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content == PNG.read_bytes()
    cc = r.headers["cache-control"]
    assert "public" in cc and "max-age" in cc and "no-store" not in cc
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "no-store" not in client.get("/api/scenarios/syn-location").headers.get("cache-control", "")


def test_poster_missing_or_unknown_is_404_with_error_format(client):
    for path in ("/api/scenarios/ep00-lost-trophy/poster", "/api/scenarios/nope/poster", "/api/scenarios/nope"):
        r = client.get(path)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", path


@pytest.mark.parametrize("sid", ["..", "%2e%2e", "syn-location/../ep00-lost-trophy", "syn-location%2f..%2fx", "SYN-LOCATION",
                                 "syn-location%00", "assets%2fprivate%2ftruth.png", "a" * 200])
def test_poster_id_is_not_a_path(client, sid):
    r = client.get(f"/api/scenarios/{sid}/poster")
    assert r.status_code in (404, 405) and r.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize("tail", ["private/truth.png", "assets/private/truth.png", "poster.png", "poster/../../private/truth.png",
                                  "poster/extra"])
def test_no_other_files_served_through_scenarios_route(client, tail):
    r = client.get(f"/api/scenarios/syn-location/{tail}")
    assert r.status_code == 404 and not r.headers["content-type"].startswith("image/")


def test_poster_in_private_folder_is_never_served(tmp_path, roots):
    f = roots / "syn-location" / "scenario.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["poster"] = "private/truth.png"
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    truth = (roots / "syn-location" / "assets" / "private" / "truth.png").read_bytes()
    app = _app(tmp_path, [roots])
    with TestClient(app) as c:
        # 검증기가 이 시나리오를 제외하거나 (로드 실패), 로드되더라도 포스터는 나가지 않는다
        for r in (c.get("/api/scenarios/syn-location/poster"), c.get("/api/scenarios/syn-location")):
            assert r.content != truth
        ids = [i["id"] for i in c.get("/api/scenarios").json()]
        assert "syn-location" not in ids or c.get("/api/scenarios/syn-location/poster").status_code == 404
    pkg = get_package(app.state.ctx, "syn-location")
    if pkg is not None:
        assert poster_file(app.state.ctx, pkg) is None


def test_poster_file_rejects_private_and_escaping_paths(tmp_path, roots):
    app = _app(tmp_path, [roots])
    ctx = app.state.ctx
    pkg = get_package(ctx, "syn-location")
    assert poster_file(ctx, pkg) is not None
    for bad in ("private/truth.png", "public/../private/truth.png", "../scenario.json", "/etc/passwd", "public/poster.txt",
                "public\poster.png", "public/nonexistent.png"):
        setattr(pkg.scenario, "poster", bad)
        assert poster_file(ctx, pkg) is None, bad
