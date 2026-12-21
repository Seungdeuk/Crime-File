"""터널 없이 임시 빌드, 합성 카탈로그, 임시 DB로 공개 경계를 검사한다."""
import json
import shutil
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.scenario.loader import load_package
from app.tunnel import create_app

ORIGIN = "https://game.example.test"
SYN = Path(__file__).resolve().parents[1] / "fixtures/scenarios/syn-location"
MARKER = "TEST_ONLY_DO_NOT_SERVE"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "licenses").mkdir()
    for name in ("index.html", "favicon.svg", "assets/index-D2ZY6_aM.js", "assets/index-QQ2M12qf.css",
                 "assets/test-01234567.woff2", "assets/case-desk-01234567.webp", "assets/clinic-door-01234567.webp", "licenses/D2Coding-OFL.txt"):
        (dist / name).write_text("BUILD", encoding="utf-8")
    for name in (".env", "game.db", "scenario.json", "assets/index-D2ZY6_aM.js.map", "assets/debug.js",
                 "assets/backup.zip", "assets/private.jpg", "assets/private-01234567.webp", "licenses/secret.txt"):
        (dist / name).write_text(MARKER, encoding="utf-8")
    root = tmp_path / "packages"
    shutil.copytree(SYN, root / "syn-location")
    dev = root / "syn-dev"
    shutil.copytree(SYN, dev)
    src = dev / "scenario.json"
    data = json.loads(src.read_text(encoding="utf-8"))
    data.update(id="syn-dev", episode=0, title=MARKER)
    src.write_text(json.dumps(data), encoding="utf-8")
    for name, value in {
        "CRIMEFILE_DIST": str(dist), "SCENARIO_DIR": str(root), "DB_PATH": str(tmp_path / "tmp.db"),
        "SERVER_SECRET": "x" * 48, "PUBLIC_BASE_URL": ORIGIN, "SHOW_DEV_EPISODES": "1",
        "TRUSTED_PROXY": "0", "TRUSTED_PROXY_HOPS": "1", "CORS_ORIGINS": "*",
    }.items():
        monkeypatch.setenv(name, value)
    return dist


@pytest.fixture
def client(setup):
    with TestClient(create_app(), base_url=ORIGIN, follow_redirects=False) as c:
        yield c


def _create(client, scenario="syn-location", headers=None):
    return client.post("/api/rooms", headers=headers, json={
        "scenarioId": scenario, "players": 4, "nickname": "테스트", "requestId": str(uuid.uuid4()),
    })


@pytest.mark.parametrize("value", ["", "http://example.test", "https://a.example/path", "https://a.example?",
                                   "https://bad@a.example", "https://a.example:0", "https://a.example\n.test",
                                   "https://a.example#fragment", "https://a.example;bad"])
def test_reject_invalid_origin(setup, monkeypatch, value):
    monkeypatch.setenv("PUBLIC_BASE_URL", value)
    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
        create_app()


@pytest.mark.parametrize("key", ["CRIMEFILE_DIST", "SCENARIO_DIR", "DB_PATH", "SERVER_SECRET"])
def test_no_default_data_or_dev_secret(setup, monkeypatch, key):
    monkeypatch.delenv(key)
    with pytest.raises(RuntimeError, match=key):
        create_app()


def test_missing_build_does_not_serve_another_folder(setup, monkeypatch):
    monkeypatch.setenv("CRIMEFILE_DIST", str(setup.parent))
    with pytest.raises(RuntimeError, match="CRIMEFILE_DIST"):
        create_app()


def test_build_and_security_headers(client):
    for path in ("/", "/episodes/syn-location", "/episodes/syn-location/", "/r/ABC123", "/r/abc123/",
                 "/favicon.svg", "/assets/index-D2ZY6_aM.js", "/assets/index-QQ2M12qf.css",
                 "/assets/test-01234567.woff2", "/assets/case-desk-01234567.webp", "/assets/clinic-door-01234567.webp", "/licenses/D2Coding-OFL.txt"):
        r = client.get(path)
        assert r.status_code == 200 and r.text == "BUILD"
        assert client.head(path).content == b""
    for path in ("/", "/api/health", "/api/scenarios", "/api/rooms/ABC123/state", "/admin", "/assets/missing"):
        h = client.get(path).headers
        assert "no-store" in h["cache-control"]
        assert h["referrer-policy"] == "no-referrer" and h["x-frame-options"] == "DENY"
        assert h["x-content-type-options"] == "nosniff"
        assert "max-age=" in h["strict-transport-security"]
        assert "connect-src 'self' wss://game.example.test;" in h["content-security-policy"]
        assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert client.get("/api/health").json() == {"ok": True}
    assert client.head("/api/health").status_code == 405
    assert client.get("/api/config").json() == {"publicBaseUrl": ORIGIN}


def test_public_webp_without_os_mime_mapping(client, monkeypatch):
    import mimetypes

    mimetypes.guess_type("test.webp")  # 이 플랫폼의 기본 매핑을 먼저 초기화한다.
    monkeypatch.delitem(mimetypes.types_map, ".webp", raising=False)
    for name in ("case-desk", "clinic-door"):
        path = f"/assets/{name}-01234567.webp"
        for request in (client.get, client.head):
            response = request(path)
            assert response.status_code == 200
            assert response.headers["content-type"] == "image/webp"
            assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get("/assets/private-01234567.webp").status_code == 404


def test_no_spa_fallback_or_file_exposure(client):
    for path in ("/docs", "/redoc", "/openapi.json", "/admin", "/api/admin", "/api/unknown", "/index.html",
                 "/.env", "/game.db", "/scenario.json", "/assets/index-D2ZY6_aM.js.map", "/assets/debug.js",
                 "/assets/backup.zip", "/assets/private.jpg", "/assets/private-01234567.webp", "/licenses/secret.txt", "/assets/private/foo.png",
                 "/assets/%2e%2e%2f.env", "/assets/..%5Cgame.db", "/assets/index-D2ZY6_aM.js%00",
                 "/assets/index-D2ZY6_aM.js%0A", "/assets/index-D2ZY6_aM.js%3Asecret",
                 "/r/not.a.room", "/episodes/unknown", "/assets/test-99999999.woff2"):
        r = client.get(path)
        assert r.status_code == 404 and MARKER not in r.text and "BUILD" not in r.text


def test_development_package_is_inaccessible_even_by_id(client, setup):
    assert load_package(setup.parent / "packages" / "syn-dev").ok
    assert [item["id"] for item in client.get("/api/scenarios").json()] == ["syn-location"]
    for path in ("/episodes/syn-dev", "/api/scenarios/syn-dev", "/api/scenarios/syn-dev/poster"):
        assert client.get(path).status_code == 404
    assert _create(client, "syn-dev").status_code == 404


def test_http_boundaries(client):
    for headers in ({"Host": "other.test"}, {"Origin": "null"}, {"Origin": "https://other.test"},
                    {"X-Forwarded-Proto": "http, https"}, [("Origin", ORIGIN), ("Origin", ORIGIN)]):
        r = client.get("/api/health", headers=headers)
        assert r.status_code == 403 and "no-store" in r.headers["cache-control"]
    plain = {"X-Forwarded-Proto": "http"}
    r = client.get("/r/ABC123?q=discard", headers=plain)
    assert r.status_code == 308 and r.headers["location"] == ORIGIN + "/r/ABC123"
    assert _create(client, headers=plain).status_code == 403
    assert _create(client, headers={"Origin": "https://other.test"}).status_code == 403
    allowed = client.get("/api/health", headers={"Origin": ORIGIN, "X-Forwarded-Proto": "https"})
    assert allowed.status_code == 200 and allowed.headers["access-control-allow-origin"] == ORIGIN
    assert client.post("/api/rooms", content=b"x" * 17000).status_code == 413


def test_untrusted_address_if_hops_not_explicit(setup, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY", "1")
    monkeypatch.delenv("TRUSTED_PROXY_HOPS")
    with TestClient(create_app(), base_url=ORIGIN) as c:
        assert _create(c, headers={"CF-Connecting-IP": "192.0.2.2"}).status_code == 201
        assert list(c.app.state.ctx.lobby_owners) == ["testclient"]


def test_production_requires_postgres_and_catalog(setup, monkeypatch, tmp_path):
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app(cloud_run=True)
    monkeypatch.setenv("DATABASE_URL", "invalid")
    monkeypatch.setenv("SCENARIO_DIR", str(tmp_path / "empty"))
    with pytest.raises(RuntimeError, match="시나리오"):
        create_app(cloud_run=True)


def test_production_never_aborts_existing_room_on_bad_mount(setup, pg_url, monkeypatch):
    from app.db.postgres import initialize
    import psycopg

    initialize(pg_url)
    monkeypatch.setenv("DATABASE_URL", pg_url)
    monkeypatch.setenv("DB_AUTO_INIT", "0")
    monkeypatch.setenv("TRUSTED_PROXY", "1")
    with TestClient(create_app(cloud_run=True), base_url=ORIGIN) as c:
        assert _create(c, headers={"CF-Connecting-IP": "192.0.2.2"}).status_code == 201
        assert list(c.app.state.ctx.lobby_owners) == ["testclient"]
    with psycopg.connect(pg_url, autocommit=True) as db:
        db.execute("UPDATE rooms SET scenario_id='missing-test-package'")
        with pytest.raises(RuntimeError, match="시나리오"):
            create_app(cloud_run=True)
        assert db.execute("SELECT status FROM rooms").fetchall() == [("LOBBY",)]


def test_rest_and_websocket_share_session(client):
    r = _create(client)
    assert r.status_code == 201
    session = r.json()
    code = session["roomCode"]
    assert session["joinUrl"] == f"{ORIGIN}/r/{code}"
    base = f"/api/rooms/{code}"
    ws_url = "wss://game.example.test" + base + "/ws"
    assert client.get(base + "/state").status_code == 401
    assert client.get(base + "/assets/truth").status_code == 401
    state = client.get(base + "/state", headers={"Authorization": "Bearer " + session["token"]}).json()
    for headers in ({}, {"Origin": "https://other.test"}, {"Origin": ORIGIN, "Host": "other.test"},
                    {"Origin": ORIGIN, "X-Forwarded-Proto": "http"}):
        with pytest.raises(WebSocketDisconnect) as rejected:
            with client.websocket_connect(ws_url, headers=headers):
                pytest.fail("허용되지 않은 소켓을 수락했습니다")
        assert rejected.value.code == 1008
    with client.websocket_connect(ws_url, headers={"Origin": ORIGIN}) as ws:
        ws.send_json({"type": "auth", "token": session["token"]})
        frame = ws.receive_json()
        assert frame["type"] == "state" and frame["payload"]["you"] == state["you"]
        assert frame["payload"]["room"] == state["room"]


@pytest.mark.parametrize(("trusted", "hops", "values", "expected"), [
    ("0", "1", ["192.0.2.2"], "testclient"),
    ("1", "2", ["192.0.2.2"], "testclient"),
    ("1", "1", [], "testclient"),
    ("1", "1", ["192.0.2.2, 192.0.2.3"], "testclient"),
    ("1", "1", ["192.0.2.2", "192.0.2.3"], "testclient"),
    ("1", "1", ["fe80::1%iface"], "testclient"),
    ("1", "1", ["192.0.2.2"], "192.0.2.2"),
    ("1", "1", ["2001:db8:0:0::1"], "2001:db8::1"),
])
def test_only_one_explicitly_trusted_address(setup, monkeypatch, trusted, hops, values, expected):
    monkeypatch.setenv("TRUSTED_PROXY", trusted)
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", hops)
    with TestClient(create_app(), base_url=ORIGIN) as c:
        headers = [("X-Forwarded-For", "192.0.2.9")] + [("CF-Connecting-IP", value) for value in values]
        assert _create(c, headers=headers).status_code == 201
        assert list(c.app.state.ctx.lobby_owners) == [expected]
