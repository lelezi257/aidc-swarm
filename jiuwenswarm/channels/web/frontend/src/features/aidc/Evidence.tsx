import React from 'react';

type Entry = {seq:number; kind:string; at:string; payload:string};

export function Evidence({entries,ask}:{entries:Entry[];ask:(question:string)=>void}) {
  const receipts=entries.filter(entry=>entry.kind==='evidence.collected');
  return <section><h2>现场证据</h2>{receipts.length===0 && <p>当前任务还没有现场工具回执。</p>}
    {receipts.map(entry=>{
      const receipt=JSON.parse(entry.payload);
      return <details key={entry.seq}><summary>#{entry.seq} · {receipt.scope || receipt.server} · {receipt.method}</summary>
        <small>{entry.at} UTC · {receipt.server} / {receipt.binding}</small>
        <pre>{JSON.stringify(receipt.result,null,2)}</pre><button onClick={()=>ask('请根据本案第 '+entry.seq+' 条回执解释，已证实什么，还需要查什么？')}>向 HyperAgent 追问这条证据</button>
      </details>;
    })}
  </section>;
}
