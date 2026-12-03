import React,{useState} from 'react';
import type {CaseSummary,Entry} from './Workspace';
import {WorkspaceInventory} from './WorkspaceInventory';
import {caseTitle} from './Workspace';

export function ResourceIndex({cases,select,api,manage,configure}:{cases:CaseSummary[],select:(id:string)=>void;
  api:(path:string,body?:unknown)=>Promise<any>;manage:boolean;configure:()=>void}){
  const [query,setQuery]=useState('');
  const scopes=[...new Set(cases.flatMap(c=>c.scope))].sort();
  return <article><h1>现场资源</h1><WorkspaceInventory api={api} manage={manage} configure={configure}/>{scopes.length>0&&<><h2>关联工单</h2><label>按观测范围查找关联工单<input type="search" value={query} onChange={e=>setQuery(e.target.value)}/></label></>}
    {scopes.filter(s=>s.toLowerCase().includes(query.toLowerCase())).map(s=><section className="panel" key={s}><h2>{s}</h2>
      {cases.filter(c=>c.scope.includes(s)).map(c=><button className="case-row" key={c.id} onClick={()=>select(c.id)}><code>{c.id.slice(0,12)}</code>{caseTitle(c.goal)}</button>)}</section>)}
    </article>;
}

export function Observations({entries,ask}:{entries:Entry[],ask:(s:string)=>void}){
  const facts=entries.filter(e=>e.kind==='evidence.collected').map(e=>({seq:e.seq,v:JSON.parse(e.payload).observation})).filter(x=>x.v);
  if(!facts.length)return null;
  return <section className="panel observations"><h2>对象与观测</h2>{facts.map(({seq,v})=>{
    const other=facts.filter(f=>f.v.site===v.site&&f.v.object===v.object&&f.v.signal===v.signal&&f.v.sampled_at===v.sampled_at&&f.v.value!==v.value);
    const stale=Number.isFinite(Number(v.max_age_seconds))&&Date.now()-Date.parse(v.sampled_at)>Number(v.max_age_seconds)*1000;
    return <details className="fact" key={seq}><summary><b>{v.object}</b> · {v.signal} {String(v.value)} {v.unit} · #{seq}{other.length>0?" · 观测矛盾":""}{stale?" · 已过期":""}</summary><b>{v.site} / {v.object}</b><small>来源 {v.source} · #{seq} · {v.sampled_at}</small>
    <p>{v.signal} · {String(v.value)} {v.unit}</p>{v.depends_on&&<p>来源声明的依赖 · {v.depends_on}</p>}
    {other.length>0&&<p className="notice">同一时刻存在矛盾观测 · {other.map(x=>'#'+x.seq).join('、')}</p>}
    {stale&&<p className="notice">超过来源规定的有效时间，须重新取证。</p>}<button onClick={()=>ask('请核查回执 #'+seq+' 的采样时间、适用对象和反证。')}>核查观测</button></details>})}</section>;
}
