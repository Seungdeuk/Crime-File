"""Evidence image route + no static asset serving."""
import json
from contextlib import closing

import pytest

from .harness import ASSET_SENT, P, rid

PNG = b"\x89PNG\r\n\x1a\n"
IMG_EV = {4: "ev-photo-rack", 5: "ev-photo-shelf", 6: "ev-photo-bag"}


def _db(app):
    return closing(app.state.ctx.connect())


def _room_id(conn, code):
    return conn.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()["id"]


def _sig(r):
    return (r.status_code, r.text, r.headers.get("content-type"), r.headers.get("cache-control"))


def _ref(app, conn, code, ev):
    from app.services.refs import evidence_ref
    return evidence_ref(app.state.ctx, _room_id(conn, code), ev)


@pytest.mark.parametrize("size", [4, 5, 6])
def test_image_only_for_investigator_or_shared_and_headers(rc, mk, app, size):
    g = mk(size, start=True)
    ev = IMG_EV[size]
    a, b, c = g.players[0], g.players[1], g.players[2]
    with _db(app) as conn:
        ref = _ref(app, conn, g.code, ev)
    url = f"assets/evidence/{ref}"
    before = [g.get(p, url) for p in g.players]
    assert all(r.status_code == 404 for r in before)
    with _db(app) as conn:
        rid_ = _room_id(conn, g.code)
        conn.execute("INSERT INTO investigations (room_id, player_id, evidence_id, location_id, round_id, created_at) "
                     "VALUES (?,?,?,?,?,?)", (rid_, a.id, ev, "storage", "r-inv2", 1))
    ok = g.get(a, url)
    assert ok.status_code == 200
    assert ok.content[:8] == PNG
    assert ok.headers["content-type"] == "image/png"
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert ok.headers["cache-control"] == "private, no-store"
    assert "content-disposition" not in ok.headers
    assert ASSET_SENT not in json.dumps(dict(ok.headers))
    # everyone else: the very same answer as a nonexistent evidence ref
    nonexist = g.get(b, "assets/evidence/e" + "0" * 16)
    for p in (b, c):
        r = g.get(p, url)
        assert r.status_code == 404 and _sig(r) == _sig(nonexist)
    # exists, but not an image / not in this variant / internal id instead of the opaque ref
    other_variant = next(v for k, v in IMG_EV.items() if k != size)
    with _db(app) as conn:
        tails = [f"assets/evidence/{_ref(app, conn, g.code, eid)}" for eid in ("ev-key-log", other_variant)]
    for tail in tails + [f"assets/evidence/{ev}"]:
        r = g.get(b, tail)
        assert _sig(r) == _sig(nonexist), tail
    # shared box opens it for everyone in THIS room
    with _db(app) as conn:
        conn.execute("INSERT INTO shared_evidence (room_id, evidence_id, shared_by_player_id, round_id, created_at) "
                     "VALUES (?,?,?,?,?)", (_room_id(conn, g.code), ev, a.id, "r-inv2", 1))
    for p in g.players:
        r = g.get(p, url)
        assert r.status_code == 200 and r.content[:8] == PNG
    # a second room with the same scenario gets nothing from the first room's rows (and refs differ per room)
    g2 = mk(size, start=True)
    with _db(app) as conn:
        assert _ref(app, conn, g2.code, ev) != ref
    for p in g2.players:
        assert g2.get(p, url).status_code == 404
    # other room's token cannot fetch from room 1 even though shared there
    assert rc.get(g2.host, f"/api/rooms/{g.code}/{url}").status_code == 401
    # unauthenticated: 401, never bytes
    r = rc.get(None, g.url(url))
    assert r.status_code == 401 and r.content[:4] != PNG[:4]


def test_investigation_row_of_other_room_player_does_not_leak(rc, mk, app):
    g1, g2 = mk(5, start=True), mk(5, start=True)
    with _db(app) as conn:
        conn.execute("INSERT INTO investigations (room_id, player_id, evidence_id, location_id, round_id, created_at) "
                     "VALUES (?,?,?,?,?,?)", (_room_id(conn, g1.code), g1.host.id, "ev-photo-shelf", "storage", "r-inv2", 1))
        r1, r2 = _ref(app, conn, g1.code, "ev-photo-shelf"), _ref(app, conn, g2.code, "ev-photo-shelf")
    assert g1.get(g1.host, f"assets/evidence/{r1}").status_code == 200
    for p in g2.players:
        assert g2.get(p, f"assets/evidence/{r2}").status_code == 404
        assert g2.get(p, f"assets/evidence/{r1}").status_code == 404
    assert g1.get(g1.players[1], f"assets/evidence/{r1}").status_code == 404


TRAVERSAL = [
    "..", "../..", "..%2F..%2Fscenario.json", "%2e%2e%2fscenario.json", "..%5Cscenario.json", "%252e%252e%252f",
    "ev-photo-shelf%00", "ev-photo-shelf%0a", "EV-PHOTO-SHELF", "ev-photo-shelf.", "ev-photo-shelf/", "ev photo shelf",
    "ev-photo-shelf%2F..%2Fev-key-log", "ev_photo_shelf", "private%2Fep00-photo.png", "SENTINEL_asset_file.png",
    "private/SENTINEL_asset_file.png", "a" * 300, "%E2%80%AE", "ev-photo-shelf%20", "~", "%00", "*", "ev-photo-shelf;x=1",
]


def test_evidence_id_path_traversal_and_odd_ids(rc, mk, app):
    g = mk(5, start=True)
    with _db(app) as conn:      # even for a viewer who is allowed to see the real image
        conn.execute("INSERT INTO investigations (room_id, player_id, evidence_id, location_id, round_id, created_at) "
                     "VALUES (?,?,?,?,?,?)", (_room_id(conn, g.code), g.host.id, "ev-photo-shelf", "storage", "r-inv2", 1))
    for tid in TRAVERSAL:
        r = rc.get(g.host, f"/api/rooms/{g.code}/assets/evidence/{tid}")
        assert r.status_code in (404, 405), (tid, r.status_code)
        assert r.content[:4] != PNG[:4]
        assert "image" not in r.headers.get("content-type", ""), tid
    # evidence listing / direct file forms do not exist
    for tail in ("evidence", "evidence/", "evidence/ev-photo-shelf", "evidence/ev-photo-shelf/image", "assets", "assets/private",
                 "assets/evidence", "assets/evidence/"):
        r = rc.get(g.host, f"/api/rooms/{g.code}/{tail}")
        assert r.status_code in (404, 405)
        assert "SENTINEL" not in r.text


STATIC_PROBES = [
    "/assets/private/SENTINEL_asset_file.png", "/assets/private/ep00-photo.png", "/assets/", "/static/private/SENTINEL_asset_file.png",
    "/static/", "/backend/scenarios/ep00-lost-trophy/assets/private/SENTINEL_asset_file.png",
    "/backend/scenarios/ep00-lost-trophy/scenario.json", "/scenarios/ep00-lost-trophy/scenario.json",
    "/scenarios/ep00-lost-trophy/variants/5.json", "/ep00-lost-trophy/variants/5.json",
    "/api/assets/private/SENTINEL_asset_file.png", "/api/static/x",
    "/api/scenarios/ep00-lost-trophy/assets/private/SENTINEL_asset_file.png",
    "/api/scenarios/ep00-lost-trophy/variants/5.json",
    "/../backend/scenarios/ep00-lost-trophy/scenario.json", "/%2e%2e/%2e%2e/backend/scenarios/ep00-lost-trophy/scenario.json",
    "/assets/%2e%2e/%2e%2e/backend/app/main.py", "/assets/..%2f..%2fbackend%2fapp%2fsettings.py",
    "/static/..%5c..%5cbackend%5capp%5csettings.py", "/%252e%252e/backend/app/settings.py",
    "/api/../backend/scenarios/ep00-lost-trophy/scenario.json", "/backend/data/crimefile.db", "/crimefile.db",
    "/.env", "/.git/config", "/openapi.json", "/docs", "/redoc", "/api/openapi.json", "/api/docs",
    "/assets/private/SENTINEL_asset_file.png?download=1", "//assets/private/SENTINEL_asset_file.png",
]


@pytest.mark.parametrize("path", STATIC_PROBES)
def test_no_static_route_serves_assets_or_files(client, path):
    r = client.get(path)
    assert r.status_code in (404, 405), (path, r.status_code, r.text[:80])
    assert r.content[:4] != PNG[:4]
    assert "SENTINEL" not in r.text and "scenarioId" not in r.text
    assert r.headers.get("content-type", "").startswith("application/json")


def _walk_routes(routes):
    for r in routes:
        yield r
        sub = getattr(r, "routes", None) or getattr(getattr(r, "original_router", None), "routes", None)
        if sub:
            yield from _walk_routes(sub)


def test_route_table_has_no_static_mounts(app):
    from starlette.routing import Mount
    from starlette.staticfiles import StaticFiles
    for r in _walk_routes(app.routes):
        assert not isinstance(r, Mount) and not isinstance(getattr(r, "app", None), StaticFiles), r
        assert "static" not in type(r).__name__.lower()
    for path in app.openapi()["paths"]:
        assert path.startswith("/api/"), path


def test_every_json_route_is_bound_to_a_strict_dto(app):
    """response_model is set for every route (image route excepted) and all DTO schemas forbid extra fields."""
    from .harness import FORBIDDEN_KEYS
    o = app.openapi()
    for path, ops in o["paths"].items():
        for method, d in ops.items():
            ok = d["responses"].get("200") or d["responses"].get("201")
            schema = ok.get("content", {}).get("application/json", {}).get("schema")
            if "/assets/" in path or path.endswith("/poster"):
                assert not schema          # binary route: no JSON model, headers set by hand
                continue
            assert schema, (method, path, "route has no response_model")
    # DTO classes: extra=forbid and no spoiler-ish field names (OpenAPI shows `additionalProperties: true` for DTOs because
    # of the wrap model_serializer; that is a documentation artefact, so the pydantic config is checked directly).
    import inspect
    import app.views.common as common, app.views.role as role, app.views.state as state
    import app.views.game_dto as game_dto, app.views.board as board_v, app.views.evidence as evidence_v
    import app.views.phase as phase_v, app.views.result as result_v, app.views.assets as assets_v
    from app.views.base import DTO
    # field names that are legitimate ONLY on one specific DTO class (contract 3.4 / 2.5): nowhere else
    allowed_on = {
        "StateDTO": {"evidence"},                      # viewer-scoped boxes only
        "EvidenceCardDTO": {"content"},
        "EvidenceContentDTO": {"caption"},
        "SealedCardDTO": {"teaser"},
        "ResultDTO": {"truth", "culpritId"},
        "RoleCardDTO": {"timeline"},                    # own role only (Phase 7)
        "TruthDTO": {"motive", "timeline", "keyEvidence", "endings"},
        "CharacterSecretDTO": {"motive"},               # nested in TruthDTO only (FINISHED, Phase 6)
        "EvidenceRecordItemDTO": {"content"},           # same (post-game evidence record)
    }
    seen = 0
    done = set()
    for mod in (common, role, state, game_dto, board_v):
        for name, cls in inspect.getmembers(mod, inspect.isclass):
            if issubclass(cls, DTO) and cls is not DTO and cls not in done:
                done.add(cls)
                seen += 1
                assert cls.model_config.get("extra") == "forbid", cls
                bad = set(cls.model_fields) & (FORBIDDEN_KEYS - allowed_on.get(cls.__name__, set()))
                assert not bad, (cls, bad)
    # the exact-shape contract of the viewer-scoped evidence card: nothing else may ever be added silently
    from .harness import CARD_KEYS, SEALED_KEYS, CONTENT_KEYS
    assert set(game_dto.EvidenceCardDTO.model_fields) == CARD_KEYS
    assert set(game_dto.SealedCardDTO.model_fields) == SEALED_KEYS
    # 기존 비상호작용 합성 자료의 응답 허용 목록은 그대로 제한한다.
    interactive = {"interaction", "audioUrl", "audioCaption", "assemblyHint"}
    assert set(game_dto.EvidenceContentDTO.model_fields) == CONTENT_KEYS | interactive
    assert all(game_dto.EvidenceContentDTO.model_fields[key].default is None for key in interactive)
    # no view builder module declares response models of its own outside DTO (no raw dict leakage via helper modules)
    for mod in (evidence_v, phase_v, result_v, assets_v):
        for name, cls in inspect.getmembers(mod, inspect.isclass):
            if cls.__module__ == mod.__name__:
                assert issubclass(cls, DTO), (mod.__name__, name)
    assert seen >= 30


def test_asset_policy_function_denies_everything_but_evidence(rc, mk, app):
    from app.services.asset_access import can_view_asset
    g = mk(5, start=True)
    with _db(app) as conn:
        rid_ = _room_id(conn, g.code)
        for ref in ("portrait:owner", "scene:lane", "poster", "evidence:", "", ":", "public/x.png", "evidence",
                    "private/SENTINEL_asset_file.png", "solution:truth", "evidence-x:ev-photo-shelf"):
            assert can_view_asset(conn, app.state.ctx, g.host.id, rid_, ref) is False, ref
        assert can_view_asset(conn, app.state.ctx, "nobody", rid_, "evidence:ev-photo-shelf") is False
