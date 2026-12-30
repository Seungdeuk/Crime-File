"""공개 집계 함수. 비공개 변형 생성과 정답지는 별도 관리한다."""
import math, statistics
from collections import Counter
LOC={'MINUTES_RANGE':'estimatedMinutes','ROUND_VOTE_ADVANCE':'rounds',
     'AREA_OUT_OF_BOUNDS':'mapArea','RELATION_UNKNOWN_TARGET':'relations',
     'TIMELINE_MET_SELF':'timeline','ENDING_MISSING':'endings',
     'TIME_OVERLAP':'timeline','PRIVATE_LEAK':'publicSynopsis',
     'KNOWLEDGE_EARLY':'knownFacts','ALIBI_CONFLICT':'knownFacts'}

def fraction(a,b):
    return round(a/b,6) if b else None

def score(rows,method):
    tp=fp=fn=bad_clean=clean=tn=0
    times=[]
    by_type=Counter()
    missed=Counter()
    extra=Counter()
    by_group=Counter()
    for r in rows:
        gold={tuple(t) for t in r['gold']}
        pred={tuple(t) for t in r[method]}
        tp+=len(gold & pred)
        fp+=len(pred-gold)
        fn+=len(gold-pred)
        tn+=len(set(LOC.items())-gold-pred)
        clean+=int(not gold)
        bad_clean+=int(not gold and bool(pred))
        by_type.update(code for code,_ in gold)
        missed.update(code for code,_ in gold-pred)
        extra.update(code for code,_ in pred-gold)
        by_group[r['group']]+=int(gold==pred)
        times.append(r['base_ms']+(r['extra_ms'] if method=='extended' else 0))
    return dict(tp=tp,fp=fp,fn=fn,tn=tn,precision=fraction(tp,tp+fp),recall=fraction(tp,tp+fn),
        f1=fraction(2*tp,2*tp+fn+fp),fpr=fraction(fp,fp+tn),normal_fpr=fraction(bad_clean,clean),
        normal_alerts=bad_clean,normal_count=clean,exact=sum(by_group.values()),exact_by_group=by_group,
        missed=missed,extra=extra,recall_by_type={k:fraction(n-missed[k],n) for k,n in by_type.items()},
        total_ms=round(sum(times),3),median_ms=round(statistics.median(times),3),
        p95_ms=sorted(times)[math.ceil(.95*len(times))-1])

