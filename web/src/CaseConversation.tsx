import React from 'react';
import Markdown, {type Components} from 'react-markdown';
import remarkGfm from 'remark-gfm';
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

const markdownPlugins = [remarkGfm];
// Add column titles to wide tables so narrow chat panes can present each row as a record.
type TablePart = React.ReactElement<{children?:React.ReactNode; 'data-label'?:string}>;
function tableParts(children:React.ReactNode):TablePart[] {
  return React.Children.toArray(children).filter((child):child is TablePart=>React.isValidElement(child));
}
function cellLabel(node:React.ReactNode):string {
  return React.Children.toArray(node).map(child=>React.isValidElement<{children?:React.ReactNode}>(child)
    ? cellLabel(child.props.children) : String(child)).join('');
}
const ChatTable:Components['table'] = ({children})=>{
  const parts=tableParts(children);
  const head=parts.find(part=>part.type==='thead');
  const titles=tableParts(tableParts(head?.props.children)[0]?.props.children).map(cell=>cellLabel(cell.props.children));
  if(titles.length<4) return <table>{children}</table>;
  return <table className="wide-chat-table">{parts.map(part=>part.type!=='tbody'?part:
    React.cloneElement(part,{},tableParts(part.props.children).map(row=>React.cloneElement(row,{},
      tableParts(row.props.children).map((cell,index)=>React.cloneElement(cell,{'data-label':titles[index]},<span>{cell.props.children}</span>))))))}</table>;
};
const messageComponents:Components = {
  table: ChatTable,
  img: ({alt}: {alt?:string}) => <span>{alt}</span>,
  a: ({href,children}: React.ComponentProps<'a'>) =>
    <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
};

const AgentMessage = React.memo(function AgentMessage({text}:{text:string}) {
  return <div className="agent-message"><Markdown remarkPlugins={markdownPlugins}
    components={messageComponents} skipHtml>{text}</Markdown></div>;
});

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
      {kind==='chief'||kind==='reply' ? <AgentMessage text={text}/> :
        !data.sender && event.kind==='followup.queued' && text.startsWith('Alertmanager 原始告警材料') ?
          <details className="source-attachment"><summary>查看原始告警材料</summary><pre>{text}</pre></details> :
          <p className="plain-message">{text}</p>}
      {trace&&<button className="turn-trace" onClick={()=>inspect(trace)}>查看这次派工轨迹</button>}
    </div>;
  })}
  {result&&<div className="conversation-outcome" data-testid="case-conversation-outcome"><span title={[result.scope,result.accepted_by].filter(Boolean).join(' · ')}>✓ 已结案 · 独立复验通过</span>
    <button onClick={openReport}>打开验证报告</button></div>}</>;
}
