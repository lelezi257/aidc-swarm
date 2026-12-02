import React, {useState} from 'react';

type Entry = {seq:number; kind:string; at:string; payload:string};

export function Evidence({entries,ask,token,caseId}:{token:string;caseId:string;entries:Entry[];ask:(question:string)=>void}) {
  const [notice,setNotice]=useState('');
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
        (english?'Source returned an error':'现场工具返回错误')}</p>;
    })}
    {receipts.map(entry=>{
      const receipt=JSON.parse(entry.payload);
      return <details key={entry.seq}><summary>#{entry.seq} · {receipt.scope || receipt.server} · {receipt.method}</summary>
        <small>{entry.at} UTC · {receipt.server} / {receipt.binding}</small>
        {receipt.restricted_original&&<small>{english?'Authorized summary fields':'此处显示来源允许共享的字段'}</small>}
        <pre>{JSON.stringify(receipt.result,null,2)}</pre>
        {receipt.restricted_original&&<button onClick={()=>download(entry.seq)}>{english?'Download restricted original':'下载受限原件'}</button>}
        <button onClick={()=>ask('请根据本案第 '+entry.seq+' 条回执解释，已证实什么，还需要查什么？')}>向 HyperAgent 追问这条证据</button>
      </details>;
    })}
  {actionAttachments.map(e=><div key={e.seq}><small>#{e.seq} · {e.kind} · {e.at} UTC</small>
    <button onClick={()=>download(e.seq)}>{english?'Download restricted action receipt':'下载受限处置回执'}</button></div>)}
  <output role="status">{notice}</output></section>;
}
