import {useEffect,useState} from 'react'
import type {RoleCardDTO} from '../../api/types.ts'
import {get} from '../../api/client.ts'
export function usePersonal(code:string,token:string,enabled:boolean){
 const [record,save]=useState<{code:string;token:string;role?:RoleCardDTO} | null>(null)
 const [retry,again]=useState(0)
 useEffect(()=>{
   if(!enabled)return
   let live=true
   get<RoleCardDTO>('/rooms/'+encodeURIComponent(code)+'/me/role',token)
    .then(role=>{if(live)save({code,token,role})})
    .catch(()=>{if(live)save({code,token})})
   return ()=>{live=false}
 },[code,token,enabled,retry])
 return {role:enabled&&record?.code===code&&record.token===token?record.role:undefined,
 retry:()=>again(x=>x+1)}
}
