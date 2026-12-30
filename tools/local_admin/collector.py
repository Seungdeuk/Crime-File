"""한 번 실행하는 전용 배치. 게임 프로세스에서 import하지 않는다."""
import json, os, sys, time, sqlite3
from pathlib import Path
from contextlib import closing
from itertools import product
from collections import defaultdict
import psycopg
from psycopg.types.json import Jsonb
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'local_metrics'))
from metrics import tag, extract, DAY
from dashboard_data import Demo, report, EPISODES, K, STAGES

TABLES={
 'rooms':'id scenario_id scenario_hash variant status round_index won created_at cohort',
 'events':'room_id seq type created_at meta_json',
 'investigations':'room_id evidence_id created_at',
 'shared_evidence':'room_id evidence_id shared_by_player_id created_at',
 'puzzle_progress':'room_id puzzle_id solved_at hints_used',
 'location_visits':'room_id location_id','hotspot_checks':'room_id'}
LOCK=420041

def snapshot(src,db):
    src.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    src.execute("SET LOCAL statement_timeout='5s'")
    now=src.execute("SELECT floor(extract(epoch from now())*1000)::bigint").fetchone()[0]
    for name,cols in TABLES.items():
        fields=cols.split()
        db.execute(f"CREATE TABLE {name} ({','.join(fields)})")
        select=cols.replace('shared_by_player_id','manual').replace(' ', ',')
        db.executemany(f"INSERT INTO {name} VALUES ({','.join('?' for _ in fields)})",
                       src.execute(f"SELECT {select} FROM cf_source.{name}"))
        if name!='rooms':
            db.execute(f"CREATE INDEX idx_{name} ON {name}(room_id)")
    db.execute("PRAGMA query_only=ON")
    return now

def records(db,now,key,config):
    scopes={}; catalog={}; lookup={}; cohorts={}
    for c in config:
        scope=(c['id'],c['hash'],c['seats'])
        if (scope in scopes or EPISODES[c['episode']]!=c['seats'] or
            len(c['stages'])!=len(set(c['stages'])) or any(type(n)!=int or n not in range(len(STAGES)) for n in c['stages'])
            or not c['stages'] or c['stages'][0]!=0):
            raise ValueError()
        scopes[scope]=c
        catalog[scope]={i:[item for item,stage in c['clues'].items() if stage==j]
                        for i,j in enumerate(c['stages']) if j in (4,6)}
        for field in ('clues','places','puzzles'):
            if any(x not in (4,6) or x not in c['stages'] for x in c[field].values()):
                raise ValueError()
    for rid,sid,ver,n,state,stop,won,born,source in db.execute('SELECT * FROM rooms'):
        if source=='unknown':
            continue
        c=scopes.get((sid,ver,n))
        if not c:
            raise ValueError('unmapped')
        cohorts[rid]=source
        lookup[tag(key,'room',rid)]=(rid,c,state,stop,won,born)
    for rec,_,facts,stages in extract(db,key,catalog,cohorts,now):
        room,eid,n,source,seq,valid,start,finish=rec[:8]
        if source=='unknown':
            continue
        rid,c,state,stop,won,born=lookup[room]
        mapping=c['stages']
        ok=bool(valid and seq and (state=='LOBBY' or start is not None or state=='ABORTED')
                and (state!='FINISHED' or finish is not None) and (start is None or start>=born))
        row=dict(valid=ok,episode=c['episode'],version=tag(key,'revision',eid),start=start)
        if ok and start is not None:
            if not stages<=set(range(len(mapping))):
                raise ValueError()
            times={}; last=None; votes=[0,0]
            for kind,ts,meta in db.execute('SELECT type,created_at,meta_json FROM events WHERE room_id=? ORDER BY seq',(rid,)):
                idx=json.loads(meta)['roundIndex']
                if kind in ('round_ready','round_unready') and idx is not None and mapping[idx] in (4,6):
                    votes[int(kind=='round_unready')]+=1
                if kind not in ('started','advanced','vote_closed'):
                    continue
                if last is not None:
                    times[last[0]]=times.get(last[0],0)+ts-last[1]
                last=None if kind=='vote_closed' else (mapping[0 if kind=='started' else idx],ts)
            known={tag(key,'item',eid,x):i for i,x in enumerate(c['clues'])}
            places={x for x, in db.execute('SELECT location_id FROM location_visits WHERE room_id=?',(rid,))}
            opened={p:[a,b,h] for p,a,b,h in db.execute('SELECT puzzle_id,count(*),count(solved_at),sum(hints_used>0) FROM puzzle_progress WHERE room_id=? GROUP BY puzzle_id',(rid,))}
            if not places<=c['places'].keys() or not opened.keys()<=c['puzzles'].keys():
                raise ValueError()
            reached={mapping[i] for i in stages}
            row.update(stages=sorted(reached),times=times,agree=votes,
                aborted=mapping[stop] if state=='ABORTED' and 0<=stop<len(mapping) else None,
                ongoing=state in ('RUNNING','RESULT'),duration=finish-start if finish is not None and 0<=finish-start<=DAY else None,
                won=won if state=='FINISHED' else None,
                clues={known[item]:[a,b] for _,item,a,b in facts},
                places={i:int(x in places) for i,(x,j) in enumerate(c['places'].items()) if j in reached},
                puzzles={i:opened.get(x,[0,0,0]) for i,(x,j) in enumerate(c['puzzles'].items()) if j in reached})
        yield room,born,seq,source,Jsonb(row)

def summaries(conn,now):
    cells=defaultdict(list)
    for born,row in conn.execute("SELECT born,payload FROM cf_stats.facts WHERE cohort='real'"):
        win=7 if now-born<=7*DAY else 30
        if row['start'] is None or now-row['start']<DAY:
            row={'episode':row['episode'],'version':row['version'],'valid':row['valid']}
        elif 'times' in row:
            row['times']={int(k):v for k,v in row['times'].items()}
        cells[row['episode'],row['version'],win].append(row)
    obj=Demo(now,{k:v if sum('stages' in r for r in v)>=K else None for k,v in cells.items()})
    return {f'{days}/{ep}/{n}':report(obj,days,ep,'all',n,live=True)
            for days,ep,n in product((7,30),['all',*EPISODES],(0,4,5))}

def collect(reader,writer,key,config):
    if len(key)<32:
        raise ValueError()
    with psycopg.connect(writer,connect_timeout=5,autocommit=True) as w:
        w.execute("SET statement_timeout='8s'")
        with w.transaction():
            if not w.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,)).fetchone()[0]:
                return 'busy'
            enabled,last,check=w.execute('SELECT enabled,last_ok,key_check FROM cf_stats.health WHERE id=1 FOR UPDATE').fetchone()
            w.execute("DELETE FROM cf_stats.daily WHERE day <= (now() AT TIME ZONE 'UTC')::date - interval '12 months'")
            w.execute("DELETE FROM cf_stats.facts WHERE born<=extract(epoch from now()-interval '30 days')*1000")
            if not enabled:
                return 'paused'
            try:
                with w.transaction(),closing(sqlite3.connect(':memory:')) as db:
                    marker=tag(key,'batch')
                    if check and marker!=check:
                        raise ValueError()
                    with psycopg.connect(reader,connect_timeout=5) as src:
                        now=snapshot(src,db)
                        for rid, in src.execute("SELECT room_id FROM cf_source.withdrawn"):
                            w.execute("DELETE FROM cf_stats.facts WHERE room=%s",(tag(key,'room',rid),))
                    if last and now<last:
                        raise ValueError()
                    for values in records(db,now,key,config):
                        w.execute("""INSERT INTO cf_stats.facts VALUES(%s,%s,%s,%s,%s)
                         ON CONFLICT(room) DO UPDATE SET seq=excluded.seq,cohort=excluded.cohort,payload=excluded.payload
                         WHERE cf_stats.facts.seq<=excluded.seq""",values)
                    result=summaries(w,now)
                    w.execute("""INSERT INTO cf_stats.daily VALUES((now() AT TIME ZONE 'UTC')::date,%s,%s)
                      ON CONFLICT(day) DO UPDATE SET stamp=excluded.stamp,summaries=excluded.summaries""",(now,Jsonb(result)))
                    gap=max(0,(now-last-60000)//10800000) if last else 0
                    w.execute('UPDATE cf_stats.health SET failed=false,last_ok=%s,gaps=gaps+%s,key_check=%s',(now,gap,marker))
            except Exception:
                w.execute('UPDATE cf_stats.health SET failed=true,failures=failures+1')
                return 'failed'
    return 'ok'

if __name__=='__main__':
    try:
        result=collect(os.environ['CF_SOURCE_DSN'],os.environ['CF_WRITER_DSN'],
            bytes.fromhex(os.environ['CF_METRICS_KEY']),json.loads(Path(os.environ['CF_CATALOG']).read_bytes()))
    except Exception:
        result='failed'
    print(result)
    sys.exit(int(result=='failed'))
