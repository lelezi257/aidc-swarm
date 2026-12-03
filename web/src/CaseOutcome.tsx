import React from 'react';
import type {CaseSummary,Entry} from './Workspace';

export function CaseOutcome({task,entries,owner,openRecord,openReport}:{
  task?:CaseSummary;entries:Entry[];owner?:string;openRecord:(seq:number)=>void;openReport:()=>void;
}){
  const closing=entries.findLast(e=>e.kind==='case.closed');
  const closed=closing&&JSON.parse(closing.payload);
  const verified=!!closed?.receipt_seq;
  const report=entries.findLast(e=>e.kind==='host.ended'&&JSON.parse(e.payload).outcome==='completed'&&
    (JSON.parse(e.payload).replies||[]).some((text:string)=>text.trim()));
  const evidence=entries.filter(e=>e.kind==='evidence.collected').slice(-3);
  const status=verified?'已结案 · 独立复验通过':closing?'已结案 · 无现场动作':task?.unsettled?'等待核对原动作':
    task?.pending?'等待值班人审阅':task?.has_execution?'已取得执行回执 · 等待独立复验':'正在调查';
  const scope=task?.scope?.length?task.scope.join('、'):'待确认';
  return <section className="panel" aria-label="本案结论" data-testid="case-outcome">
    <h2>{status}</h2>
    <p><b>涉及对象</b> {scope}</p>
    {verified&&<button onClick={()=>openRecord(closed.receipt_seq)}>查看独立复验证据</button>}
    {closed?.reason&&<p><b>结案结论</b> {closed.reason}</p>}
    {report&&<details><summary>最近一次办理回报</summary><p className="plain-message">{JSON.parse(report.payload).replies.join('\n')}</p></details>}
    {!!evidence.length&&<details><summary>最近的现场证据</summary>{evidence.map(entry=>{
      const item=JSON.parse(entry.payload);
      return <button key={entry.seq} onClick={()=>openRecord(entry.seq)}>{item.binding} · #{entry.seq}</button>;
    })}</details>}
    {owner&&<small>值班负责人 · {owner}</small>}
    {closing&&<button onClick={openReport}>打开工单报告</button>}
  </section>;
}
