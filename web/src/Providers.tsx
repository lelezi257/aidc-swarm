import React,{useEffect,useState} from 'react';
type Api=(path:string,body?:unknown)=>Promise<any>;
import type {Worker} from './WorkerRole';

type Provider={name:string;version:string;revision:number;active:boolean;occupied:boolean;transport:string;
  employee_slots:string[];assignments:Record<string,string>;
  operations:{kind:string;id:string;scope:string;method:string;employees:string[];employee_slots:string[]}[]};
export function Providers({api,reload}:{api:Api;reload:()=>void}){
  const [providers,setProviders]=useState<Provider[]>([]),[workers,setWorkers]=useState<Worker[]>([]);
  const [drafts,setDrafts]=useState<Record<string,Record<string,string>>>({});
  const [busy,setBusy]=useState(false),[message,setMessage]=useState('');
  useEffect(()=>{
    let alive=true;
    Promise.all([api('site/providers'),api('team')]).then(([entries,team])=>{
      if(alive){setProviders(entries);setWorkers(team.filter((w:Worker)=>!w.chief&&w.enabled&&w.version));}
    }).catch(e=>alive&&setMessage(String(e)));
    return()=>{alive=false};
  },[]);
  async function publish(p:Provider,active:boolean,assignments:Record<string,string>){
    setBusy(true);setMessage('');
    try{
      await api('site/providers/'+encodeURIComponent(p.name),{version:p.version,revision:p.revision,active,assignments});
      setProviders(await api('site/providers'));reload();
      setMessage(active?'工具发现通过，现场连接已发布':'已停用连接');
    }catch(e){setMessage(String(e));}finally{setBusy(false);}
  }
  return <section className="panel"><h2>可发布的现场连接</h2>
    {!providers.length&&<p>当前没有候选连接。请向站点运维人员获取已登记的 MCP 连接。</p>}
    {providers.map(p=>{
      const pick=drafts[p.name]??p.assignments;
      return <details key={p.name}><summary>{p.name} · {p.occupied?'同名已占用':p.active?'已发布':'待发布'}</summary>
        <small>{p.transport} · 配置版本 {p.version.slice(0,12)}</small>
        {p.operations.map(o=><p key={o.kind+o.id}>{o.kind==='reads'?'只读':'需批准的写操作'} · {o.method} · {o.scope}
          <small>{[...o.employee_slots,...o.employees].join('、')||'由站点授权'}</small></p>)}
        {p.employee_slots.map(slot=><label key={slot}>{slot}<select aria-label={slot} value={pick[slot]||''}
          onChange={e=>{const value=e.target.value;setDrafts(d=>({...d,[p.name]:{...pick,[slot]:value}}));}}>
          <option value="">请选择已发布的员工</option>
          {workers.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}
        </select></label>)}
        {!workers.length&&!!p.employee_slots.length&&<p>请先在「Agent 团队」发布专项员工。</p>}
        <button disabled={busy||p.occupied||p.employee_slots.some(slot=>!pick[slot])}
          onClick={()=>publish(p,true,pick)}>{p.active?'重新发布授权':'核对现场工具并发布'}</button>
        {p.active&&<button disabled={busy} onClick={()=>publish(p,false,p.assignments)}>停用此供应方</button>}
      </details>;
    })}
    <output>{message}</output>
  </section>;
}

export function Trial({api,select}:{api:Api;select:(id:string)=>void}){
  const [ready,setReady]=useState<any>(),[busy,setBusy]=useState(false),[error,setError]=useState('');
  useEffect(()=>{let active=true;api('site/readiness').then(x=>active&&setReady(x)).catch(e=>active&&setError(String(e)));return()=>{active=false}},[]);
  return <section className="panel"><h2>首次接入试派</h2><p>总控选一位已发布的员工读取本案原始委托，再将结果回报总控。打开「任务与派工」核对真实执行记录。</p>
  <small>配置负责人 · {ready?.administrators?.join('、')||'正在查询'}</small><small>模型 {ready?.model||'查询中'} · 总控 {ready?.chief?'已发布':'待发布'} · 专项员工 {ready?.workers??0} 位</small>
  <button disabled={busy||!ready?.chief||!ready.workers||ready.model==='missing'} onClick={async()=>{setBusy(true);try{const r=await api('cases',{key:crypto.randomUUID(),text:'本站首次接入试派。请总控委派一位专项员工调用 read_case_input 读取本案原始委托，报告案号和输入来源。收到员工回报后请说明试派结果和证据缺口。'});select(r.id)}catch(e){setError(String(e))}finally{setBusy(false)}}}>试派一单</button><output>{error}</output></section>;
}
