import React,{useEffect,useState} from 'react';
type Api=(path:string,body?:unknown)=>Promise<any>;
type Provider={name:string;version:string;revision:number;active:boolean;occupied:boolean;transport:string;
  operations:{kind:string;id:string;scope:string;method:string;employees:string[]}[]};
export function Providers({api,reload}:{api:Api;reload:()=>void}){
  const [providers,setProviders]=useState<Provider[]>([]),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
  useEffect(()=>{let alive=true;api('site/providers').then(x=>alive&&setProviders(x)).catch(e=>alive&&setMessage(String(e)));return()=>{alive=false}},[]);
  return <section className="panel"><h2>可发布的现场连接</h2>{!providers.length&&<p>当前没有候选连接。站点运维人员可在 AIDC_PROVIDER_CATALOG_FILE 登记 MCP 地址、凭据引用和操作模板。</p>}
  {providers.map(p=><details key={p.name}><summary>{p.name} · {p.occupied?'同名已占用':p.active?'已发布':'待发布'}</summary>
    <small>{p.transport} · 配置版本 {p.version.slice(0,12)}</small>{p.operations.map(o=><p key={o.kind+o.id}>{o.kind==='reads'?'只读':'需批准的写操作'} · {o.method} · {o.scope}<small>员工 {o.employees.join('、')||'仅限人工审批路径'}</small></p>)}
    <button disabled={busy||p.occupied} onClick={async()=>{setBusy(true);try{await api('site/providers/'+encodeURIComponent(p.name),{version:p.version,revision:p.revision,active:!p.active});setProviders(await api('site/providers'));reload();setMessage(p.active?'已停用连接':'工具发现通过，已发布该版本');}catch(e){setMessage(String(e));}finally{setBusy(false)}}}>{p.active?'停用此供应方':'核对现场工具并发布'}</button></details>)}<output>{message}</output></section>;
}

export function Trial({api,select}:{api:Api;select:(id:string)=>void}){
  const [ready,setReady]=useState<any>(),[busy,setBusy]=useState(false),[error,setError]=useState('');
  useEffect(()=>{let active=true;api('site/readiness').then(x=>active&&setReady(x)).catch(e=>active&&setError(String(e)));return()=>{active=false}},[]);
  return <section className="panel"><h2>首次接入试派</h2><p>总控选一位已发布的员工读取本案原始委托，再将结果回报总控。打开「任务与派工」核对真实执行记录。</p>
  <small>配置负责人 · {ready?.administrators?.join('、')||'正在查询'}</small><small>模型 {ready?.model||'查询中'} · 总控 {ready?.chief?'已发布':'待发布'} · 专项员工 {ready?.workers??0} 位</small>
  <button disabled={busy||!ready?.chief||!ready.workers||ready.model==='missing'} onClick={async()=>{setBusy(true);try{const r=await api('cases',{key:crypto.randomUUID(),text:'本站首次接入试派。请总控委派一位专项员工调用 read_case_input 读取本案原始委托，报告案号和输入来源。收到员工回报后请说明试派结果和证据缺口。'});select(r.id)}catch(e){setError(String(e))}finally{setBusy(false)}}}>试派一单</button><output>{error}</output></section>;
}
