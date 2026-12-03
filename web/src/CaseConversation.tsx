import React from 'react';
import { ArrowDownRight, ArrowUpRight, Bell, MessageSquare, Workflow } from 'lucide-react';
import type { Assignment } from './Assignments';

export type CaseEvent = {seq:number; delivery:string; kind:string; at:string; payload:string};
type Props = {
  entries:CaseEvent[];
  assignments:Assignment[];
  employeeName:(id:string)=>string;
  origin?:string;
  inspect:(assignment:Assignment)=>void;
  openReport:()=>void;
};

function MessageText({text}:{text:string}) {
  const content = text.trim();
  const firstLine = content.split('\n')[0];
  if (content.length <= 100 && content.split('\n').length <= 3) return <p>{content}</p>;
  return <details className="message-text"><summary>{firstLine.slice(0,82)}{firstLine.length>82?'…':''}</summary>
    <p>{content}</p></details>;
}

export function CaseConversation({entries, assignments, employeeName, origin, inspect, openReport}:Props) {
  const intake = entries.find(e=>e.kind==='intake.queued');
  const chief = intake && JSON.parse(intake.payload).agent;
  const closed = entries.find(e=>e.kind==='case.closed');
  const result = closed && JSON.parse(closed.payload);
  return <>{entries.map(event=>{
    const data = JSON.parse(event.payload);
    let role:string, caption:string, text:string, kind:string;
    let assignment:Assignment|undefined;
    switch (event.kind) {
      case 'intake.queued':
        kind = 'request'; role = origin==='alert'?'监控告警':'任务发起人'; caption = '提交给 HyperAgent';
        text = JSON.parse(data.text).goal;
        break;
      case 'followup.queued':
        kind = 'request'; role = data.sender || (origin==='alert'?'告警补充':'任务补充'); caption = '发给 HyperAgent';
        text = data.text;
        break;
      case 'delegation.queued':
        kind = 'dispatch'; role = 'HyperAgent'; caption = '派给 '+employeeName(data.agent);
        text = data.text;
        assignment = assignments.find(a=>a.id===event.delivery);
        break;
      case 'host.ended': {
        const isChief = data.worker===chief;
        kind = isChief?'chief':'reply'; role = isChief?'HyperAgent':employeeName(data.worker);
        caption = isChief?'回复':data.outcome==='completed'?'回报给总控':'执行反馈';
        text = (data.replies || []).join('\n').trim() || (data.outcome==='failed'?'本轮执行失败，未返回报告。':'');
        if (!text) return null;
        break;
      }
      default: return null;
    }
    const Icon = kind==='dispatch'?ArrowUpRight:kind==='reply'?ArrowDownRight:kind==='chief'?Workflow:
      origin==='alert'&&event.kind==='intake.queued'?Bell:MessageSquare;
    const trace = assignment;
    return <div className={'conversation-turn turn-'+kind} key={event.seq} data-event={event.kind} data-seq={event.seq}>
      <div className="turn-line"><Icon size={14} aria-hidden/><b>{role}</b><span>{caption}</span>
        <time title={event.at+' UTC'}>{event.at.slice(11,16)} UTC</time></div>
      <MessageText text={text}/>
      {trace&&<button className="turn-trace" onClick={()=>inspect(trace)}>查看这次派工轨迹</button>}
    </div>;
  })}
  {result&&<div className="conversation-outcome" data-testid="case-conversation-outcome"><b>工单结果 · 独立复验通过</b>
    <p>{result.scope} · {result.accepted_by || '值班员'} 确认结案</p>
    <button onClick={openReport}>打开验证报告</button></div>}</>;
}
