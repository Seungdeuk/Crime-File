"""네트워크 없이 입력 지문을 확인하고, 별도 승인 후 확보한 로컬 응답만 채점한다."""
import json
from pathlib import Path
from hashlib import sha256
from itertools import combinations
from review import Fact, request, Budget, run, MAX_MICRO, MODEL, PROMPT_VERSION

ROOT=Path(__file__).resolve().parent/'synthetic'
INPUT='1110bfca2b7a1dedec36f8203e7b9f93267e20b5f66fed739f8e15bab9b57aad'
LABEL='b055a442d134452292454db5addd07c7fe738c78f65d9b962363f29db4ce129c'
CODES=('KNOWLEDGE_EARLY','ALIBI_CONFLICT','TIME_OVERLAP')
VERSION='blind-v1'

def read(name,expected):
    raw=(ROOT/name).read_bytes()
    if sha256(raw).hexdigest()!=expected:
        raise ValueError('동결 자료 불일치')
    return json.loads(raw)

def plan():
    rows=read('inputs.json',INPUT)
    if len({r['id'] for r in rows})!=8 or len(rows)!=8:
        raise ValueError()
    for i,row in enumerate(rows):
        facts=[Fact.model_validate(f) for f in row['facts']]
        for rep in range(3 if i in (0,4) else 1):
            yield (row['id'],rep),facts

def replay(records):
    """records는 (합성 ID, 반복 번호)별 로컬 응답이다. 정답은 예측을 모두 고정한 후에만 연다."""
    planned=dict(plan())
    if set(records)!=set(planned):
        raise ValueError('실험 누락')
    budget=Budget(12,12*MAX_MICRO)
    trials={}
    for key,facts in planned.items():
        trials[key]=run('llm',facts,{f.id:f.id for f in facts},None,budget,lambda _:records[key])
    gold={row['id']:{(x['code'],x['ref']) for x in row['errors']} for row in read('labels.json',LABEL)}
    return blind_metrics(planned,trials,gold)

def blind_metrics(planned,trials,gold):
    if set(gold)!={i for i,r in planned}:
        raise ValueError('불일치')
    tp=fp=tn=fn=held=other=empty_pairs=0
    similarity=[]
    support={c:[0,0] for c in CODES}
    for i,truth in gold.items():
        domain={(c,f.id) for c in CODES for f in planned[i,0]}
        if not truth<=domain:
            raise ValueError('정답 참조 오류')
        first=trials[i,0]
        pred=domain & first.flags
        other+=len(first.flags-domain)
        held+=int(first.held)
        tp+=len(pred&truth)
        fp+=len(pred-truth)
        fn+=len(truth-pred)
        if not first.held:
            tn+=len(domain-pred-truth)
        for c,_ in truth:
            support[c][1]+=1
        for c,_ in pred&truth:
            support[c][0]+=1
        repeats=[v.flags for (cid,_),v in trials.items() if cid==i and not v.held]
        for a,b in combinations(repeats,2):
            if a|b:
                similarity.append(len(a&b)/len(a|b))
            else:
                empty_pairs+=1
    def div(a,b):
        return a/b if b else None
    return dict(tp=tp,fp=fp,fn=fn,tn=tn,precision=div(tp,tp+fp),recall=div(tp,tp+fn),
                f1=div(2*tp,2*tp+fp+fn),fpr=div(fp,fp+tn),held=div(held,len(gold)),
                consistency=div(sum(similarity),len(similarity)),empty_pairs=empty_pairs,
                by_type=support,outside=other)

if __name__=='__main__':
    sizes=[len(json.dumps(request(f),ensure_ascii=False).encode()) for _,f in plan()]
    print(VERSION,MODEL,PROMPT_VERSION,len(sizes),max(sizes),'bytes',len(sizes)*MAX_MICRO,'micro-USD ceiling')

