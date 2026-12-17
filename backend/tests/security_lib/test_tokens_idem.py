import sqlite3
import threading

import pytest

from app.db.connection import connect, init_db
from app.security import idempotency as idem
from app.security import tokens as tk

SECRET = b"s" * 32


def test_token_roundtrip_and_forgery():
    token, h = tk.new_token("p1")
    pid, sec = tk.parse_token(token)
    assert pid == "p1" and tk.verify(sec, h)
    assert not tk.verify(sec + "x", h)
    assert not tk.verify(tk.parse_token(tk.new_token("p1")[0])[1], h)
    assert len(sec) >= 43  # 256 bit
    assert tk.new_token("p1")[0] != token


@pytest.mark.parametrize("bad", ["", "nodot", ".abc", "p1.", "p1.short", "p 1." + "a" * 40,
                                 "p1." + "a" * 200, "a" * 300, "p1." + "!" * 40, None, 5])
def test_parse_malformed(bad):
    assert tk.parse_token(bad) is None


def test_derive_token():
    a = tk.derive_token(SECRET, "req-1", "p1")
    assert a == tk.derive_token(SECRET, "req-1", "p1")
    assert a != tk.derive_token(SECRET, "req-2", "p1")
    assert a != tk.derive_token(SECRET, "req-1", "p2")
    assert a != tk.derive_token(b"t" * 32, "req-1", "p1")
    pid, sec = tk.parse_token(a[0])
    assert pid == "p1" and tk.verify(sec, a[1])


def test_fingerprint():
    f1 = idem.fingerprint("POST", "/api/x", {"a": 1, "b": [1, 2], "requestId": "r1"})
    f2 = idem.fingerprint("POST", "/api/x", {"b": [1, 2], "requestId": "r2", "a": 1})
    assert f1 == f2
    assert f1 != idem.fingerprint("POST", "/api/x", {"a": 2, "b": [1, 2]})
    assert f1 != idem.fingerprint("POST", "/api/y", {"a": 1, "b": [1, 2]})
    assert f1 != idem.fingerprint("PUT", "/api/x", {"a": 1, "b": [1, 2]})
    assert idem.fingerprint("POST", "/p", None) == idem.fingerprint("POST", "/p", {"requestId": "z"})


@pytest.fixture
def db():
    c = connect(":memory:")
    init_db(c)
    return c


def test_new_duplicate_conflict(db):
    fp = idem.fingerprint("POST", "/p", {"a": 1})
    assert idem.check(db, "pl", "r1", fp) == "new"
    idem.record(db, "pl", "r1", fp, 201, 1000)
    assert idem.check(db, "pl", "r1", fp) == "duplicate"
    with pytest.raises(idem.IdempotencyConflict):
        idem.check(db, "pl", "r1", idem.fingerprint("POST", "/p", {"a": 2}))
    assert idem.check(db, "other", "r1", fp) == "new"  # scope 분리
    assert idem.check(db, "pl", "r2", fp) == "new"
    cols = [r[1] for r in db.execute("PRAGMA table_info(idempotency)")]
    assert "body" not in cols


def test_purge(db):
    fp = "f"
    idem.record(db, "s", "old", fp, 200, 0)
    idem.record(db, "s", "new", fp, 200, 90_000_000)
    assert idem.purge(db, 90_000_000) == 1
    assert idem.check(db, "s", "old", fp) == "new"
    assert idem.check(db, "s", "new", fp) == "duplicate"


def test_concurrency_exactly_one_new(tmp_path):
    path = tmp_path / "t.db"
    c0 = connect(path)
    init_db(c0)
    c0.close()
    results, barrier = [], threading.Barrier(2)

    def worker():
        c = connect(path)
        c.isolation_level = None
        barrier.wait()
        c.execute("BEGIN IMMEDIATE")
        r = idem.check(c, "pl", "same", "fp")
        if r == "new":
            idem.record(c, "pl", "same", "fp", 200, 1)
        c.execute("COMMIT")
        results.append(r)
        c.close()

    ts = [threading.Thread(target=worker) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == ["duplicate", "new"]
