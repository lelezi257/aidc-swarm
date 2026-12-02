import React,{useEffect,useState} from 'react';
type Summary={id:string;goal:string;updated:string;origin:string;pending:number;waiting:boolean;scope:string[];evidence_count:number};
export function Overview({api,select}:{api:(p:string)=>Promise<Summary[]>; select:(s:string)=>void}){
  const [cases,setCases]=useState<Summary[]>([]),[error,setError]=useState('');
  useEffect(()=>{let alive=true;let timer:number;async function load(){
    try{const v=await api('overview');if(alive)setCases(v);}catch(e){if(alive)setError(String(e));}
    if(alive)timer=window.setTimeout(load,5000);
  }load();return()=>{alive=false;window.clearTimeout(timer);};},[]);
  return <article><h1>值班总览</h1><div className="metrics">
    <section><small>可见任务</small><b>{cases.length}</b></section><section><small>待审批动作</small><b>{cases.reduce((v,c)=>v+c.pending,0)}</b></section>
    <section><small>等待人工确认</small><b>{cases.filter(c=>c.waiting).length}</b></section></div>
    <h2>最近任务</h2>{cases.length===0&&<p>本站没有你能查看的任务。</p>}
    {[...cases].sort((a,b)=>b.updated.localeCompare(a.updated)).map(c=><button className="case-row" key={c.id} onClick={()=>select(c.id)}>
      <strong>{c.goal}</strong><small>{c.origin==='alert'?'监控告警':'人工委托'} · {c.evidence_count} 项现场回执 · {c.updated} UTC</small>
      {c.scope.map(k=><small key={k}>{k}</small>)}</button>)}<output>{error}</output></article>
}
