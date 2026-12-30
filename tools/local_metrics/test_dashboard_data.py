"""별도 로컬 관리자 집계 계약만 검증. 기존 평가셋·게임 서버·운영 연결 불필요."""
from contextlib import closing
from itertools import product
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest

if __package__:
    from . import dashboard_data as d, metrics
else:
    import dashboard_data as d
    import metrics


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.obj = d.demo()

    def test_source_and_suppression(self):
        self.assertEqual(d.report(self.obj,7,'wedding','v1',4),dict(status='small',asof=self.obj.asof))
        self.assertEqual(d.report(self.obj,30,'wedding','all',5),dict(status='empty',asof=self.obj.asof))
        for args in [(8,'all','all',0),(7,'nope','all',4),(30,'all','real',0),(7,'ep02','v2',9)]:
            with self.assertRaises(ValueError):
                d.report(self.obj,*args)
        # 합계에서 나머지 편을 빼도 3방을 복원할 수 없다.
        result=d.report(self.obj,7,'all','v1',0)
        self.assertTrue(result["suppressed"])
        self.assertEqual(result["created"],sum(d.report(self.obj,7,ep,'v1',0)["created"]
                                               for ep in ('ep02','supper','broadcast')))
        self.assertNotIn("wedding",json.dumps(result))

    def test_counting(self):
        r=d.report(self.obj,30,'all','all',0)
        self.assertEqual((r['created'],r['complete'],r['started'],r['finished'],r['aborted'],
                          r['ongoing'],r['correct'],r['decided']),(945,870,795,630,130,35,355,630))
        self.assertEqual(r["median_ms"],3309500)
        self.assertEqual(r["mean_ms"],3299309.523809524)
        self.assertEqual(r['started'],sum(ep['started'] for ep in r['episodes']))
        self.assertEqual(r['aborted'],sum(stage['aborted'] for stage in r['phases']))
        self.assertEqual(r['finished'],r['phases'][-1]['timed'])
        self.assertEqual(r,d.report(self.obj,30,'all','all',0))
        for forbidden in ('token_hash','nickname','meta_json','room_id','actor_key','player_id',
                          'culprit','password','scenario_hash','target','private'):
            self.assertNotIn(forbidden,json.dumps(r))

    def test_segments(self):
        for filters in product(d.WINDOWS,(*d.EPISODES,'all'),(*d.VERSIONS,'all'),(0,4,5)):
            r=d.report(self.obj,*filters)
            if r['status']!='ok':
                self.assertEqual(set(r),{'status','asof'})
                continue
            self.assertGreaterEqual(r['started'],5)
            self.assertEqual(r['started'],r['finished']+r['aborted']+r['ongoing'])
            self.assertEqual(len(r['phases']),9)
            for p in r['phases']:
                self.assertGreaterEqual(p['timed'],5)
                self.assertLessEqual(p['timed']+p['aborted'],p['reached'])
            for item in r["clues"]:
                self.assertTrue(0<=item["manual"]<=item["found"]<=item["total"])
                self.assertTrue(item["found"]==0 or item["found"]>=5)
            for item in r["puzzles"]:
                self.assertTrue(0<=max(item["hinted"],item["solved"])<=item["opened"]<=item["total"])
            for item in r['places']:
                self.assertTrue(0<=item['hits']<=item['total'])
        self.assertEqual(d._times([]),dict(mean_ms=None,median_ms=None))

    def test_engine_agreement(self):
        # 가장 작은 정상 기간 셀에 대해 1B의 실제 SQLite 저장·조회 결과와 대조한다.
        r=d.report(self.obj,7,'ep02','v1',4)
        with tempfile.TemporaryDirectory() as td:
            source=Path(td)/'synthetic.db'
            dest=Path(td)/'metrics.db'
            with closing(sqlite3.connect(source)) as db, db:
                db.executescript((Path(__file__).resolve().parents[2]/'backend/app/db/schema.sql').read_text(encoding='utf8'))
                rooms=[d._room(db,i,'ep02','v1',7,i//5,self.obj.asof) for i in range(50)]
            plan={k:list(map(str,v)) for k,v in d.PLAN.items()}
            metrics.collect(source,dest,bytes(range(32)),{('ep02','v1',4):plan},
                            dict.fromkeys(rooms,'synthetic'),self.obj.asof)
            a=metrics.summarize(dest,'synthetic')
            self.assertEqual((r['started'],r['finished']),(a['started'],a['finished']))
            self.assertEqual(sum(i['hits'] for i in r['places']),a['visits'])
            self.assertEqual(sum(i['found'] for i in r['clues']),a['found'])
            self.assertEqual(sum(i['manual'] for i in r['clues']),a['manual'])
            for k,field in [('opened','puzzles'),('solved','solved'),('hinted','hinted')]:
                self.assertEqual(sum(i[k] for i in r["puzzles"]),a[field])
            sections=[r['phases'][i] for i in (4,6)]
            self.assertEqual(sum(i['timed'] for i in sections),a['intervals'])
            self.assertAlmostEqual(sum(i['mean_ms']*i['timed'] for i in sections)/a['intervals'],a['mean_ms'])
            self.assertEqual([s['reached'] for s in r['phases']],
                             [hits for _,_,hits,_,_ in metrics.progress(dest,'synthetic')])


if __name__=='__main__':
    unittest.main(verbosity=2)
