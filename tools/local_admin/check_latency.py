"""로컬 합성 게임과 폐기용 분석 DB의 장애 격리 관찰."""
import os,sys,tempfile,time,statistics
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import psycopg
from collector import collect
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
from tests.investigation.helpers import make_env, SYN, SYN_ROOT, new_game, TestClient

def sample(g,p):
    values=[]
    for _ in range(20):
        at=time.perf_counter()
        g.state(p)
        values.append((time.perf_counter()-at)*1000)
    return [round(statistics.median(values),2),round(sorted(values)[18],2)]

def main():
    port=int(os.environ['CF_DISPOSABLE_PORT'])
    dsn=f'host=127.0.0.1 port={port} dbname=postgres user='
    with tempfile.TemporaryDirectory() as folder:
        app,clock=make_env(Path(folder),SYN_ROOT,'game',database_url=None)
        with TestClient(app) as client,psycopg.connect(dsn+'postgres',autocommit=True) as pg:
            game=new_game(client,app,clock,SYN.name,SYN,5)
            p=game.players[0]
            idx,rnd=next((i,r) for i,r in enumerate(game.scen['rounds']) if r['type']=='investigation')
            for _ in range(12):
                st=game.state(p)
                if st['phase']['roundIndex']==idx:break
                clock.advance(st['phase']['endsAt']-clock.now_ms()+1)
            assert game.current_round()==idx
            print('baseline',sample(game,p))
            with ThreadPoolExecutor(1) as pool:
                with pg.transaction():
                    pg.execute('LOCK TABLE cf_stats.health IN ACCESS EXCLUSIVE MODE')
                    job=pool.submit(collect,dsn+'cf_reader',dsn+'cf_batch',os.urandom(32),[])
                    for _ in range(100):
                        if pg.execute("SELECT count(*) FROM pg_locks WHERE relation='cf_stats.health'::regclass AND NOT granted").fetchone()[0]:break
                        time.sleep(.02)
                    else:raise RuntimeError()
                    print('blocked',sample(game,p))
                    assert game.inv(p,location=rnd['investigation']['locations'][0]).status_code==200
                    st=game.state(p)
                    clock.advance(st['phase']['endsAt']-clock.now_ms()+1)
                    assert all(game.state(a)['phase']['roundIndex']==idx+1 for a in game.players)
                    assert not job.done()
                assert job.result(timeout=5)=='paused'
            print('recovered')
if __name__=='__main__':main()
