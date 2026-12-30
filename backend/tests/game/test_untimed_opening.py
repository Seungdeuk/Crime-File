import pytest

from app.scenario.models import Round


def opening(ctx, size, modes):
    rv = ctx.catalog.by_id("ep00-lost-trophy").variants[size]
    steps = [
        Round(id=f"opening-{i}", type=kind, title="합성", mcText="합성 안내", durationSec=10, advance={"mode": mode})
        for i, (kind, mode) in enumerate(zip(("briefing", "role_read", "introduction"), modes))
    ]
    rv.rounds[:] = steps + rv.rounds[next(i for i, r in enumerate(rv.rounds) if r.type == "investigation"):]


@pytest.mark.parametrize("size", [4, 5, 6])
def test_untimed_opening(ctx, mkgame, size):
    opening(ctx, size, ["all_ready"] * 3)
    g = mkgame(size)
    for index in (0, 1):
        for p in g.players:
            state = g.state(p)
            assert ("characterId" in state["you"]) == bool(index)
            assert all(("characterId" in row) == bool(index) for row in state["players"])
            assert not state["roundReady"].get("members")
            role = g.client.get(f"/api/rooms/{g.code}/me/role", headers=p.h)
            assert role.status_code == (200 if index else 409)
        assert g.post(g.host, "pause").status_code == 409
        assert g.post(g.host, "resume").status_code == 409
        for p in g.players[:-1]:
            assert g.post(p, "round/ready").status_code == 200
        g.clock.advance(60_000)
        g.tick()
        state = g.state(g.host)
        assert state["phase"]["roundIndex"] == index
        assert "endsAt" not in state["phase"]
        assert state["roundReady"]["count"] == size - 1
        assert g.post(g.players[-1], "round/ready").status_code == 200
    assert g.row()["ends_at"] == g.clock.now_ms() + 10_000
    assert g.row()["pause_count"] == 0
    g.to_deadline()
    assert g.state(g.host)["phase"]["type"] == "investigation"


@pytest.mark.parametrize("first,second", [("timer", "all_ready"), ("all_ready", "timer")])
def test_mixed_opening_keeps_deadlines(ctx, mkgame, first, second):
    opening(ctx, 5, [first, second, "timer"])
    g = mkgame()
    assert g.char(g.host)
    for index in (0, 1):
        assert g.rid_of() == index
        assert g.row()["ends_at"] == g.clock.now_ms() + 10_000
        g.to_deadline()

@pytest.mark.parametrize("size", [4, 5, 6])
def test_unanimous_opening_and_main_even_with_first_lines(ctx, mkgame, size):
    opening(ctx, size, ["all_ready"] * 3)
    rv = ctx.catalog.by_id("ep00-lost-trophy").variants[size]
    for character in rv.characters:
        character.role.firstLine = "안녕하세요."
    g = mkgame(size)
    for index in (0, 1):
        for p in g.players[:-1]:
            assert g.post(p, "round/ready").status_code == 200
        assert g.rid_of() == index
        assert g.post(g.players[-1], "round/ready").status_code == 200
    threshold = size
    assert g.state(g.host)["roundReady"]["requiredCount"] == threshold
    for p in g.players[:threshold - 1]:
        assert g.post(p, "round/ready").status_code == 200
    assert g.rid_of() == 2
    assert g.state(g.host)["roundReady"]["count"] == size - 1
    assert g.post(g.host, "round/unready").status_code == 200
    assert g.post(g.players[threshold - 1], "round/ready").status_code == 200
    assert g.rid_of() == 2
    assert g.post(g.host, "round/ready").status_code == 200
    assert g.rid_of() == 3
    g.walk_to("r-vote")
    assert g.post(g.host, "round/ready").status_code == 409
    assert g.round_id() == "r-vote"
