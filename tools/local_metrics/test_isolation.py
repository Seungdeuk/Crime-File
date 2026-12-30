"""합성 FastAPI 게임의 실제 쓰기와 별도 집계 DB 쓰기 실패의 경계."""
import os, sys, sqlite3, unittest, tempfile
from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from metrics import collect

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'backend'))
from tests.investigation.helpers import make_env, SYN, SYN_ROOT, new_game, TestClient

class Isolation(unittest.TestCase):
    def test_locked_sink(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            game_db = root/'game.db'
            dest = root/'metrics.db'
            app, clock = make_env(root, SYN_ROOT, 'game', database_url=None)
            with TestClient(app) as client, closing(sqlite3.connect(dest)) as lock:
                g = new_game(client, app, clock, SYN.name, SYN, 5)
                p = g.players[0]
                version = g.q("SELECT scenario_hash FROM rooms")[0]["scenario_hash"]
                plan = {i:r["investigation"]["locations"] for i,r in enumerate(g.scen['rounds']) if r['type']=='investigation'}
                idx=min(plan)
                for _ in range(12):
                    st=g.state(p)
                    if st['phase']['roundIndex']==idx:
                        break
                    clock.advance(st['phase']['endsAt']-clock.now_ms()+1)
                self.assertEqual(g.current_round(),idx)
                ids = {e['id'] for loc in plan[idx] for e in g.evidence_in(loc,g.scen['rounds'][idx]['id'])}
                args=(game_db,dest,os.urandom(32),{(SYN.name,version,5):{idx:list(ids)}},{g.room_id:'synthetic'})
                lock.execute('BEGIN EXCLUSIVE')
                started=Event()
                def job():
                    started.set()
                    collect(*args,clock.now_ms())
                with ThreadPoolExecutor(1) as pool:
                    f=pool.submit(job)
                    self.assertTrue(started.wait(2))
                    self.assertEqual(g.inv(p,location=plan[idx][0]).status_code,200)
                    with self.assertRaisesRegex(sqlite3.OperationalError,'locked'):
                        f.result(timeout=5)
                self.assertEqual(len(g.q('SELECT * FROM location_visits')),1)
                self.assertTrue(g.q('SELECT 1 FROM investigations'))
                st=g.state(p)
                clock.advance(st['phase']['endsAt']-clock.now_ms()+1)
                for actor in g.players:
                    self.assertEqual(g.state(actor)['phase']['roundIndex'],idx+1)
                lock.rollback()
                collect(*args,clock.now_ms())
                self.assertEqual(lock.execute('SELECT visits FROM game').fetchone()[0],1)

if __name__=='__main__':
    unittest.main()

