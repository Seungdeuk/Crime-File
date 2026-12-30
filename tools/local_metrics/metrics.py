"""오프라인 전용. SQLite 게임 원천에서 비식별 집계만 추출한다."""
from contextlib import closing
import hmac
import json
from pathlib import Path
import sqlite3
from statistics import mean, median

HOUR = 3600000
DAY = 24 * HOUR
COHORTS = {"real", "qa", "dev", "synthetic", "unknown"}
DDL = """
CREATE TABLE IF NOT EXISTS batch(
    singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL,
    key_check TEXT NOT NULL, asof INTEGER NOT NULL, missed_windows INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS game(
    room TEXT PRIMARY KEY, episode TEXT NOT NULL, seats INTEGER NOT NULL, cohort TEXT NOT NULL,
    last_seq INTEGER NOT NULL, complete INTEGER NOT NULL, started INTEGER, finished INTEGER,
    visits INTEGER NOT NULL, objects INTEGER NOT NULL, discovered INTEGER NOT NULL,
    solved INTEGER NOT NULL, hinted INTEGER NOT NULL, last_seen INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reached_stage(
    room TEXT REFERENCES game ON DELETE CASCADE, ordinal INTEGER NOT NULL,
    PRIMARY KEY(room,ordinal)
);
CREATE TABLE IF NOT EXISTS phase(
    room TEXT REFERENCES game ON DELETE CASCADE, seq INTEGER, ordinal INTEGER, elapsed_ms INTEGER,
    PRIMARY KEY(room,seq)
);
CREATE TABLE IF NOT EXISTS clue(
    room TEXT REFERENCES game ON DELETE CASCADE, item TEXT, found INTEGER, manual INTEGER,
    PRIMARY KEY(room,item)
);
"""


def tag(key, *values):
    data = json.dumps(values, separators=(',', ':')).encode()
    return hmac.digest(key, data, 'sha256').hex()


def extract(db, key, catalog, cohorts, now):
    records = []
    for rid, sid, ver, seats in db.execute("SELECT id,scenario_id,scenario_hash,variant FROM rooms"):
        scope = (sid, ver, seats)
        if scope not in catalog:
            continue
        cohort = cohorts.get(rid, "unknown")
        if cohort not in COHORTS:
            raise ValueError("분류 오류")
        plan = catalog[scope]
        room = tag(key, "room", rid)
        episode = tag(key, "episode", *scope)
        seq = 0
        valid = True
        start = finish = previous = current = None
        reached = set()
        stages = set()
        intervals = []
        events = db.execute("SELECT seq,type,created_at,meta_json FROM events WHERE room_id=? ORDER BY seq", (rid,))
        for num, kind, ts, meta in events:
            if type(ts) is not int or ts > now:
                raise ValueError("시각 오류")
            valid &= num == seq + 1 and (previous is None or ts >= previous)
            seq, previous = num, ts
            if kind == "started":
                valid &= start is None
                start = ts
                stages.add(0)
            if kind in ("advanced", "aborted", "finished", "vote_closed"):
                if current:
                    entry, index, at = current
                    if kind == "advanced":
                        intervals.append((room, entry, index, ts-at))
                    current = None
                if kind == "advanced":
                    index = json.loads(meta)["roundIndex"]
                    if type(index) is not int or not 0 <= index <= 64:
                        raise ValueError("단계 오류")
                    if start is None:
                        valid = False
                    stages.add(index)
                    if index in plan:
                        reached.add(index)
                        current = num, index, ts
            if kind == "finished":
                finish = ts

        def count(table):
            return db.execute(f"SELECT count(*) FROM {table} WHERE room_id=?", (rid,)).fetchone()[0]

        puzzles = db.execute(
            "SELECT count(*),count(solved_at),count(CASE WHEN hints_used>0 THEN 1 END) "
            "FROM puzzle_progress WHERE room_id=?", (rid,)).fetchone()
        found = dict(db.execute("SELECT evidence_id,min(created_at) FROM investigations "
                                "WHERE room_id=? GROUP BY evidence_id", (rid,)))
        shares = {eid: (manual, at) for eid, manual, at in db.execute(
            "SELECT evidence_id,shared_by_player_id IS NOT NULL,created_at FROM shared_evidence "
            "WHERE room_id=?", (rid,))}
        facts = []
        for eid in {item for idx in reached for item in plan[idx]}:
            manual, at = shares.get(eid, (False, None))
            direct = eid in found and (manual or at is None or found[eid] < at)
            # 공개자 NULL의 동시각 획득은 순서 미명으로 분모에서도 제외한다.
            if not manual and at is not None and found.get(eid) == at:
                continue
            facts.append((room, tag(key, "item", episode, eid), int(direct), int(direct and manual)))
        record = (room, episode, seats, cohort, seq, int(valid), start, finish,
                  count("location_visits"), count("hotspot_checks"), *puzzles, now)
        records.append((record, intervals, facts, stages))
    return records


def collect(source: Path, dest: Path, key: bytes, catalog: dict, cohorts: dict, now_ms: int):
    """승인된 합성 패키지 목록과 분류를 명시적으로 받는다. 환경변수나 연결 문자열은 읽지 않는다."""
    if len(key) != 32 or type(now_ms) is not int:
        raise ValueError("키 또는 시각 오류")
    if dest.exists() and source.samefile(dest):
        raise ValueError("별도 분석 저장소 필요")
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro", uri=True, timeout=0.5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        records = extract(db, key, catalog, cohorts, now_ms)
    # 게임 스냅샷을 닫은 뒤에만 분석 DB를 잠근다.
    with closing(sqlite3.connect(dest, timeout=0.5)) as out, out:
        out.execute("PRAGMA foreign_keys=ON")
        out.execute("BEGIN IMMEDIATE")
        tables = {t for (t,) in out.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables and tables != {"batch", "game", "phase", "clue", "reached_stage"}:
            raise ValueError("집계 전용 저장소 필요")
        for sql in DDL.strip().split(';'):
            if sql.strip():
                out.execute(sql)
        check = tag(key, "key-v1")
        prev = out.execute("SELECT version,key_check,asof,missed_windows FROM batch").fetchone()
        if prev and (prev[:2] != (1, check) or prev[2] > now_ms):
            raise ValueError("버전, 키 또는 시각 불일치")
        missed = prev[3] + (now_ms-prev[2] >= 6*HOUR) if prev else 0
        for record, intervals, facts, stages in records:
            prior = out.execute("SELECT last_seq FROM game WHERE room=?", (record[0],)).fetchone()
            if prior and prior[0] > record[4]:
                raise ValueError("과거 스냅샷")
            out.execute("DELETE FROM game WHERE room=?", (record[0],))
            out.execute("INSERT INTO game VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", record)
            out.executemany("INSERT INTO reached_stage VALUES (?,?)", [(record[0], i) for i in stages])
            out.executemany("INSERT INTO phase VALUES (?,?,?,?)", intervals)
            out.executemany("INSERT INTO clue VALUES (?,?,?,?)", facts)
        out.execute("DELETE FROM game WHERE last_seen<=?", (now_ms-30*DAY,))
        out.execute("INSERT OR REPLACE INTO batch VALUES (1,1,?,?,?)", (check, now_ms, missed))


def ratio(a, b):
    return a / b if b else None


def summarize(dest, cohort="real"):
    """24시간 관찰 완료 방의 지표. 미분류와 테스트는 명시적으로 선택할 때만 포함한다."""
    with closing(sqlite3.connect(dest.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        now, gaps = db.execute("SELECT asof,missed_windows FROM batch").fetchone()
        eligible = " WHERE cohort=? AND complete=1 AND started<=?"
        args = cohort, now-DAY
        started, finished, visits, objects, opened, solved, hinted = db.execute(
            "SELECT count(*),count(CASE WHEN finished-started<=86400000 THEN 1 END),"
            "coalesce(sum(visits),0),coalesce(sum(objects),0),coalesce(sum(discovered),0),"
            "coalesce(sum(solved),0),coalesce(sum(hinted),0) FROM game"+eligible, args).fetchone()
        durations = [x for (x,) in db.execute(
            "SELECT elapsed_ms FROM phase JOIN game USING(room)"+eligible, args)]
        items = db.execute("SELECT item,count(*),sum(found),sum(manual) FROM clue JOIN game USING(room)"
                           +eligible+" GROUP BY item", args).fetchall()
        reached = sum(n for _, n, _, _ in items)
        found = sum(f for _, _, f, _ in items)
        manual = sum(m for _, _, _, m in items)
        invalid = db.execute("SELECT count(*) FROM game WHERE cohort=? AND NOT complete", (cohort,)).fetchone()[0]
        return dict(gaps=gaps, invalid=invalid, started=started, finished=finished,
                    completion=ratio(finished, started), visits=visits, objects=objects,
                    intervals=len(durations), mean_ms=mean(durations) if durations else None,
                    median_ms=median(durations) if durations else None, reached=reached,
                    found=found, manual=manual, discovery=ratio(found, reached), sharing=ratio(manual, found),
                    per_item={i: (n, f, m) for i, n, f, m in items}, puzzles=opened, solved=solved,
                    hinted=hinted, solution=ratio(solved, opened), hints=ratio(hinted, opened))

def progress(dest, cohort="real"):
    """편·버전·인원별 각 단계에 한 번 이상 도달한 방 수 / 관찰 완료 시작 방 수."""
    with closing(sqlite3.connect(dest.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute("""
            WITH eligible AS (
                SELECT room,episode FROM game,batch
                WHERE complete=1 AND cohort=? AND started<=asof-?
            ), totals AS (
                SELECT episode, count(*) AS n FROM eligible GROUP BY episode
            )
            SELECT episode,ordinal,count(*),n FROM eligible
            JOIN reached_stage USING(room) JOIN totals USING(episode)
            GROUP BY episode,ordinal,n ORDER BY episode,ordinal
        """, (cohort, DAY))
        return [(ep, idx, hits, n, hits/n) for ep, idx, hits, n in rows]
