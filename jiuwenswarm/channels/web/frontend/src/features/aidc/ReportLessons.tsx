import React,{useState} from 'react';
import type {Entry} from './Workspace';
export function ReportLessons({id,entries,edit,admin,api}:{id:string;entries:Entry[];edit:boolean;admin:boolean;api:(path:string,body:unknown)=>Promise<any>}){
  const [message,setMessage]=useState(''),[busy,setBusy]=useState(false);
  if(!entries.some(e=>e.kind==='case.closed'))return null;
  return <section><h2>从本案沉淀经验</h2>{entries.filter(e=>e.kind==='experience.drafted').map(e=>{
    const doc=JSON.parse(e.payload);const published=entries.find(x=>x.kind==='experience.published'&&JSON.parse(x.payload).draft===e.seq);
    return <details key={e.seq}><summary>{doc.name} · {published?'已发布':'待审阅'}</summary><small>{doc.author} · {doc.source}</small><pre>{doc.body}</pre>
      {admin&&!published&&<button disabled={busy} onClick={async()=>{setBusy(true);try{const r=await api('cases/'+id+'/experience-drafts/'+e.seq+'/publish',{});setMessage('已发布 '+r.ref)}catch(e){setMessage(String(e))}finally{setBusy(false)}}}>审阅后发布</button>}</details>})}
  {edit&&<details><summary>提炼经验草稿</summary><form onSubmit={async e=>{e.preventDefault();const f=e.currentTarget;setBusy(true);try{await api('cases/'+id+'/experience-drafts',{...Object.fromEntries(new FormData(f)),source:id});setMessage('草稿已经提交，等待审阅');f.reset()}catch(err){setMessage(String(err))}finally{setBusy(false)}}}>
    <label>类型<select name="kind"><option value="skill">排查步骤 · Skill</option><option value="memory">现场记忆 · Memory</option></select></label>
    <label>经验短名称<input name="name" pattern="[a-z][a-z0-9-]{0,47}" required/></label><label>适用条件<input name="summary" required/></label>
    <label>步骤或观察依据<textarea name="body" required/></label><button disabled={busy}>提交经验草稿</button></form></details>}<output>{message}</output></section>;
}
