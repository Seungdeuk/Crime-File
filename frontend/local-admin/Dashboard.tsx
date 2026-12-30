import { useState,useEffect } from 'react'
import type { ReactNode } from 'react'

import { Button,Icon } from '../src/ui/index'
import '../src/styles/tokens.css'
import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css'
import './style.css'

const ops=document.documentElement.dataset.ops==='true'
const health:Record<string,string>={ok:'정상',failed:'수집 실패 · 이전 통계',pending:'첫 수집 대기',paused:'수집 중단',stale:'갱신 지연',unsupported:'지원하지 않는 기간'}
const titles:Record<string,string>={ep02:'완벽한 얼굴',wedding:'거짓된 결혼식',supper:'마지막 만찬',broadcast:'방송국 살인사건'}
const tabs=['서비스 개요','플레이 진행','콘텐츠','안정성','시나리오 품질']
const hints=['게임방 생성부터 종료까지의 흐름을 확인합니다.','시작한 방 중 어느 단계에서 진행이 멈췄는지 비교합니다.','방문과 발견, 직접 공유로 이어지는 과정을 비교합니다.','수집 신뢰도와 아직 측정하지 않는 항목을 확인합니다.','동결한 평가 결과만 표시합니다. 게임방 필터의 영향을 받지 않습니다.']
type Duration={mean_ms:number|null,median_ms:number|null}
type Summary=Duration & {health?:string,gaps?:number,failures?:number,agreements?:number[],participants?:number,status:string,asof:number,created:number,complete:number,started:number,finished:number,aborted:number,ongoing:number,correct:number,decided:number,suppressed:boolean,
 episodes:(Duration & {id:string,seats:number,started:number,finished:number})[],
 phases:(Duration & {name:string,reached:number,total:number,timed:number,aborted:number})[],
 places:{name:string,hits:number,total:number}[],clues:{name:string,found:number,total:number,manual:number}[],
 puzzles:{name:string,opened:number,solved:number,hinted:number,total:number}[]}
type Pilot={precision:number,recall:number,f1:number,fpr:number,consistency:number,fp:number,fn:number,by_type:Record<string,[number,number]>}
type Future={pilot:Pilot|null,key:string,measured:boolean,version:string,model:string,prompt:string,types:Record<string,[number|null,number]>,precision:number|null,recall:number|null,f1:number|null,fpr:number|null,fp:number|null,fn:number|null,total_ms:number|null,attempts:number|null,cost_usd:number|null,tokens_in:number|null,tokens_out:number|null,abstention:number|null,consistency:number|null}
type CommonMetric={tp:number,fp:number,fn:number,tn:number,precision:number|null,recall:number,f1:number,fpr:number,held:number,total_ms:number}
type Common={metrics:Record<string,CommonMetric>,byType:Record<string,number[]>,rules_only:number,codex_only:number,both:number}
type Quality={common:Common|null,seal:string,size:number,groups:Record<string,number>,methods:(Future|{key:string,version:string,types:Record<string,[number,number]>,precision:number,recall:number,f1:number,fpr:number,tp:number,fp:number,fn:number,tn:number,total_ms:number,median_ms:number,p95_ms:number,exact:number})[]}
const fmt=(x:number|null)=>x==null?'—':Number((x*100).toFixed(1))+'%'
const pct=(a:number,b:number)=>b?fmt(a/b):'—'
function duration(x:number|null){
 if(x==null)return '—'
 const s=Math.round(x/1000)
 return Math.floor(s/60)+'분'+(s%60?' '+s%60+'초':'')
}
function Panel({title,desc,children}:{title:string,desc?:string,children:ReactNode}){
 return <section><h2>{title}</h2>{desc&&<p>{desc}</p>}{children}</section>
}
function KPI({cells}:{cells:[string,ReactNode,string][]}){
 return <div className="tiles">{cells.map(([label,v,h])=><div className="tile" key={label}><span>{label}</span><strong>{v}</strong><small>{h}</small></div>)}</div>
}
function Meter({a,b,blue=false}:{a:number,b:number,blue?:boolean}){
 return <div className={'meter'+(blue?' blue':'')}><div><i style={{width:b?a/b*100+'%':'0%'}}/></div><b>{pct(a,b)}</b><small>{a} / {b}</small></div>
}
function Chart({lines}:{lines:[string,number,number][]}){
 return <div>{lines.length?lines.map(([name,a,b])=><div key={name} className="line"><span>{name}</span><Meter a={a} b={b}/></div>):<p>표시할 표본이 없습니다.</p>}</div>
}
function Episodes({d}:{d:Summary}){
 return <Panel title="에피소드별 완주율" desc="서버 종료 / 시작 · 시간은 종료한 방의 평균과 중앙값">
 {d.episodes.map(x=><div className="episode" key={x.id}><div><b>{titles[x.id]}</b> <em>{x.seats}인</em><small>평균 {duration(x.mean_ms)} · 중앙 {duration(x.median_ms)}</small></div><Meter a={x.finished} b={x.started}/></div>)}
 </Panel>
}
function Overview({d}:{d:Summary}){
 return <><KPI cells={[['생성한 방',d.created,'유효 기록 '+d.complete+'개'],['시작한 방',d.started,'생성 대비 '+pct(d.started,d.created)],['종료한 방',d.finished,'시작 후 24시간 이내'],['서버 완주율',pct(d.finished,d.started),d.finished+' / '+d.started+'개 방']]}/>
 <div className="overview"><Episodes d={d}/><Panel title="시작한 방의 상태" desc={'시작 표본 '+d.started+'개 · 실제 열람 여부 미수집'}>
 <div className="ringwrap"><div className="ring" style={{background:'conic-gradient(var(--gold) '+d.finished/d.started*100+'%,var(--blue) 0 '+(d.finished+d.ongoing)/d.started*100+'%,var(--red) 0)'}}><div><strong>{pct(d.finished,d.started)}</strong>서버 종료</div></div>
 <aside>{[['종료',d.finished],['미종결',d.ongoing],['중단',d.aborted]].map(([label,v])=><div key={label}><i/>{label}<b>{v}</b></div>)}</aside></div>
 <div className="times"><div>평균 플레이<strong>{duration(d.mean_ms)}</strong></div><div>중앙 플레이<strong>{duration(d.median_ms)}</strong></div></div></Panel></div>
 <Panel title="진행 퍼널" desc="시작한 방 중 각 단계에 한 번 이상 도달한 비율"><Chart lines={d.phases.filter((_,i)=>[0,4,6,8].includes(i)).map(p=>[p.name,p.reached,p.total])}/></Panel></>
}
function Flow({d}:{d:Summary}){
 const peak=[...d.phases].sort((a,b)=>b.aborted/b.reached-a.aborted/a.reached)[0]
 return <>{peak?.aborted>0&&<div className="notice">중단 비율이 가장 높은 단계　<b>{peak.name} · {pct(peak.aborted,peak.reached)}</b>　도달 {peak.reached}방 중 {peak.aborted}방</div>}
 <Panel title="단계별 진행 퍼널" desc="도달 방 / 시작 방 · 단계 시간은 다음 경계가 확인된 구간만 포함합니다.">
 {d.phases.map((p,i)=><div className="stage" key={p.name}><b><em>{String(i+1).padStart(2,'0')}</em> {p.name}</b><Meter a={p.reached} b={p.total}/><small>평균 {duration(p.mean_ms)} · 중앙 {duration(p.median_ms)} ({p.timed}건)</small><small>중단 {p.aborted} / {p.reached}방 · {pct(p.aborted,p.reached)}</small></div>)}</Panel><Episodes d={d}/></>
}
function Content({d}:{d:Summary}){
 const [view,change]=useState(1)
 const list=[...d.clues].sort((a,b)=>a.found/a.total-b.found/b.total)
 return <><KPI cells={[['최종 지목 성공률',pct(d.correct,d.decided),d.correct+' / '+d.decided+'개 판정 방'],['최저 증거 발견율',list.length?pct(list[0].found,list[0].total):'—',list[0]?.name??'표본 없음']]}/>
 <Panel title="조사 항목 분석" desc={(ops?"버전별 익명 항목 번호입니다. ":"합성 항목 01–03은 1차, 04–06은 2차 조사입니다. 실제 사건 자료와 무관합니다.　")+Object.values(titles).map((t,i)=>'ABCD'[i]+' '+t).join('　')}>
 <div className="switch">{['장소 방문','증거 발견·공유','퍼즐'].map((x,i)=><button key={x} aria-pressed={view===i} onClick={()=>change(i)}>{x}</button>)}</div>
 {view===0?<><p>방문한 방 / 조사 단계에 도달한 방</p><Chart lines={d.places.map(x=>[x.name,x.hits,x.total])}/></>:view===1?<><p>발견율이 낮은 순서 · 직접 발견 / 도달한 방 · 수동 공유 / 직접 발견한 방</p>
 {list.map(x=><div className="dual" key={x.name}><b>{x.name}</b><div>발견<Meter a={x.found} b={x.total}/></div><div>공유<Meter blue a={x.manual} b={x.found}/></div></div>)}</>:<><p>발견 / 도달 방의 참가자 · 해결 및 힌트 사용 / 발견한 참가자</p>
 {d.puzzles.map(x=><div className="dual puzzle" key={x.name}><b>{x.name}</b><div>발견<Meter a={x.opened} b={x.total}/></div><div>해결<Meter blue a={x.solved} b={x.opened}/></div><div>힌트<Meter a={x.hinted} b={x.opened}/></div></div>)}</>}
 </Panel><Episodes d={d}/></>
}
function Reliability({d}:{d:Summary}){
 return <><KPI cells={[['기록 완전성',pct(d.complete,d.created),d.complete+' / '+d.created+'개 방'],['불완전 기록',d.created-d.complete,'시작 이후 집계 제외'],['미종결',d.ongoing,'진행 또는 결과 확인 중'],['중단',d.aborted,'명시적 중단 상태']]}/>
 <Panel title="계측 현황" desc="아직 기록하지 않는 행동은 서버 종료나 접속 로그를 이용해 추정하지 않습니다.">{['실제 사용자 결과 열람률','연결 끊김·재접속 성공률','스킵 동의 취소 사유','음성 재생 성공률','참가자 만족도','배치 유실률'].map(x=><div className="episode" key={x}>{x}<span>미수집</span></div>)}</Panel></>
}


const types:Record<string,string>={MINUTES_RANGE:'소요 시간 범위',ROUND_VOTE_ADVANCE:'투표 진행 조건',AREA_OUT_OF_BOUNDS:'이미지 좌표 범위',RELATION_UNKNOWN_TARGET:'관계 대상 참조',TIMELINE_MET_SELF:'자기 대면 기록',ENDING_MISSING:'엔딩 누락',TIME_OVERLAP:'동시각 장소 충돌',PRIVATE_LEAK:'공개 범위 위반',KNOWLEDGE_EARLY:'인지 시점 위반',ALIBI_CONFLICT:'상호 진술 충돌'}
const groups:Record<string,string>={normal:'정상',single:'단일',compound:'복합',semantic:'의미',hard_normal:'혼동 정상'}
function CommonPanel({data}:{data:Common|null}){
 if(!data)return <p>공통 평가 결과 없음</p>
 const methods=['extended','llm','hybrid']
 const labels=['확장 규칙','Codex','하이브리드']
 const m=data.metrics
 return <section id="common"><Panel title="공통 평가 · 합성 20건" desc="정상 · 구조 · 의미 · 복합 · 혼동 정상 각 4건. 과거 분할 필터와 무관한 단일 실험입니다.">
 <div className="notice">규칙만 탐지 {data.rules_only}건 · Codex만 탐지 {data.codex_only}건 · 공통 {data.both}건<br/>
 규칙에 Codex를 더한 결과　추가 탐지 {m.hybrid.tp-m.extended.tp}건 · 추가 오탐 {m.hybrid.fp-m.extended.fp}건</div>
 {methods.map((k,i)=><div key={k}>
 <div className="score"><span>{labels[i]} F1</span><div><i style={{width:m[k].f1*100+'%'}}/></div><b>{(100*m[k].f1).toFixed(2)}%</b></div>
 <small>정밀도 {fmt(m[k].precision)} · 재현율 {fmt(m[k].recall)} · 오탐률 {fmt(m[k].fpr)} · 보류 {fmt(m[k].held)}</small>
 <p>TP {m[k].tp} · FP {m[k].fp} · FN {m[k].fn} · TN {m[k].tn} · {m[k].total_ms} ms</p></div>)}
 <small>사례당 10개 유형·필드 쌍 기준. 시간은 로컬 규칙 검사와 저장 응답 처리만 포함합니다. Codex 구독 사용 · 추가 API 비용 0원</small>
 <details><summary>유형별 탐지 건수 / 주입 건수</summary>
 {Object.entries(data.byType).map(([k,v])=><div key={k}><h4>{types[k]}</h4>{methods.map((method,i)=><div key={method}>{labels[i]}<Meter a={v[i]} b={v[3]} blue={i===0}/></div>)}</div>)}</details>
 <p>정답 미제공 · 파일 권한 미분리 · 동일 Codex 판정 재사용. 시간표 두 항목이 한 ID에 묶여 Codex 지적 1건은 근거 검사에서 보류됐고 규칙이 포착했습니다. 소규모 합성 사례의 결과로 실제 시나리오 성능을 추정할 수 없습니다.</p>
 </Panel></section>
}
function QualityPage({q}:{q:Quality}){
 const measured=q.methods.filter((m):m is Exclude<typeof m,Future>=>!('measured' in m))
 const planned=q.methods.filter(m=>'measured' in m)
 const baseline=measured[0]
 const delta=(value:number|null,base:number)=>value==null?'미측정':((value-base)>0?'+':'')+((value-base)*100).toFixed(2)+'%p'
 const display=(x:number|null,unit='')=>x==null?'미측정':x+unit
 const rate=(x:number|null)=>x==null?'미측정':fmt(x)
 return <><CommonPanel data={q.common}/><div className="notice">과거 평가 {q.seal} · 전체 80건 · 개발 40 / 최종 40　선택한 {q.size}건의 구성　{Object.entries(q.groups).map(([k,n])=>groups[k]+' '+n).join(' · ')}</div>
 <div className="pair">{measured.map(m=><Panel key={m.key} title={m.key==='classic'?'기존 규칙':'확장 규칙'} desc={'검증기 '+m.version+' · 완전 일치 '+m.exact+' / '+q.size}>
 {(['precision','recall','f1','fpr'] as const).map((k,i)=><div className="score" key={k}><span>{['Precision','Recall','F1-score','오탐률'][i]}</span><div><i style={{width:m[k]*100+'%'}}/></div><b>{(100*m[k]).toFixed(2)}%</b></div>)}
 {m.key==='extended'&&<small>기존 대비 재현율 {delta(m.recall,baseline.recall)} · F1 {delta(m.f1,baseline.f1)}</small>}
 <p>TP {m.tp} · FP {m.fp} · FN {m.fn} · TN {m.tn}</p>
 <small>총 {(m.total_ms/1000).toFixed(3)}초 · 중앙 {m.median_ms.toFixed(2)}ms · P95 {m.p95_ms.toFixed(2)}ms</small></Panel>)}</div>
 <Panel title="오류 유형별 탐지율" desc="유형별 탐지 건수 / 주입한 오류 건수 · 두 방법이 모두 놓친 유형은 추가 검토 대상입니다.">
 {Object.entries(types).map(([key,name])=><div className="dual" key={key}><b>{name}</b>{measured.map(m=><div key={m.key}>{m.key==='classic'?'기존':'확장'}<Meter a={m.types[key][0]} b={m.types[key][1]} blue={m.key==='classic'}/></div>)}</div>)}</Panel>
 <details id="archive"><summary>과거 계획 · GPT-5 mini API 실험 (미실행)</summary><Panel title="의미 검증 비교" desc="기존 분할은 과거 비교용입니다. 아래 80건의 모델은 과거 계획입니다. API 실험은 중단했으며 별도 합성 평가와 합산하지 않습니다.">
 <div className="pair">{planned.map(m=><Panel key={m.key} title={m.key==='llm'?'LLM 단독':'하이브리드'} desc={m.model+' · '+m.version}>
 <small>프롬프트 {m.prompt}</small>
 <dl className="experiments">{[
 ['Precision / Recall',rate(m.precision)+' / '+rate(m.recall)],['F1 / 기존 대비',rate(m.f1)+' / '+delta(m.f1,baseline.f1)],
 ['오탐률 / 오탐 / 미탐',rate(m.fpr)+' / '+display(m.fp)+' / '+display(m.fn)],
 ['보류율 / 반복 일관성',rate(m.abstention)+' / '+rate(m.consistency)],
 ['실행 시간 / 호출',display(m.total_ms,' ms')+' / '+display(m.attempts,'회')],
 ['입력 / 출력 토큰',display(m.tokens_in)+' / '+display(m.tokens_out)],
 ['실제 API 비용',display(m.cost_usd,' USD')]
 ].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
 {m.measured?<Chart lines={Object.entries(m.types).filter(([,v])=>v[0]!=null).map(([k,[a,b]])=>[types[k],a!,b])}/>:<small>유형별 탐지율 미측정</small>}</Panel>)}</div>
 <p>규칙 검사는 API 호출 0회입니다. 시간은 단일 실행이며 원본 계열이 적어 새 서사에 대한 일반화는 확인되지 않았습니다.</p></Panel>
 </details><Panel title="Codex · 합성 단문 8건" desc="기존 분할 필터와 독립 · 정답 미제공 · 파일 권한은 공유되어 엄격한 블라인드 검증은 아닙니다.">
 <p>확장 규칙은 구조화된 시간표와 역할 정보가 필요해 이 표본에는 적용할 수 없습니다. 하이브리드는 의미 판정만 사용했습니다.</p>
 <div className="pair">{planned.map(({key,pilot:p})=><Panel key={key} title={key==='llm'?'Codex 단독':'하이브리드 · 규칙 기여 없음'}>
 {p?<><p>Precision {rate(p.precision)} · Recall {rate(p.recall)} · F1 {rate(p.f1)}</p>
 <p>오탐률 {rate(p.fpr)} · 오탐 {p.fp} · 미탐 {p.fn}</p>
 <Chart lines={Object.entries(p.by_type).map(([k,[a,b]])=>[({ALIBI_CONFLICT:'진술 충돌',KNOWLEDGE_EARLY:'지식 시점',TIME_OVERLAP:'시간 중복'} as Record<string,string>)[k],a,b])}/>
 <small>반복 일치도 {rate(p.consistency)} · 경고가 있는 3쌍 기준</small></>:<p>합성 결과 없음</p>}</Panel>)}</div>
 <p>Codex 구독 사용 · 추가 API 비용 0원 · 2건씩 3회 판정(나머지 6건 각 1회). 모델 세부 설정과 생성 시간, 토큰은 미측정입니다.</p></Panel></>
}
const filters=[
 ['days','기간',{'7':'최근 7일','30':'최근 30일','90':'최근 90일'}],
 ['episode','에피소드',{all:'전체 에피소드',...titles}],
 ['version','합성 버전',{all:'모든 버전',v1:'v1',v2:'v2'}],
 ['seats','인원',{'0':'전체 인원','4':'4인','5':'5인'}]
] as const
const defaults={days:'30',episode:'all',version:'all',seats:'0'}
export default function App(){
 const [tab,go]=useState(0),[f,filter]=useState(defaults),[split,choose]=useState('final')
 const [result,save]=useState<{key:string,value?:Summary|Quality}>()
 const [retry,refresh]=useState(0)
 const ai=tab===4
 const url=ai?'/api/quality?split='+split:'/api/summary?'+new URLSearchParams(f)
 const key=url+'#'+retry
 useEffect(()=>{
   const c=new AbortController()
   fetch(url,{signal:c.signal,cache:'no-store'}).then(async r=>{
     if([401,403].includes(r.status)){location.replace('/login');return}
     if(!r.ok)throw Error()
     const value=await r.json()
     if(!c.signal.aborted)save({key,value})
   }).catch(()=>{if(!c.signal.aborted)save({key})})
   return ()=>c.abort()
 },[url,key])
 useEffect(()=>{
   const verify=()=>{if(!document.hidden)fetch('/api/session',{cache:'no-store'}).then(r=>{if(!r.ok)location.replace('/login')}).catch(()=>location.replace('/login'))}
   const timer=setInterval(verify,30000)
   document.addEventListener('visibilitychange',verify)
   window.addEventListener('pageshow',verify)
   return ()=>{clearInterval(timer);document.removeEventListener('visibilitychange',verify);window.removeEventListener('pageshow',verify)}
 },[])
 const d=result?.value as Summary
 let body:ReactNode
 if(result?.key!==key)body=<section role="status">집계 중…</section>
 else if(!result.value)body=<section role="alert">집계 자료를 불러오지 못했습니다. <Button onClick={()=>refresh(retry+1)}>다시 시도</Button></section>
 else if(ai)body=<QualityPage q={result.value as Quality}/>
 else if(d.status!=='ok')body=<section role="status">{d.status==='small'?'표본 부족 · 5개 미만의 방은 공개하지 않습니다.':'선택한 조건에 해당하는 데이터가 없습니다.'} <Button onClick={()=>filter(defaults)}>필터 초기화</Button></section>
 else body=<><div className="source"><span>{ops?'운영 집계':'합성 스냅샷'} · {new Date(d.asof).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})} KST</span><span>유효 기록 {d.complete} / {d.created} · {pct(d.complete,d.created)} {d.suppressed?' · 소수 표본 제외':''}</span></div>
 {tab===0?<Overview d={d}/>:tab===1?<Flow d={d}/>:tab===2?<Content d={d}/>:<Reliability d={d}/>}
 <p className="note">{ops?'운영 7·30일':'합성 7·30·90일'} 생성일 기준 · 유효한 시작 방은 24시간 관찰 후 집계합니다. 서버 종료는 실제 사용자의 완주와 다릅니다. 5방 미만 묶음은 합계에서도 제외합니다. 분모가 없으면 — 로 표시합니다.</p></>
 return <><header><div className="wrap"><div className="bar"><strong>CRIME FILE</strong><span>관리자</span><em>{ops?'운영 전용':'로컬 전용'}</em><form method="post" action="/logout"><button><Icon name="lock" size={15}/> 로그아웃</button></form></div>
 <nav>{tabs.map((x,i)=><button key={x} aria-current={tab===i?'page':undefined} onClick={()=>go(i)}>{x}</button>)}</nav></div></header>
 <main className="wrap"><h1>{tabs[tab]} <em>{ai?'저장된 평가 결과':ops?'실사용 등록 방':'합성 데이터 · 데모'}</em></h1><p>{hints[tab]}</p>
 {ai?<div className="switch"><button aria-pressed={split==='dev'} onClick={()=>choose('dev')}>개발셋</button><button aria-pressed={split==='final'} onClick={()=>choose('final')}>최종 평가셋</button></div>:<div className="filters">{filters.filter(([k])=>!ops||k!=='version').map(([k,label,options])=><label key={k}>{label}<select id={k} value={f[k]} onChange={e=>filter({...f,[k]:e.target.value})}>{Object.entries(options).filter(([v])=>!ops||v!=='90').map(([v,t])=><option key={v} value={v}>{t}</option>)}</select></label>)}</div>}
 {ops&&!ai&&result?.key===key&&d?.health&&<section className="notice">
 수집 {health[d.health]} · 마지막 성공 {d.asof?new Date(d.asof).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})+' KST':'없음'}
 <br/>누적 실패 {d.failures??'—'}회 · 누락 추정 {d.gaps??'—'}주기
 {d.agreements&&<p>시작 인원 합계 {d.participants}명 · 조사 종료 동의 {d.agreements[0]}회 · 취소 {d.agreements[1]}회 (자동 포함)</p>}
 </section>}
 {body}</main></>
}


