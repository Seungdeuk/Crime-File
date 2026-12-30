"""폐기할 로컬 PostgreSQL 컨테이너에서만 직접 실행. 운영 DSN을 사용하지 않는다."""
import os,sys,time,tempfile,json,unittest,uuid,sqlite3
from pathlib import Path
from unittest.mock import Mock
from contextlib import closing
import psycopg
from fastapi.testclient import TestClient
from operations import Operations,jwt,create,Access
from cryptography.hazmat.primitives.asymmetric import ec
from collector import collect,LOCK
import dashboard_data as data

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
CONF=[dict(id='ep02',hash='v1',episode='ep02',seats=4,stages=list(range(9)),
           places={str(i):4 if i<3 else 6 for i in range(6)},
           clues={str(i):4 if i<3 else 6 for i in range(6)},puzzles={'4':4,'6':6})]
HOST='admin.example.test'
AUD='/projects/123/locations/asia-northeast3/services/ops'

class Auth(unittest.TestCase):
    def test_iap(self):
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/'allow'
            file.write_text('admin')
            ops=Operations(HOST,AUD,file,'unused')
            key=ec.generate_private_key(ec.SECP256R1())
            ops.jwks=Mock()
            ops.jwks.get_signing_key_from_jwt.return_value.key=key.public_key()
            def headers(subject='admin',age=0,aud=AUD):
                at=int(time.time())-age
                token=jwt.encode(dict(iat=at,exp=at+300,sub=subject,aud=aud,iss='https://cloud.google.com/iap'),key,algorithm='ES256')
                return {'x-goog-iap-jwt-assertion':token}
            with TestClient(create(Access(),ops=ops),base_url='https://'+HOST) as client:
                for url in ['/','/api/quality','/api/summary','/login']:
                    for h in [{},{'Authorization':'Bearer player'},headers('host'),headers('player'),headers(age=400),headers(aud='other')]:
                        self.assertIn(client.get(url,headers=h).status_code,[401,403])
                h=headers()
                self.assertEqual(client.get('http://'+HOST+'/',headers=h).status_code,403)
                self.assertIn('data-ops',client.get('/',headers=h).text)
                quality=client.get('/api/quality',headers=h)
                self.assertEqual(quality.status_code,200)
                self.assertNotIn('knownFacts',quality.text)
                self.assertNotIn('gold',quality.json())
                self.assertEqual(quality.json()['common']['metrics']['hybrid']['tp'],16)
                self.assertEqual(client.post('/logout',headers=h).status_code,403)
                res=client.post('/logout',headers={**h,'origin':ops.origin},follow_redirects=False)
                self.assertIn('CLEAR_LOGIN_COOKIE',res.headers['location'])
                file.write_text('')
                self.assertEqual(client.get('/api/quality',headers=h).status_code,403)

@unittest.skipUnless(os.getenv('CF_DISPOSABLE_PORT'),'임시 PostgreSQL 전용')
class Batch(unittest.TestCase):
    def test_pipeline(self):
        port=int(os.environ['CF_DISPOSABLE_PORT'])
        def dsn(user='postgres'):
            return f'host=127.0.0.1 port={port} dbname=postgres user={user} connect_timeout=2'
        with psycopg.connect(dsn(),autocommit=True) as pg:
            self.assertIsNone(pg.execute("SELECT to_regclass('public.rooms')").fetchone()[0])
            pg.execute((ROOT/'backend/app/db/postgres_v1.sql').read_text('utf8'))
            pg.execute((HERE/'ops.sql').read_text('utf-8-sig'))
            for role in ['cf_reader','cf_batch','cf_dashboard']:
                pg.execute(f'ALTER ROLE {role} LOGIN')
            reader,writer,viewer=map(dsn,['cf_reader','cf_batch','cf_dashboard'])
            for role,sql in [(viewer,'SELECT * FROM cf_stats.facts'),(reader,'SELECT * FROM players'),
                             (writer,'SELECT * FROM events'),(viewer,'SELECT * FROM cf_source.rooms'),
                             (reader,'DELETE FROM rooms'),(writer,'UPDATE cf_stats.health SET enabled=true')]:
                with psycopg.connect(role,autocommit=True) as c:
                    with self.assertRaises(psycopg.errors.InsufficientPrivilege):c.execute(sql)
            ops=Operations(HOST,AUD,'unused',viewer)
            def summary():return ops.summary('30','all','all','0')
            key=os.urandom(32)
            def run():return collect(reader,writer,key,CONF)
            self.assertEqual(run(),'paused')
            pg.execute('UPDATE cf_stats.health SET enabled=true')
            self.assertEqual(run(),'ok')
            self.assertEqual(summary()['status'],'empty')
            with closing(sqlite3.connect(':memory:')) as s:
                s.executescript((ROOT/'backend/app/db/schema.sql').read_text('utf8'))
                for i in range(14):
                    data._room(s,i,'ep02','v1',7,5 if i!=9 else 2,int(time.time()*1000))
                for table in ['rooms','players','events','investigations','shared_evidence','location_visits','puzzle_progress']:
                    cols=[x[1] for x in s.execute(f'pragma table_info({table})') if x[1]!='rowid' and not (table in ('events','investigations') and x[1]=='id')]
                    for row in s.execute(f"SELECT {','.join(cols)} FROM {table}"):
                        pg.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join(['%s']*len(row))})",row)
            pg.execute("UPDATE events SET meta_json='{"+'"players":4'+"}' WHERE type='started'")
            for i,group in enumerate(['real']*10+['qa','dev','synthetic','unknown']):
                pg.execute('INSERT INTO cf_source.enrollment(room_id,cohort) VALUES(%s,%s)',(str(i),group))
            self.assertEqual(run(),'ok')
            self.assertEqual(summary()['status'],'empty')
            pg.execute("INSERT INTO cf_source.activation(id) VALUES (1)")
            self.assertEqual(run(),'ok')
            self.assertEqual(summary()['status'],'empty')
            pg.execute("UPDATE cf_source.activation SET since_at=now()-interval '7 days'")
            for seq,kind in enumerate(['round_ready','round_unready'],100):
                pg.execute("""INSERT INTO events(room_id,seq,type,meta_json,created_at)
                SELECT '0',max(seq)+1,%s,%s,max(created_at) FROM events WHERE room_id='0'""",
                    (kind,json.dumps({'roundIndex':4,'playerId':'PRIVATE_SENTINEL'})))
            with pg.transaction():
                pg.execute('SELECT pg_advisory_xact_lock(%s)',(LOCK,))
                self.assertEqual(run(),'busy')
            self.assertEqual(run(),'ok')
            first=summary()
            self.assertEqual((first['created'],first['started'],first['finished'],first['aborted']),(10,10,9,1))
            self.assertEqual(first['agreements'],[1,1])
            self.assertEqual(first['participants'],40)
            self.assertTrue(first['clues'] and first['puzzles'] and first['phases'])
            self.assertEqual(run(),'ok')
            second=summary()
            for k in first.keys()-{'asof'}: self.assertEqual(first[k],second[k])
            self.assertEqual(pg.execute('SELECT count(*) FROM cf_stats.facts').fetchone()[0],13)
            self.assertNotIn('PRIVATE_SENTINEL',str(pg.execute('SELECT * FROM cf_stats.facts').fetchall()))
            self.assertNotIn('version',str(second))
            self.assertEqual(collect(reader,writer,key,[]),'failed')
            self.assertEqual(summary()['health'],'failed')
            self.assertEqual(summary()['finished'],9)
            pg.execute("UPDATE cf_stats.health SET last_ok=last_ok-21600000")
            pg.execute("INSERT INTO cf_stats.facts VALUES('expired',0,0,'real','{}')")
            pg.execute("INSERT INTO cf_stats.daily VALUES('2000-01-01',0,'{}')")
            self.assertEqual(run(),'ok')
            self.assertGreater(summary()['gaps'],0)
            self.assertEqual(pg.execute('SELECT count(*) FROM cf_stats.daily').fetchone()[0],1)
            self.assertEqual(pg.execute('SELECT count(*) FROM cf_stats.facts').fetchone()[0],13)
            pg.execute("UPDATE cf_source.enrollment SET cohort='qa' WHERE room_id::int BETWEEN 1 AND 7")
            self.assertEqual(run(),'ok')
            self.assertEqual(summary()['status'],'small')
            pg.execute("UPDATE cf_source.enrollment SET cohort='unknown' WHERE room_id='0'")
            self.assertEqual(run(),'ok')
            self.assertEqual(pg.execute('SELECT count(*) FROM cf_stats.facts').fetchone()[0],12)
            pg.execute('UPDATE cf_stats.health SET enabled=false')
            self.assertEqual(run(),'paused')
            self.assertEqual(first['status'],'ok')
if __name__=='__main__':unittest.main()
