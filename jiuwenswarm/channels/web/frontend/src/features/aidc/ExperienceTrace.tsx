import React, { useEffect, useState } from 'react';

type Doc = {ref:string;kind:string;name:string;summary:string};
type Result = {version:string;knowledge_copy_available:boolean;documents:Doc[];
  reads:{event:string;tool:string;occurred_at:string;referenced_documents:string[]}[]};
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
        return <details key={d.ref}><summary>{d.kind==='skill'?'Skill':'Memory'} · {d.name} · {
          reads.length?t('有读取记录','Read recorded'):t('未见读取记录','No recorded read')}</summary>
          <small>{d.ref}</small><p>{d.summary}</p>{reads.map(r=><small key={r.event}>{r.occurred_at} · {r.tool} · {r.event}</small>)}</details>;
      })}</>}</section>;
}
