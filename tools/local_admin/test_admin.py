import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from server import Access,create,quality,TTL,WEB
import dashboard_data

BASE='http://127.0.0.1:19368'
class Security(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=dashboard_data.demo()

    def setUp(self):
        self.a=Access()
        self.c=TestClient(create(self.a,source=self.data),base_url=BASE,follow_redirects=False,client=('127.0.0.1',1234))
        self.addCleanup(self.c.close)
        self.origin={'origin':BASE}

    def authenticate(self):
        ticket=self.a.ticket
        res=self.c.post('/login',data={'code':ticket},headers=self.origin)
        self.assertEqual(res.status_code,303)
        self.assertEqual(self.a.login(ticket),403)
        for flag in ('HttpOnly','Secure','SameSite=strict'):
            self.assertIn(flag,res.headers['set-cookie'])
        # 테스트 클라이언트는 루프백 HTTP에서 Secure를 보내지 않으므로 헤더를 명시한다.
        self.c.headers['cookie']=res.headers['set-cookie'].split(';')[0]

    def test_denied(self):
        for p in ('/','/api/summary','/api/quality','/api/session','/assets/'+next((WEB/'assets').glob('*.js')).name):
            for role in ('player','host'):
                self.assertEqual(self.c.get(p,headers={'Authorization':'Bearer '+role}).status_code,401)
        self.assertEqual(self.c.post('/login',data={'code':self.a.ticket}).status_code,403)
        self.assertEqual(self.c.get('/login',headers={'host':'outside.invalid'}).status_code,400)
        for _ in range(6):
            self.assertEqual(self.a.login('bad'),403)
        self.assertEqual(self.a.login('bad'),429)

    def test_expiry(self):
        self.authenticate()
        self.assertEqual(self.c.get('/').status_code,200)
        self.a.expires-=TTL+1
        self.assertEqual(self.c.get('/api/summary').status_code,401)
        self.assertEqual(self.c.get('/').status_code,401)

    def test_revoke(self):
        self.authenticate()
        self.assertEqual(self.c.post('/logout').status_code,403)
        self.assertEqual(self.c.post('/logout',headers=self.origin).status_code,303)
        self.assertEqual(self.c.get('/api/quality').status_code,403)
        self.assertEqual(self.c.get('/').status_code,403)

    def test_counts_and_minimization(self):
        self.authenticate()
        r=self.c.get('/api/summary')
        self.assertIn('no-store',r.headers['cache-control'])
        self.assertEqual(r.json(),dashboard_data.report(self.data,30,'all','all',0))
        for k in ('token','nickname','room_id','password','player_id','meta_json','characterId','evidence_id','culprit','role_card'):
            self.assertNotIn(k,r.text)
        for split in ('final','dev'):
            result=self.c.get('/api/quality?split='+split)
            self.assertEqual(result.json(),quality(split))
            self.assertEqual(set(result.json()),{'seal','size','groups','methods','common'})
            common=result.json()['common']
            self.assertEqual([common['metrics'][m]['tp'] for m in ('extended','llm','hybrid')],[8,15,16])
            self.assertEqual(common['byType']['TIME_OVERLAP'],[1,0,1,1])
            self.assertNotIn('knownFacts',result.text)
            self.assertNotIn('"rows"',result.text)
            self.assertNotIn('"gold"',result.text)
        self.assertEqual(self.c.get('/api/summary?days=31').status_code,422)
        self.assertEqual(self.c.get('/api/summary?episode=wedding&seats=5').json()['status'],'empty')
        self.assertEqual(set(self.c.get('/api/summary?days=7&episode=wedding&version=v1').json()),{'asof','status'})

    def test_isolated_game(self):
        import sys, tempfile
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
        from tests.investigation.helpers import make_env,new_game,SYN,SYN_ROOT
        self.authenticate()
        with tempfile.TemporaryDirectory() as td:
            app,clock=make_env(Path(td),SYN_ROOT,'isolated',database_url=None)
            with TestClient(app) as client:
                game=new_game(client,app,clock,SYN.name,SYN,5)
                with patch('server.dashboard_data.report',side_effect=RuntimeError()):
                    self.assertEqual(self.c.get('/api/summary').status_code,503)
                    for actor in game.players[:2]:
                        self.assertEqual(self.c.get('/api/summary',headers=actor.h|{'cookie':''}).status_code,401)
                    state=game.state(game.players[0])
                    clock.advance(state['phase']['endsAt']-clock.now_ms()+1)
                    for actor in game.players:
                        self.assertEqual(game.state(actor)['phase']['roundIndex'],1)
                    self.assertEqual(self.c.get('/api/summary').status_code,503)

    def test_failure_closed(self):
        self.authenticate()
        with patch('server.dashboard_data.report',side_effect=ValueError('sensitive')):
            r=self.c.get('/api/summary')
            self.assertEqual(r.status_code,503)
            self.assertNotIn('sensitive',r.text)
        with patch('server.RECORDS',WEB):
            self.assertEqual(self.c.get('/api/quality').status_code,503)
        self.assertEqual(self.c.get('/api/summary').status_code,200)

if __name__=='__main__':
    unittest.main(verbosity=2)

