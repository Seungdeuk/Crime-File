"""실제 게임 스키마를 쓰는 임시 합성 데이터. 외부 연결 없음."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from metrics import DAY, HOUR, collect, summarize

SQL = Path(__file__).resolve().parents[2] / "backend/app/db/schema.sql"
MARK = "PRIVATE_SENTINEL"
NOW = 1_800_000_000_000
KEY = bytes(range(32))
CATALOG = {(MARK, "rev", n): {1: [MARK+"a", MARK+"b"]} for n in (4, 5)}
COHORTS = {MARK+str(i): c for i,c in enumerate(["synthetic"]*3 + ["qa", "dev"])}


def generate(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("PRAGMA foreign_keys=ON;"+SQL.read_text(encoding="utf8"))
        for i in range(6):
            room = MARK+str(i)
            n = 4+i%2
            start = NOW-2*DAY
            enter = start+1000
            end = enter+(i+1)*60000
            status = "ABORTED" if i == 2 else "FINISHED"
            db.execute("INSERT INTO rooms(id,code,scenario_id,scenario_hash,variant,status,created_at,updated_at,"
                       "briefing_snapshot) VALUES (?,?,?,?,?,?,?,?,?)",
                       (room, f'QA{i:04}', MARK, 'rev', n, status, start-1000, end+1000, MARK))
            rows = [("room_created", start-1000, {})]
            for j in range(n):
                player = room+str(j)
                db.execute("INSERT INTO players(id,room_id,token_hash,nickname,seat_no,joined_at) VALUES(?,?,?,?,?,?)",
                           (player,room,MARK,player,j+1,start-900))
                rows.append(("joined", start-900, {"playerId":player}))
            rows.extend([("started", start, {}),("advanced",enter,{"roundIndex":1,"stage":"main"})])
            player = room+"0"
            db.execute("INSERT INTO player_board(player_id,room_id,note,updated_at) VALUES(?,?,?,?)",
                       (player,room,MARK,enter))
            db.execute("INSERT INTO location_visits VALUES(?,?,?,?,?)", (room,player,'r',MARK,enter))
            db.execute("INSERT INTO hotspot_checks VALUES(?,?,?,?,?,?)", (room,player,'r',MARK,MARK,enter))
            db.execute("INSERT INTO puzzle_progress VALUES(?,?,?,?,?,?)",
                       (room,player,MARK,enter,enter+100 if i!=1 else None,2 if i==1 else 0))
            # 같은 물건을 두 명이 발견해도 방 단위로 한 번만 센다.
            for who, eid in [(player,"a"),(room+"1","a")]+([(player,"b")] if i==0 else []):
                db.execute("INSERT INTO investigations(room_id,player_id,evidence_id,location_id,round_id,"
                           "created_at) VALUES(?,?,?,?,?,?)", (room,who,MARK+eid,MARK,"r",enter+200))
            if i!=2:
                db.execute("INSERT INTO shared_evidence VALUES(?,?,?,?,?)",(room,MARK+"a",player,"r",end-1))
            if i==1:
                db.execute("INSERT INTO shared_evidence VALUES(?,?,?,?,?)",(room,MARK+"b",None,"r",end))
            rows.extend([("advanced",end,{"roundIndex":2}),("aborted" if i==2 else "finished",end+1000,{})])
            for seq,(kind,at,meta) in reversed(list(enumerate(rows,1))):
                db.execute("INSERT INTO events(room_id,seq,type,meta_json,created_at) VALUES(?,?,?,?,?)",
                           (room,seq,kind,json.dumps(meta),at))


class MetricsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name)/"game.db"
        self.dst = Path(tmp.name)/"analytics.db"
        generate(self.src)
        self.run_batch()

    def run_batch(self, now=NOW):
        collect(self.src,self.dst,KEY,CATALOG,COHORTS,now)
        return summarize(self.dst,"synthetic")

    def edit(self, sql, params=()):
        with closing(sqlite3.connect(self.src)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute(sql,params)

    def test_expected(self):
        result = self.run_batch()
        # 같은 ID여도 4인·5인 버전별 분모를 따로 유지하고, 합산값도 대조한다.
        from metrics import tag
        items = result.pop("per_item")
        expected = {4: [(2,2,1),(2,1,0)], 5: [(1,1,1),(1,0,0)]}
        self.assertEqual(len(items), 4)
        for letter, totals in zip("ab", [(3,3,2),(3,1,0)]):
            rows = [items[tag(KEY,"item",tag(KEY,"episode",MARK,"rev",n),MARK+letter)] for n in (4,5)]
            self.assertEqual(rows, [expected[n]["ab".index(letter)] for n in (4,5)])
            self.assertEqual(tuple(map(sum, zip(*rows))), totals)
        self.assertEqual(result, dict(gaps=0, invalid=0, started=3, finished=2, completion=2/3,
            visits=3, objects=3, intervals=3, mean_ms=120000, median_ms=120000,
            reached=6, found=4, manual=2, discovery=4/6, sharing=2/4,
            puzzles=3, solved=2, hinted=1, solution=2/3, hints=1/3))
        print(json.dumps(result, sort_keys=True))

    def test_progress(self):
        from metrics import progress
        self.assertEqual(progress(self.dst), [])
        self.edit("UPDATE events SET type='aborted' WHERE room_id=? AND type='advanced' AND created_at=?",
                  (MARK+"2",NOW-2*DAY+181000))
        self.edit("DELETE FROM events WHERE room_id=? AND created_at>?",(MARK+"2",NOW-2*DAY+181000))
        self.dst = self.src.with_name("early-stop.db")
        self.run_batch()
        rows = sorted((idx, hits, n, rate) for _, idx, hits, n, rate in progress(self.dst,"synthetic"))
        self.assertEqual(rows, sorted([(i,1,1,1.0) for i in range(3)]+[(0,2,2,1),(1,2,2,1),(2,1,2,0.5)]))

    def test_classification_privacy(self):
        self.assertIsNone(summarize(self.dst)["completion"])
        for cohort in ("qa","dev","unknown"):
            self.assertEqual(summarize(self.dst,cohort)["started"],1)
        raw = self.dst.read_bytes()
        for sensitive in (MARK.encode(),b'QA0000',b'nickname',b'token_hash',b'meta_json',KEY):
            self.assertNotIn(sensitive,raw)

    def test_duplicate_replay_late(self):
        first = self.run_batch()
        self.edit("INSERT OR IGNORE INTO events SELECT NULL,room_id,seq,type,meta_json,created_at FROM events")
        self.assertEqual(first,self.run_batch())
        self.edit("UPDATE puzzle_progress SET solved_at=discovered_at+500 WHERE room_id=?",(MARK+'1',))
        self.assertEqual(self.run_batch()["solved"],3)
        self.assertEqual(self.run_batch()["solved"],3)
        with self.assertRaises(ValueError):
            self.run_batch(NOW-1)

    def test_gap_and_expiry(self):
        self.edit("DELETE FROM events WHERE seq=2 AND room_id=?",(MARK+'1',))
        result=self.run_batch(NOW+6*HOUR)
        self.assertEqual((result["invalid"],result["started"],result["gaps"]),(1,2,1))
        self.edit("DELETE FROM rooms")
        self.assertEqual(self.run_batch(NOW+DAY)["started"],2)
        self.assertEqual(self.run_batch(NOW+31*DAY)["started"],0)

    def test_transaction_rollback(self):
        before = summarize(self.dst,"synthetic")
        self.edit("UPDATE puzzle_progress SET solved_at=discovered_at+500 WHERE room_id=?",(MARK+'1',))
        source = self.src.read_bytes()
        with closing(sqlite3.connect(self.dst)) as db:
            db.execute("CREATE TRIGGER failure BEFORE INSERT ON clue BEGIN SELECT RAISE(ABORT,'test'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                self.run_batch()
            self.assertEqual(summarize(self.dst,"synthetic"),before)
            db.execute("DROP TRIGGER failure")
        self.assertEqual(self.run_batch()["solved"],3)
        self.assertEqual(source,self.src.read_bytes())
        with self.assertRaises(ValueError):
            collect(self.src,self.src,KEY,CATALOG,COHORTS,NOW)


if __name__ == "__main__":
    unittest.main(verbosity=2)
