import React,{useEffect,useState} from 'react';
import type {Assignment} from './Assignments';

type Api = (path:string,body?:unknown)=>Promise<any>;
type Link = {source:string;external_id:string;assignment:string|null};

export function TicketBinding({api,caseId,items,edit}:{api:Api;caseId:string;items:Assignment[];edit:boolean}) {
  const [link,setLink]=useState<Link|null>(null),[sources,setSources]=useState<string[]>([]);
  const [source,setSource]=useState(''),[number,setNumber]=useState(''),[assignment,setAssignment]=useState('');
  const [error,setError]=useState(''),[busy,setBusy]=useState(false);
  const path='cases/'+caseId+'/external-ticket';
  useEffect(()=>{
    let active=true;
    Promise.all([api(path),edit?api(path+'-sources'):[]]).then(([current,registered])=>{
      if(active){
        setLink(current);setSources(registered);setSource(current?.source??registered[0]??'');
        setNumber(current?.external_id??'');
      }
    }).catch(e=>{if(active)setError(String(e));});
    return ()=>{active=false;};
  },[caseId,edit]);
  if(!link&&!sources.length&&!error)return null;
  const worker=items.find(item=>item.id===link?.assignment);
  return <details className="panel"><summary>外部工单续办{link?' · '+link.source+' / '+link.external_id:''}</summary>
    {link?.assignment?<p>后续已授权的外部评论由 {worker?.employee_name||'原员工'} 在原委派处理。<br/><code>{link.assignment}</code></p>:
      edit&&items.length>0&&<form onSubmit={async e=>{
        e.preventDefault();setBusy(true);setError('');
        try{setLink(await api(path,{source,external_id:number.trim(),assignment}));}
        catch(e){setError(String(e));}finally{setBusy(false);}
      }}>
        <label>外部工单连接<select value={source} disabled={Boolean(link)} onChange={e=>setSource(e.target.value)}>
          {sources.map(name=><option key={name}>{name}</option>)}
        </select></label>
        <label>外部工单编号<input value={number} readOnly={Boolean(link)} onChange={e=>setNumber(e.target.value)} maxLength={150}/></label>
        <label>关联原委派<select value={assignment} onChange={e=>setAssignment(e.target.value)}>
          <option value="">选择本案的专项目标</option>
          {items.map(item=><option key={item.id} value={item.id}>{item.employee_name} · {item.question.slice(0,60)}</option>)}
        </select></label>
        <button disabled={busy||!source||!number.trim()||!assignment}>关联外部工单</button>
      </form>}
    {error&&<p role="alert">{error}</p>}
  </details>;
}
