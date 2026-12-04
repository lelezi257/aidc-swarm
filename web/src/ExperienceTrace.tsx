import React, { useEffect, useState } from 'react';

type Doc = {ref:string;kind:string;name:string;title?:string;number?:number;summary:string};
type Step = {event:string;tool:string;status:string;occurred_at:string;referenced_documents:string[]};
type Result = {version:string;knowledge_copy_available:boolean;documents:Doc[];
  reads:Step[];steps?:Step[]};
const t=(zh:string,en:string)=>document.documentElement.lang==='en'?en:zh;

export function ExperienceTrace({request,path,api}:{request:string;path:string;api:(p:string)=>Promise<Result>}){
  const [value,setValue]=useState<Result>(),[error,setError]=useState('');
  useEffect(()=>{
    let active=true;
    api('cases/'+encodeURIComponent(path)+'/experience/'+encodeURIComponent(request)).then(v=>{if(active)setValue(v);})
      .catch(e=>{if(active)setError(String(e));});
    return ()=>{active=false;};
  },[path,request]);
  return <section data-testid="aidc-experience-trace"><h3>{t('这一轮能用哪些经验','Experience available in this turn')}</h3>
    {error&&<output>{error}</output>}{value&&<>
      <small>{t('员工发布版本','Published employee version')} · {value.version}</small>
      {!value.knowledge_copy_available&&<p>{t('当前站点缺少当时的知识副本，候选 Memory 无法核对。','Historical knowledge copy unavailable on this site.')}</p>}
      {!value.documents.length&&<p>{t('没有可核对的本站经验。','No site documents could be confirmed.')}</p>}
      {value.documents.map(d=>{
        const reads=value.reads.filter(r=>r.referenced_documents.includes(d.ref));
        return <details key={d.ref}><summary>{d.kind==='skill'?'Skill':'知识'} · {d.title||d.name}{d.number?` v${d.number}`:''} · {
          reads.length?t('有读取记录','Read recorded'):t('未见读取记录','No recorded read')}</summary>
          <small>{d.ref}</small><p>{d.summary}</p>{reads.map(r=><small key={r.event}>{r.occurred_at} · {r.tool} · {r.event}</small>)}</details>;
      })}
      {value.steps?.some(step=>step.referenced_documents.length>0)&&<ol aria-label="读取与现场取证顺序">{value.steps.filter(s=>s.referenced_documents.length||/search_case_experience|read_site_evidence/.test(s.tool)).map(s=><li key={s.event}>
        {s.referenced_documents.length?s.referenced_documents.map(ref=>{const doc=value.documents.find(d=>d.ref===ref);return doc?`${doc.title||doc.name} v${doc.number||'?'}`:ref;}).join('、'):s.tool==='read_site_evidence'?'查询现场证据':'搜索经验目录'} · {s.status==='succeeded'?'成功':s.status}
        <small>{s.occurred_at} · {s.tool}</small></li>)}</ol>}</>}</section>;
}
