import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import ManualClock, Settings
from app.services.refs import evidence_ref
from app.services.scenarios import get_variant

from tests.integration.helpers import EP00, SERVER_SECRET, SCENARIO, Room, create_room, full_room, rid, started_room  # noqa: F401

SYN = EP00.parent.parent / "tests" / "fixtures" / "scenarios" / "syn-location" / "scenario.json"


def make_settings(tmp_path, clock, name="board.db", roots=None):
    return Settings(server_secret=SERVER_SECRET, db_path=str(tmp_path / name), scenario_roots=roots or [EP00.parent],
                    clock=clock, public_base_url="http://test.local", trusted_proxy=True)


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def app(tmp_path, clock):
    return create_app(make_settings(tmp_path, clock))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def ctx(app):
    return app.state.ctx


@pytest.fixture
def room(client):
    return started_room(client, 5)


class Helper:
    def __init__(self, ctx):
        self.ctx = ctx

    def sql(self, q, args=()):
        conn = self.ctx.connect()
        try:
            rows = conn.execute(q, args).fetchall()
            return rows
        finally:
            conn.close()

    def room_id(self, room):
        return self.sql("SELECT id FROM rooms WHERE code = ?", (room.code,))[0][0]

    def variant(self, room):
        r = self.sql("SELECT scenario_id, variant FROM rooms WHERE code = ?", (room.code,))[0]
        return get_variant(self.ctx, r[0], r[1])

    def refs(self, room):
        rid_ = self.room_id(room)
        return [evidence_ref(self.ctx, rid_, e.id) for e in self.variant(room).evidence]

    def give(self, room, player, index):
        """플레이어가 조사해 가진 것으로 만든다 (조사 API 없이 테스트 데이터만 직접 삽입). ref 반환."""
        rid_ = self.room_id(room)
        ev = self.variant(room).evidence[index]
        conn = self.ctx.connect()
        try:
            conn.execute("INSERT OR IGNORE INTO investigations (room_id, player_id, evidence_id, location_id, round_id, created_at)"
                         " VALUES (?, ?, ?, 'x', 'r', 1)", (rid_, player.id, ev.id))
        finally:
            conn.close()
        return evidence_ref(self.ctx, rid_, ev.id)

    def share(self, room, index):
        rid_ = self.room_id(room)
        ev = self.variant(room).evidence[index]
        conn = self.ctx.connect()
        try:
            conn.execute("INSERT OR IGNORE INTO shared_evidence (room_id, evidence_id, shared_by_player_id, round_id, created_at)"
                         " VALUES (?, ?, NULL, 'r', 1)", (rid_, ev.id))
        finally:
            conn.close()
        return evidence_ref(self.ctx, rid_, ev.id)

    def set_status(self, room, status):
        conn = self.ctx.connect()
        try:
            conn.execute("UPDATE rooms SET status = ? WHERE code = ?", (status, room.code))
        finally:
            conn.close()

    def version(self, room):
        return self.sql("SELECT version FROM rooms WHERE code = ?", (room.code,))[0][0]


@pytest.fixture
def h(ctx):
    return Helper(ctx)


def note(room, p, text, rev):
    return room.client.post(f"/api/rooms/{room.code}/me/notes", json={"text": text, "baseRev": rev}, headers=p.h)


def board(room, p):
    return room.client.get(f"/api/rooms/{room.code}/me/board", headers=p.h)


def star(room, p, ref, on=True):
    return room.client.post(f"/api/rooms/{room.code}/me/star", json={"ref": ref, "starred": on}, headers=p.h)


def suspect(room, p, cid):
    return room.client.post(f"/api/rooms/{room.code}/me/suspect", json={"suspectId": cid}, headers=p.h)


def char_of(room, p):
    return room.state(p)["you"]["characterId"]
