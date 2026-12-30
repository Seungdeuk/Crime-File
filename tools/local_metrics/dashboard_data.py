"""관리자 전용 합성 스냅샷. 원천 경로·계정·실제 시나리오를 받지 않는다."""
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
from secrets import token_bytes
import sqlite3
from statistics import mean, median
import time

if __package__:
    from .metrics import DAY, extract, tag
else:
    from metrics import DAY, extract, tag

EPISODES = {"ep02": 4, "wedding": 4, "supper": 5, "broadcast": 5}
VERSIONS = ("v1", "v2")
WINDOWS = (7, 30, 90)
STAGES = ("역할 숙지", "사건 브리핑", "자기소개", "현장 확인", "1차 조사",
          "단서 회의", "2차 조사", "최종 토론", "최종 투표")
PLAN = {4: [0, 1, 2], 6: [3, 4, 5]}
K = 5


def _room(db, number, ep, version, window, group, now):
    """무작위 사용자 노이즈 없이 재현 가능한 시연용 사건 이력."""
    j = list(EPISODES).index(ep)
    v = VERSIONS.index(version)
    seats = EPISODES[ep]
    rid = str(number)
    created = now - {7: 3, 30: 15, 90: 60}[window]*DAY - group*60000
    status, stop = "FINISHED", 8
    if group == 0:
        status, stop = "LOBBY", -1
    elif group == 2:
        status, stop = "ABORTED", (4, 6, 5, 2)[j]
    elif group == 3 and (j >= 2 or not v):
        status, stop = "ABORTED", 6
    elif group == 4 and window == 7:
        status, stop = "RUNNING", 4
    winner = None
    if status == "FINISHED":
        winner = "suspects" if (group+v) % 6 < 4-j//2 else "culprit"
    db.execute("""INSERT INTO rooms(id, code, scenario_id, scenario_hash, variant, status,
                  round_index, winner, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
               (rid, f"D{number:05}", ep, version, seats, status, stop, winner, created, created))
    actors = [f"{rid}-{i}" for i in range(seats)]
    db.executemany("""INSERT INTO players(id,room_id,token_hash,nickname,seat_no,joined_at)
                      VALUES(?,?,'fixture',?,?,?)""",
                   [(p,rid,str(i),i,created) for i,p in enumerate(actors,1)])
    events = [("room_created", created, {})] + [("joined",created,{})]*seats
    at = created + 60000
    for index in range(stop+1):
        events.append(("advanced" if index else "started",at,{"roundIndex":index}))
        if index in PLAN:
            rnd = str(index)
            for pos, item in enumerate(PLAN[index]):
                # 두 차례에 걸쳐 서로 다른 합성 장소 3곳씩 열린다.
                if (group+pos+j+v) % 7 < pos:
                    continue
                p = actors[pos]
                db.execute("INSERT INTO location_visits VALUES(?,?,?,?,?)",(rid,p,rnd,item,at+100))
                if (group+2*pos+j) % 5 < 1+(item == 5):
                    continue
                db.execute("""INSERT INTO investigations(room_id,player_id,evidence_id,location_id,
                              round_id,created_at) VALUES(?,?,?,?,?,?)""",(rid,p,item,item,rnd,at+200))
                if (group+item+v) % 5 <= pos+1:
                    db.execute("INSERT INTO shared_evidence VALUES(?,?,?,?,?)",(rid,item,p,rnd,at+300))
            for i, p in enumerate(actors):
                z = (group + i + j + index + v) % 7
                if z < 6 - int(index == 6):
                    solved = at+300 if z < 4+v-(index == 6) else None
                    db.execute("INSERT INTO puzzle_progress VALUES(?,?,?,?,?,?)",
                               (rid,p,rnd,at+100,solved,int(z >= 3)))
        seconds = (280,100,215,52,635,380,710,460,90)[index]
        at += (seconds + (group*13+index)%30 + 14*j - 8*v)*1000
    if status == "FINISHED":
        events.extend([("vote_closed",at,{}),("finished",at+80000,{})])
    if status == "ABORTED":
        events.append(("aborted",at,{}))
    db.execute("UPDATE rooms SET updated_at=? WHERE id=?",(events[-1][1],rid))
    # 한 묶음에 순번 누락을 심어 완전성 표본에서 제외한다.
    db.executemany("INSERT INTO events(room_id,seq,type,created_at,meta_json) VALUES(?,?,?,?,?)",
                   [(rid,seq,kind,ts,json.dumps(meta)) for seq,(kind,ts,meta) in enumerate(events,1)
                    if group != 1 or seq != 2])
    return rid


@dataclass(frozen=True)
class Demo:
    asof: int
    # 원천 SQLite는 폐기하고 소수 묶음을 제외한 통계용 값만 메모리에 둔다.
    cells: dict


def _snapshot(db, now):
    key = token_bytes(32)
    catalog, cohorts, mapping = {}, {}, {}
    for ep, version, window in product(EPISODES, VERSIONS, WINDOWS):
        scope = (ep,version,EPISODES[ep])
        catalog[scope] = {k:list(map(str,v)) for k,v in PLAN.items()}
        count = 3 if (ep,version,window) == ("wedding","v1",7) else K*(
            10+list(EPISODES).index(ep)+VERSIONS.index(version)+WINDOWS.index(window))
        for i in range(count):
            rid = _room(db, len(cohorts), ep, version, window, i//K, now)
            cohorts[rid] = "synthetic"
            mapping[tag(key,"room",rid)] = (rid,ep,version,window)
    db.execute("PRAGMA query_only=ON")
    cells = defaultdict(list)
    for record, _, facts, stages in extract(db,key,catalog,cohorts,now):
        room, eid, _, cohort, _, valid, start, finish = record[:8]
        if cohort != "synthetic":
            continue
        rid,ep,version,window = mapping[room]
        cell = cells[ep,version,window]
        if not valid or start is None or start > now-DAY:
            cell.append(dict(valid=bool(valid)))
            continue
        state, stop, won = db.execute("SELECT status,round_index,winner='suspects' FROM rooms WHERE id=?",
                                      (rid,)).fetchone()
        times, current = {}, None
        for kind, ts, meta in db.execute("""SELECT type,created_at,meta_json FROM events
                WHERE room_id=? AND type IN ('started','advanced','vote_closed') ORDER BY seq""",(rid,)):
            if current is not None:
                times[current[0]] = ts-current[1]
            current = None if kind=="vote_closed" else (json.loads(meta)["roundIndex"],ts)
        visits = {int(x) for x, in db.execute("SELECT DISTINCT location_id FROM location_visits WHERE room_id=?",(rid,))}
        puzzle = {int(k):(a,b,c) for k,a,b,c in db.execute("""
            SELECT puzzle_id,count(*),count(solved_at),sum(hints_used>0)
            FROM puzzle_progress WHERE room_id=? GROUP BY puzzle_id""",(rid,))}
        ids = {tag(key,"item",eid,str(i)):i for i in range(6)}
        clues = {ids[item]:(found,manual) for _,item,found,manual in facts}
        duration = finish-start if finish is not None and finish-start<=DAY else None
        cell.append(dict(valid=True, stages=stages,times=times,visits=visits,puzzles=puzzle,clues=clues,
                         aborted=stop if state=="ABORTED" else None, ongoing=state in ("RUNNING","RESULT"),
                         duration=duration,won=won))
    # 전체에서도 동일하게 감춰야 30일 - 7일 같은 차분으로 작은 묶음이 드러나지 않는다.
    return Demo(now,{k:v if len(v)>=K else None for k,v in cells.items()})


def demo():
    sql = Path(__file__).resolve().parents[2]/"backend/app/db/schema.sql"
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("PRAGMA foreign_keys=ON;"+sql.read_text(encoding="utf8"))
        return _snapshot(db, int(time.time()*1000))


def _times(samples):
    return dict(mean_ms=mean(samples) if samples else None,median_ms=median(samples) if samples else None)


def _summary(rows):
    durations = [r["duration"] for r in rows if r["duration"] is not None]
    return dict(started=len(rows),finished=len(durations),**_times(durations))


def report(obj, days, episode, version, seats, *, live=False):
    if (days not in WINDOWS or episode not in (*EPISODES,"all") or
            version not in (*VERSIONS,"all") or seats not in (0,4,5)):
        raise ValueError("지원하지 않는 필터")
    by_ep = defaultdict(list)
    suppressed = False
    created = complete = 0
    for (ep,ver,window),cell in obj.cells.items():
        if (window>days or episode not in (ep,"all") or seats not in (0,EPISODES[ep])
                or version not in (ver,"all")):
            continue
        if cell is None:
            suppressed = True
            continue
        created += len(cell)
        complete += sum(r["valid"] for r in cell)
        by_ep[ep].extend(r for r in cell if "stages" in r)
    rows = [r for batch in by_ep.values() for r in batch]
    if not created or len(rows)<K:
        return dict(status="small" if suppressed or created else "empty",asof=obj.asof)
    phases, episodes, places, clues, puzzles = [], [], [], [], []
    for index, name in enumerate(STAGES):
        durations = [r["times"][index] for r in rows if index in r["times"]]
        reached = sum(index in r["stages"] for r in rows)
        if min(reached,len(durations)) < K:
            suppressed = True
            continue
        phases.append(dict(name=name, reached=reached,total=len(rows), timed=len(durations),
                           aborted=sum(r["aborted"]==index for r in rows),**_times(durations)))
    for ep, subset in by_ep.items():
        n = EPISODES[ep]
        prefix = "ABCD"[list(EPISODES).index(ep)]+" · "
        episodes.append(dict(id=ep,seats=n,**_summary(subset)))
        if live:
            # 리비전별로 분리한 익명 항목 번호만 표시한다.
            versions=sorted({r["version"] for r in subset})
            for i,rev in enumerate(versions,1):
                batch=[r for r in subset if r["version"]==rev]
                for field,title,target in [('places','장소',places),('clues','증거',clues),('puzzles','퍼즐',puzzles)]:
                    keys=sorted({k for r in batch for k in r[field]},key=int)
                    for k in keys:
                        values=[r[field][k] for r in batch if k in r[field]]
                        if len(values)<K:
                            suppressed=True
                            continue
                        name=prefix+f"버전 {i} · {title} {int(k)+1:02}"
                        if field=='places':
                            target.append(dict(name=name,hits=sum(values),total=len(values)))
                        elif field=='clues':
                            found,manual=map(sum,zip(*values))
                            if 0<found<K:
                                suppressed=True
                                continue
                            target.append(dict(name=name,found=found,manual=manual,total=len(values)))
                        else:
                            opened,solved,hinted=map(sum,zip(*values))
                            if 0<sum(v[0]>0 for v in values)<K:
                                suppressed=True
                                continue
                            target.append(dict(name=name,opened=opened,solved=solved,hinted=hinted,total=n*len(values)))
            continue
        for idx,items in PLAN.items():
            active = [r for r in subset if idx in r["stages"]]
            if len(active)<K:
                suppressed = True
                continue
            for item in items:
                places.append(dict(name=prefix+f"장소 {item+1:02}",hits=sum(item in r["visits"] for r in active),
                                   total=len(active)))
                facts = [r["clues"][item] for r in active if item in r["clues"]]
                found = sum(f for f,_ in facts)
                if len(facts)<K or 0<found<K:
                    suppressed = True
                    continue
                clues.append(dict(name=prefix+f"증거 {item+1:02}",found=found,
                                  manual=sum(m for _,m in facts),total=len(facts)))
            observed = [r["puzzles"][idx] for r in active if idx in r["puzzles"]]
            if 0<len(observed)<K:
                suppressed = True
                continue
            opened,solved,hinted = (sum(row[i] for row in observed) for i in range(3))
            puzzles.append(dict(name=prefix+("1차 퍼즐" if idx==4 else "2차 퍼즐"),
                                opened=opened,solved=solved,hinted=hinted,total=n*len(active)))
    outcomes = [r["won"] for r in rows if r["won"] is not None]
    extra={}
    if live:
        extra['participants']=sum(EPISODES[r['episode']] for r in rows)
        extra['agreements']=[sum(r['agree'][i] for r in rows) for i in (0,1)]
        if len(outcomes)<K:
            outcomes=[]
            suppressed=True
    return dict(**extra,status="ok",asof=obj.asof,created=created,complete=complete,**_summary(rows),
                aborted=sum(r["aborted"] is not None for r in rows),ongoing=sum(r["ongoing"] for r in rows),
                correct=sum(outcomes),decided=len(outcomes),episodes=episodes,phases=phases,places=places,
                clues=clues,puzzles=puzzles,suppressed=suppressed)

