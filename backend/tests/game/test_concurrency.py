"""동시 tick/투표/완료/멱등 요청: 전이는 한 번, SQLite 직렬화 정합성."""
import threading
from contextlib import closing

from app.auth import AuthedPlayer
from app.services import game


def run_threads(n, fn):
    barrier = threading.Barrier(n)
    out, errs = [None] * n, []

    def w(i):
        try:
            barrier.wait()
            out[i] = fn(i)
        except Exception as e:  # noqa: BLE001
            errs.append(e)
            out[i] = e

    ts = [threading.Thread(target=w, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    return out, errs


def authed(g, p):
    return AuthedPlayer(p.id, g.room_id, p.seat, 1)


def test_concurrent_ensure_current_one_transition(mkgame, clock):
    g = mkgame(5)
    clock._now = g.row()["ends_at"]
    v0, seq0 = g.row()["version"], g.row()["phase_seq"]

    def f(i):
        with closing(g.ctx.connect()) as c:
            return game.ensure_current(c, g.ctx, g.room_id)

    out, errs = run_threads(8, f)
    assert not errs, errs
    assert out.count(True) == 1
    row = g.row()
    assert row["round_index"] == 1 and row["version"] == v0 + 1 and row["phase_seq"] == seq0 + 1


def test_concurrent_tick_all_and_state_reads(mkgame, clock):
    g = mkgame(5)
    clock._now = g.row()["ends_at"]

    def f(i):
        if i % 2:
            return g.tick()
        with closing(g.ctx.connect()) as c:
            return game.ensure_current(c, g.ctx, g.room_id)

    out, errs = run_threads(8, f)
    assert not errs, errs
    assert g.row()["round_index"] == 1


def test_concurrent_votes_close_once(mkgame):
    g = mkgame(6)
    g.walk_to("r-vote")
    chars = {p.id: g.char(p) for p in g.players}
    cu = g.culprit_id
    other = next(c for c in g.rv.cast if c != cu)

    def f(i):
        p = g.players[i]
        with closing(g.ctx.connect()) as c:
            return game.cast_vote(c, g.ctx, authed(g, p), request_id=f"00000000-0000-4000-8000-{i:012d}", fp=f"fp{i}",
                                  target=cu if chars[p.id] != cu else other)

    out, errs = run_threads(6, f)
    assert not errs, errs
    assert all(not o.duplicate for o in out)
    row = g.row()
    assert row["status"] == "RESULT" and row["reveal_step"] == 1 and row["winner"] == "suspects"
    assert len(g.q("SELECT * FROM votes")) == 6
    assert len(g.q("SELECT * FROM events WHERE type='vote_closed'")) == 1


def test_same_request_concurrent_executes_once(mkgame):
    g = mkgame(5)
    g.walk_to("r-vote")
    p = g.players[1]
    t = next(c for c in g.rv.cast if c != g.char(p))

    def f(i):
        with closing(g.ctx.connect()) as c:
            return game.cast_vote(c, g.ctx, authed(g, p), request_id="77777777-7777-4777-8777-777777777777", fp="same",
                                  target=t)

    out, errs = run_threads(6, f)
    assert not errs, errs
    assert sorted(o.duplicate for o in out) == [False] + [True] * 5
    assert len(g.q("SELECT * FROM votes")) == 1
    assert len(g.q("SELECT * FROM events WHERE type='voted'")) == 1


def test_concurrent_conflicting_votes_one_wins(mkgame):
    g = mkgame(5)
    g.walk_to("r-vote")
    p = g.players[1]
    ts = [c for c in g.rv.cast if c != g.char(p)][:3]

    def f(i):
        with closing(g.ctx.connect()) as c:
            try:
                return game.cast_vote(c, g.ctx, authed(g, p), request_id=f"00000000-0000-4000-8000-{i:012d}", fp=f"f{i}",
                                      target=ts[i % 3])
            except Exception as e:  # noqa: BLE001
                return e

    out, _ = run_threads(6, f)
    ok = [o for o in out if not isinstance(o, Exception) and not o.duplicate]
    assert len(ok) == 1
    assert all(getattr(o, "code", "") == "already_voted" or not isinstance(o, Exception) for o in out)
    assert len(g.q("SELECT * FROM votes")) == 1


def test_concurrent_ready_advances_once(mkgame):
    g = mkgame(6)
    g.connect()

    def f(i):
        p = g.players[i]
        with closing(g.ctx.connect()) as c:
            return game.round_ready(c, g.ctx, authed(g, p), request_id=f"00000000-0000-4000-8000-{i:012d}", fp=f"r{i}")

    out, errs = run_threads(6, f)
    assert not errs, errs
    row = g.row()
    assert row["round_index"] == 1 and len(g.q("SELECT * FROM events WHERE type='advanced'")) == 1


def test_concurrent_pause_requests_one_pause(mkgame):
    g = mkgame(5)

    def f(i):
        with closing(g.ctx.connect()) as c:
            try:
                return game.pause(c, g.ctx, authed(g, g.host), request_id=f"00000000-0000-4000-8000-{i:012d}", fp=f"p{i}")
            except Exception as e:  # noqa: BLE001
                return e

    out, _ = run_threads(5, f)
    assert sum(1 for o in out if not isinstance(o, Exception)) == 1
    assert g.row()["pause_count"] == 1
