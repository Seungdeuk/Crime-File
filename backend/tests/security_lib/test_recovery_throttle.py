import pytest

from app.db.connection import connect, init_db
from app.security import recovery as rc
from app.security import tokens as tk
from app.security.throttle import Throttle

SECRET = b"k" * 32


@pytest.fixture
def db():
    c = connect(":memory:")
    init_db(c)
    c.execute("INSERT INTO rooms(id,code,scenario_id,scenario_hash,variant,created_at,updated_at) "
              "VALUES ('r1','ABCDEF','ep','h',4,0,0)")
    for i, pid in enumerate(["p1", "p2"], start=1):
        _, h = tk.new_token(pid)
        c.execute("INSERT INTO players(id,room_id,token_hash,nickname,seat_no,joined_at) VALUES (?,?,?,?,?,0)",
                  (pid, "r1", h, f"n{i}", i))
    c.commit()
    return c


def row(db, pid):
    return tuple(db.execute("SELECT * FROM players WHERE id=?", (pid,)).fetchone())


def test_code_format_alphabet():
    assert len(rc.ALPHABET) == 31 and len(set(rc.ALPHABET)) == 31
    assert not set("0O1IL") & set(rc.ALPHABET)
    seen = set()
    for _ in range(200):
        c = rc.generate_code()
        assert len(c) == 9 and c[4] == "-"
        assert set(c.replace("-", "")) <= set(rc.ALPHABET)
        seen.add(c)
    assert len(seen) == 200


def test_normalize():
    assert rc.normalize("abcd-2345") == "ABCD2345"
    assert rc.normalize(" abcd 2345 ") == "ABCD2345"
    for bad in ["ABCD-234", "ABCD-23456", "ABCD-O345", "ABC!-2345", "", None, "A" * 100]:
        assert rc.normalize(bad) is None


def test_hash_differs():
    h = rc.hash_code(SECRET, "r1", "p1", "ABCD2345")
    assert h != rc.hash_code(SECRET, "r2", "p1", "ABCD2345")
    assert h != rc.hash_code(SECRET, "r1", "p2", "ABCD2345")
    assert h != rc.hash_code(b"x" * 32, "r1", "p1", "ABCD2345")
    assert h == rc.hash_code(SECRET, "r1", "p1", "ABCD2345")


def test_issue_redeem_success_and_one_time(db):
    old_hash = row(db, "p1")[2]
    code, exp = rc.issue(db, SECRET, "r1", "p1", 1000)
    assert exp == 1000 + 6 * 3600 * 1000
    r = rc.redeem(db, SECRET, "r1", 1, code.lower().replace("-", " "), 2000)
    assert r and r.player_id == "p1"
    pid, sec = tk.parse_token(r.token)
    p = db.execute("SELECT * FROM players WHERE id='p1'").fetchone()
    assert pid == "p1" and tk.verify(sec, p["token_hash"])
    assert not tk.verify("x" * 43, old_hash) and p["token_hash"] != old_hash
    assert p["token_version"] == 2
    assert p["recovery_code_hash"] is None and p["recovery_expires_at"] is None
    again = rc.redeem(db, SECRET, "r1", 1, code, 2001)  # 재전송 창 안: 같은 토큰 (응답 유실 대비)
    assert again is not None and again.replay and again.token == r.token
    assert rc.redeem(db, SECRET, "r1", 1, code, 2000 + rc.REPLAY_WINDOW_MS + 1) is None  # 창이 지나면 재사용 불가


def test_old_token_invalid_after_redeem(db):
    tok, h = tk.new_token("p1")
    db.execute("UPDATE players SET token_hash=? WHERE id='p1'", (h,))
    code, _ = rc.issue(db, SECRET, "r1", "p1", 0)
    rc.redeem(db, SECRET, "r1", 1, code, 1)
    new_hash = db.execute("SELECT token_hash FROM players WHERE id='p1'").fetchone()[0]
    assert not tk.verify(tk.parse_token(tok)[1], new_hash)


def test_expired(db):
    code, exp = rc.issue(db, SECRET, "r1", "p1", 0)
    before = row(db, "p1")
    assert rc.redeem(db, SECRET, "r1", 1, code, exp) is None
    assert row(db, "p1") == before
    assert rc.redeem(db, SECRET, "r1", 1, code, exp - 1) is not None


def test_failures_leave_state(db):
    code, _ = rc.issue(db, SECRET, "r1", "p1", 0)
    before = (row(db, "p1"), row(db, "p2"))
    wrong = "AAAA-AAAA" if code != "AAAA-AAAA" else "BBBB-BBBB"
    for seat, c in [(1, wrong), (1, "bad"), (1, ""), (9, code), (2, code), (True, code), (1, None)]:
        assert rc.redeem(db, SECRET, "r1", seat, c, 1) is None
    assert rc.redeem(db, SECRET, "other", 1, code, 1) is None
    assert (row(db, "p1"), row(db, "p2")) == before
    assert rc.redeem(db, SECRET, "r1", 1, code, 1) is not None


def test_reissue_discards_old(db):
    c1, _ = rc.issue(db, SECRET, "r1", "p1", 0)
    c2, _ = rc.issue(db, SECRET, "r1", "p1", 0)
    assert rc.redeem(db, SECRET, "r1", 1, c1, 1) is None
    assert rc.redeem(db, SECRET, "r1", 1, c2, 1) is not None


def test_plaintext_not_in_db(db):
    code, _ = rc.issue(db, SECRET, "r1", "p1", 0)
    norm = rc.normalize(code)
    r = rc.redeem(db, SECRET, "r1", 1, code, 1)
    code2, _ = rc.issue(db, SECRET, "r1", "p2", 0)
    secret_part = tk.parse_token(r.token)[1]
    for table in [t[0] for t in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
        for rw in db.execute(f"SELECT * FROM {table}"):
            blob = " ".join(str(x) for x in rw)
            for needle in (code, norm, code2, rc.normalize(code2), r.token, secret_part):
                assert needle not in blob


# --- throttle ---
class Clock:
    def __init__(self):
        self.t = 1_000_000

    def __call__(self):
        return self.t


def test_seat_backoff_and_reset():
    c = Clock()
    th = Throttle(c)
    for _ in range(4):
        th.record_recover_failure("r", 1, "1.1.1.1")
    assert th.check_recover("r", 1, "1.1.1.1") == 0
    th.record_recover_failure("r", 1, "1.1.1.1")
    assert th.check_recover("r", 1, "1.1.1.1") == 30
    c.t += 30_000
    assert th.check_recover("r", 1, "1.1.1.1") == 0
    th.record_recover_failure("r", 1, "1.1.1.1")
    assert th.check_recover("r", 1, "1.1.1.1") == 60
    for _ in range(30):
        c.t += 700_000
        th.record_recover_failure("r", 1, "1.1.1.1")
    assert th.check_recover("r", 1, "1.1.1.1") == 600  # 상한 10분
    th.record_recover_success("r", 1, "1.1.1.1")
    assert th.check_recover("r", 1, "1.1.1.1") == 0


def test_ip_block_and_expiry():
    c = Clock()
    th = Throttle(c)
    for i in range(30):
        th.record_recover_failure("r", i % 6 + 1, "9.9.9.9")
    assert th.check_recover("r", 6, "9.9.9.9") <= 600 and True
    c.t += 1_000_000
    for i in range(31):
        th.record_recover_failure("r", 100 + i, "8.8.8.8")  # 좌석마다 한 번씩: 좌석 백오프 없음
    assert th.check_recover("r", 999, "8.8.8.8") > 0
    c.t += 10 * 60 * 1000 + 1
    assert th.check_recover("r", 999, "8.8.8.8") == 0


def test_lookup_limit():
    c = Clock()
    th = Throttle(c)
    for _ in range(30):
        th.record_lookup_miss("2.2.2.2")
    assert th.check_lookup("2.2.2.2") == 0
    th.record_lookup_miss("2.2.2.2")
    assert th.check_lookup("2.2.2.2") > 0
    assert th.check_lookup("3.3.3.3") == 0
    c.t += 10 * 60 * 1000 + 1
    assert th.check_lookup("2.2.2.2") == 0


def test_bruteforce_blocked_owner_unaffected(db):
    c = Clock()
    th = Throttle(c)
    code, _ = rc.issue(db, SECRET, "r1", "p1", c.t)
    attacker, owner = "6.6.6.6", "7.7.7.7"
    attempts = executed = 0
    for i in range(1000):
        attempts += 1
        if th.check_recover("r1", 1, attacker):
            continue
        executed += 1
        guess = f"{'ABCDEFGH'[i % 8]}{i:03d}-{'23456789'[i % 8]}{'234567'[i % 6]}{'ABC'[i % 3]}{'DEF'[i % 3]}"
        if rc.redeem(db, SECRET, "r1", 1, guess, c.t) is None:
            th.record_recover_failure("r1", 1, attacker)
        c.t += 100
    assert executed < 40
    assert th.check_recover("r1", 1, attacker) > 0
    assert th.check_recover("r1", 1, owner) == 0
    assert rc.redeem(db, SECRET, "r1", 1, code, c.t) is not None
    th.record_recover_success("r1", 1, owner)


def test_distributed_attacker_cannot_lock_owner():
    c = Clock()
    th = Throttle(c)
    for i in range(500):
        th.record_recover_failure("r1", 1, f"10.0.{i // 250}.{i % 250}")
    assert th.check_recover("r1", 1, "203.0.113.5") == 0


def test_memory_bounded():
    c = Clock()
    th = Throttle(c)
    for i in range(30_000):
        th.record_recover_failure("r", i % 6 + 1, f"ip{i}")
        th.record_lookup_miss(f"ip{i}")
    assert len(th._keys) <= 10_000 and len(th._ip_fail) <= 10_000 and len(th._ip_miss) <= 10_000
