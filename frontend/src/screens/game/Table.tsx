import {useEffect,useState,useRef} from 'react'
import type {RoleCardDTO,StateDTO} from '../../api/types.ts'
import './table.css'

export function TableEffects({state,offset}:{state:StateDTO;offset:number}){
 const p=state.phase
 const live=state.room.status==='RUNNING'
 const key=live?p?.roundIndex+'-'+p?.stage:state.room.status
 const warned=useRef('')

 useEffect(()=>{
  if(!live || !window.isSecureContext)return
  const {wakeLock}=navigator
  let lock:WakeLockSentinel|undefined,disposed=false
  const request=async()=>{
   if(document.hidden||!wakeLock||lock&&!lock.released)return
   try{const next=await wakeLock.request('screen')
    if(disposed||document.hidden)await next.release()
    else lock=next
   }catch{/* 배터리 절약 또는 미지원 */}
  }
  void request()
  document.addEventListener('visibilitychange',request)
  return ()=>{disposed=true;document.removeEventListener('visibilitychange',request);void lock?.release().catch(()=>{})}
 },[live])
 useEffect(()=>{
  navigator.vibrate?.([200,100,200])



 },[key])
 useEffect(()=>{
  if(!live||p?.type!=='vote'||p.paused||!p.endsAt||p.stage==='revote_discussion'||warned.current===key)return
  const remaining=p.endsAt-Date.now()-offset
  if(remaining<=0)return
  const timer=setTimeout(()=>{warned.current=key;navigator.vibrate?.([200,100,200])},Math.max(0,remaining-10000))
  return ()=>clearTimeout(timer)
 },[live,key,p?.type,p?.paused,p?.endsAt,p?.stage,offset])
 return null
}

export function Secret({role,checked}:{role:RoleCardDTO;checked?:()=>void}){
 const [open,set]=useState(false)
 useEffect(()=>{
 const close=()=>set(false)
 window.addEventListener('blur',close)
 document.addEventListener('visibilitychange',close)
 return ()=>{window.removeEventListener('blur',close);document.removeEventListener('visibilitychange',close)}
 },[])
 const reveal=()=>{set(true);checked?.()}
 return <div className="desk-secret">
 {checked?<button className="desk-btn study-toggle" aria-expanded={open} onClick={()=>open?set(false):reveal()}>{open?'가리기':'역할 열기'}</button>:
 <button className="desk-btn" style={{touchAction:'none',userSelect:'none'}} onContextMenu={e=>e.preventDefault()}
 onPointerDown={e=>{if(e.button===0){e.currentTarget.setPointerCapture(e.pointerId);reveal()}}}
 onLostPointerCapture={()=>set(false)} onPointerUp={()=>set(false)} onPointerCancel={()=>set(false)}
 onKeyDown={e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();reveal()}}} onKeyUp={()=>set(false)} onBlur={()=>set(false)}>
 {open?'손을 떼면 가려집니다':'꾹 눌러서 비밀 확인하기'}</button>}
 {open?<section className={role.culpritBrief?'desk-red':''}>
 <h3>{role.culpritBrief?'당신은 범인입니다':'당신은 범인이 아닙니다'}</h3>
 <p>{role.actionGuide || role.goal}</p>
 {role.culpritBrief && role.culpritTip && <p><b>대화 팁</b> {role.culpritTip}</p>}
 <ul>{(role.summary?.length?role.summary:role.secrets).map((t,i)=><li key={i}>{t}</li>)}</ul>
 {checked&&<>
 <details><summary>개인 비밀과 사건의 내막</summary>
 {[...role.secrets,role.culpritBrief].filter(Boolean).map((v,i)=><p key={i}>{v}</p>)}</details>
 <details><summary>인물 관계와 내가 아는 사실</summary>
 {[role.relationToVictim,...role.relations.map(r=>r.text),...role.knownFacts,...(role.heard??[]),...(role.guesses??[])].filter(Boolean).map((v,i)=><p key={i}>{v}</p>)}</details>
 <details><summary>행동 지침과 대본 원문</summary>
 {[role.goal,role.actingNotes,role.answerGuide,role.whereabouts,...(role.fullScript??[])].filter(Boolean).map((v,i)=><p key={i}>{v}</p>)}</details>
 </>}
 </section>:<div className="desk-mask" aria-hidden="true">비공개 · 개인 화면</div>}
 </div>
}

export function Identity({role}:{role:RoleCardDTO}){
 return <div className="desk-id"><b>{role.character.name}</b><span>{role.publicAlibi||role.character.job}</span></div>
}

export function PersonalCards({role,ready}:{role:RoleCardDTO;ready:()=>void}){
 const [secret,next]=useState(false)
 const x=useRef(0)
 return <section className="desk-card" onTouchStart={e=>{x.current=e.touches[0].clientX}}
 onTouchEnd={e=>{if((e.target as HTMLElement).closest('button,summary,details'))return
 const dx=e.changedTouches[0].clientX-x.current;if(Math.abs(dx)>60)next(dx<0)}}>
 <div className="desk-track"><i/><i/><i className={secret?'':'dim'}/></div>
 <small>{secret?'03　/　03　개인 비밀':'02　/　03　내 역할'}</small>
 {secret?<><Secret role={role} checked={ready}/><button className="desk-btn" onClick={()=>next(false)}>‹ 내 행적</button></>:<>
 <h2>{role.character.name} · {role.character.job}</h2>
 {role.publicAlibi&&<p><b className="desk-safe">사실대로 공개 가능</b> {role.publicAlibi}</p>}
 <div className="desk-log"><b>내 행적 · 본인만 확인</b>
 {role.timeline?.length?role.timeline.map((t,i)=><p key={i}><b>{t.time} {t.place}</b> {t.text}</p>):<p>{role.whereabouts}</p>}
 </div>
 <button className="desk-btn" onClick={()=>next(true)}>비밀 확인으로 ›</button></>}
 </section>
}
