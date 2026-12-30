import {useEffect,useState} from 'react'
import type {StateDTO} from '../../api/types.ts'
import {GameImage} from '../../components/GameImage.tsx'
import {Sheet} from '../../ui/index.tsx'
import {Tm} from '../../ui/TimeText.tsx'
import './opening.css'

export function Opening({state,token,talk=false}:{state:StateDTO;token:string;talk?:boolean}){
 const [more,expand]=useState(false)
 const [reading,speak]=useState(false)
 const phase=state.phase!
 const still=state.images?.rounds?.find(r=>r.roundId===phase.roundId)?.image??state.images?.briefing
 const parts=phase.mcText.split(/\n\s*\n/)
 const title=talk?'이제 이야기를 시작하세요':'01　사건 브리핑'
 const summary=talk?phase.mcText:parts[0]
 const [length,type]=useState(0)
 useEffect(()=>{
   if(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)return
   let n=0
   const timer=setInterval(()=>{type(++n);if(n>=summary.length)clearInterval(timer)},20)
   return ()=>clearInterval(timer)
 },[summary])
 useEffect(()=>()=>{if(state.you.isHost)window.speechSynthesis?.cancel()},[state.you.isHost])
 const listen=()=>{
   window.speechSynthesis.cancel()
   if(reading){speak(false);return}
   const voice=new SpeechSynthesisUtterance(summary)
   voice.lang='ko-KR'
   voice.onend=voice.onerror=()=>speak(false)
   speak(true);window.speechSynthesis.speak(voice)
 }
 return <section className="cf-opening" aria-label={phase.title}>
 {still&&!talk&&<div className="cf-opening__frame" data-discovery="true">
 <GameImage image={still} token={token} eager zoomable fallbackAlt="현장 재연"/><span>현장 재연</span></div>}
 <div className="cf-opening__copy">
 <div className="desk-track"><i/><i className="dim"/><i className="dim"/></div>
 <h2>{title}</h2>
 {!talk&&state.you.isHost&&window.speechSynthesis&&<button className="desk-speech" onClick={listen}>{reading?'■ 중지':'▷ 함께 듣기'}</button>}
 <p aria-label={summary}><span aria-hidden="true">{window.matchMedia?.('(prefers-reduced-motion: reduce)').matches?summary:summary.slice(0,length)}</span></p>
 {!talk&&parts.length>1&&<button className="desk-btn" onClick={()=>expand(true)}>사건 전문 보기</button>}
 </div>
 <Sheet open={more} onClose={()=>expand(false)} title="사건 브리핑">{parts.slice(parts.length===4?1:0).map((part,i)=><p key={i}><Tm text={part}/></p>)}</Sheet>
 </section>
}
