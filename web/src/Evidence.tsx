import React, {useLayoutEffect,useState} from 'react';

type Entry = {seq:number; kind:string; at:string; payload:string};

export function Evidence({entries,ask,token,caseId,selected}:{token:string;caseId:string;entries:Entry[];ask:(question:string)=>void;selected?:{seq:number}}) {
  const [notice,setNotice]=useState(''),[source,setSource]=useState('');
  useLayoutEffect(()=>{if(selected?.seq)setSource('');},[selected]);
  async function download(seq:number){
    try {
      const r=await fetch('/api/cases/'+encodeURIComponent(caseId)+'/evidence/'+seq+'/original',{headers:{Authorization:'Bearer '+token}});
      if(!r.ok)throw Error((await r.json()).detail||String(r.status));
      const url=URL.createObjectURL(await r.blob());
      const link=document.createElement('a');link.href=url;link.download='evidence-'+seq+'.json';link.click();
      window.setTimeout(()=>URL.revokeObjectURL(url),4000);setNotice('');
    }catch(e){setNotice(String(e));}
  }
  const receipts=entries.filter(entry=>entry.kind==='evidence.collected');
  const actionAttachments=entries.filter(e=>e.kind.startsWith('action.')).filter(e=>{
    const p=JSON.parse(e.payload);return p.restricted_original||p.receipt?.restricted_original;
  });
  const failures = entries.filter(entry => entry.kind === 'evidence.failed');
  const match = entries.find(entry => entry.kind === 'site.matched');
  const snapshot = match ? JSON.parse(match.payload) : undefined;
  const english = document.documentElement.lang === 'en';
  return <section><h2>现场证据</h2>
    {snapshot && <details data-testid="aidc-case-source-match"><summary>
      {english ? 'Incident intake scope' : '受理时匹配的现场范围'} · {snapshot.source}
    </summary>
      {!snapshot.bindings.length && <p>{english ? 'No site rule matched this alert.' : '本次告警未命中已配置的现场规则。'}</p>}
      {snapshot.bindings.map((item:{signature:string; scope:string; kind:string; server:string; binding:string}) =>
        <p key={item.signature}>{item.scope} · {item.kind === 'reads' ? (english ? 'Read' : '只读取证') :
          (english ? 'Requires approval' : '处置须审批')} · {item.server} / {item.binding}</p>)}
    </details>}{receipts.length===0 && <p>当前任务还没有现场工具回执。</p>}
    {failures.map(entry=>{
      const failure=JSON.parse(entry.payload);
      return <p key={entry.seq} data-testid={'aidc-evidence-error-'+entry.seq}>#{entry.seq} · {failure.scope} · {failure.method} · {
        failure.reason==='missing_required_argument' ? (english?'Missing argument ':'缺少参数 ')+failure.field :
        failure.reason==='mcp_transport_error' ?
          (english?'Site connection failed. No new observation.':'现场连接异常，未取得新观测') :
          (english?'Source returned an error':'现场工具返回错误，需重新取证')}</p>;
    })}
    {receipts.length>0&&<div className="case-filters"><button aria-pressed={!source} onClick={()=>setSource('')}>全部回执 · {receipts.length}</button>
      {[...new Set(receipts.map(e=>String(JSON.parse(e.payload).scope||'')))].filter(Boolean).map(k=><button key={k} aria-pressed={source===k} onClick={()=>setSource(k)}>{k}</button>)}</div>}
    <div className="receipt-grid">{receipts.filter(e=>!source||JSON.parse(e.payload).scope===source).map(entry=>{
      const r=JSON.parse(entry.payload);let value=r.result?.structuredContent||r.result?.content?.[0]?.text||r.result;
      if(typeof value==='string'){try{value=JSON.parse(value)}catch{}}
      const preview=typeof value==='object'&&value?Object.entries(value).filter(([,v])=>['string','boolean','number'].includes(typeof v)).slice(0,4):[];
      return <div className="receipt-card" key={entry.seq} id={'evidence-'+entry.seq} tabIndex={-1}><small>现场记录 #{entry.seq} · {entry.at.slice(11)} UTC</small><b>{r.scope||r.server}</b><code>{r.server} / {r.method}</code>{r.evidence_gap&&<p className="notice">证据存在缺口 · {r.evidence_gap}，不可作为恢复依据</p>}
        {preview.map(([k,v])=><p key={k}>{k} · {String(v).slice(0,140)}</p>)}{!preview.length&&<p>{typeof value==='string'?value.slice(0,180):'已保存工具返回'}</p>}
        <details><summary>原始返回</summary><small>{r.restricted_original?'授权共享字段':'来源'} · {r.binding}</small><pre>{JSON.stringify(r.result,null,2)}</pre>
        {r.restricted_original&&<button onClick={()=>download(entry.seq)}>下载受限原件</button>}</details>
        <button onClick={()=>ask('请根据本案第 '+entry.seq+' 条回执解释，已证实什么，还需要查什么？')}>追问这条证据</button></div>;
    })}</div>
  {actionAttachments.map(e=><div key={e.seq}><small>#{e.seq} · {e.kind} · {e.at} UTC</small>
    <button onClick={()=>download(e.seq)}>{english?'Download restricted action receipt':'下载受限处置回执'}</button></div>)}
  <output role="status">{notice}</output></section>;
}
