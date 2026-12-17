import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .conftest import SYN, Helper, board, make_settings, note, star, suspect, char_of
from tests.integration.helpers import rid


@pytest.mark.skipif(not SYN.exists(), reason="synthetic scenario not available yet")
def test_board_with_synthetic_location_scenario(tmp_path, clock):
    root = SYN.parent.parent
    app = create_app(make_settings(tmp_path, clock, roots=[root]))
    ctx = app.state.ctx
    pkg = next((p for p in ctx.catalog.packages if p.ok and p.scenario is not None and p.scenario.id == "syn-location"), None)
    if pkg is None:
        pytest.skip("synthetic scenario not loadable as a package")
    size = sorted(pkg.variants)[0]
    with TestClient(app) as c:
        r = c.post("/api/rooms", json={"requestId": rid(), "scenarioId": "syn-location", "players": size, "nickname": "방장"})
        assert r.status_code == 201, r.text
        from tests.integration.helpers import Room, P
        j = r.json()
        room = Room(c, j["roomCode"], [P(j["playerId"], j["token"], j["seatNo"], "방장")], size)
        for i in range(1, size):
            room.join(f"참가자{i}")
        room.ready_all()
        room.start()
        h = Helper(ctx)
        p = room.players[1]
        ref = h.give(room, p, 0)
        assert note(room, p, "합성 메모", 0).status_code == 200
        assert star(room, p, ref).json()["starred"] == [ref]
        assert star(room, room.players[2], ref).status_code == 404
        assert suspect(room, p, char_of(room, room.players[2])).status_code == 200
        assert suspect(room, p, char_of(room, p)).status_code == 400
