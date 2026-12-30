"""관리자 전용 비식별 열 투영. 검수 원문·자유 문자열을 허용하지 않는다."""
import math

EXPERIMENTS=('llm','hybrid')
# 실제 측정 완료 후 검토한 모델·프롬프트 버전만 등록한다.
MODEL='gpt-5-mini-2025-08-07'
PROMPT='02321d8d95b8'
VERSION='comparison-v1'

def number(x,rate=False,integer=False):
    if x is None:
        return None
    if type(x) not in (int,float) or not math.isfinite(x) or x<0 or (rate and x>1) or (integer and type(x)!=int):
        raise ValueError('지표 형식 오류')
    return x

def project(name, data, support):
    if name not in EXPERIMENTS:
        raise ValueError()
    result=dict(key=name,version=VERSION,model=MODEL,prompt=PROMPT,measured=False,
                types={k:[None,n] for k,n in support.items()})
    if data is not None:
        for k in ('model','prompt','version'):
            if data[k]!=result[k]:
                raise ValueError('버전 불일치')
        for k,n in support.items():
            count=number(data['hits'][k],integer=True)
            if count is None or count>n:
                raise ValueError()
            result['types'][k]=[count,n]
        result['measured']=True
    for k in ('precision','recall','f1','fpr','abstention','consistency'):
        result[k]=number((data or {}).get(k),rate=True)
    for k in ('total_ms','median_ms','p95_ms','cost_usd'):
        result[k]=number((data or {}).get(k))
    for k in ('fp','fn','attempts','tokens_in','tokens_out'):
        result[k]=number((data or {}).get(k),integer=True)
    return result

