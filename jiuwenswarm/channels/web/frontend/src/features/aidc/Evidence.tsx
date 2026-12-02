import React from 'react';

type Entry = {seq:number; kind:string; at:string; payload:string};

export function Evidence({entries,ask}:{entries:Entry[];ask:(question:string)=>void}) {
  const receipts=entries.filter(entry=>entry.kind==='evidence.collected');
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
        <pre>{JSON.stringify(receipt.result,null,2)}</pre><button onClick={()=>ask('请根据本案第 '+entry.seq+' 条回执解释，已证实什么，还需要查什么？')}>向 HyperAgent 追问这条证据</button>
      </details>;
    })}
  </section>;
}
