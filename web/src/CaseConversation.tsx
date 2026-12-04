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
  operator?:string|null;
  inspect:(assignment:Assignment)=>void;
  addClue?:(assignment:Assignment)=>void;
  openRecord:(seq:number)=>void;
  openEvidence:(seq:number)=>void;
  review:(id:string)=>void;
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

export function CaseConversation({entries, assignments, employeeName, origin, operator, inspect, addClue, openRecord, openEvidence, review, openReport}:Props) {
  const intake = entries.find(e=>e.kind==='intake.queued');
  const chief = intake && JSON.parse(intake.payload).agent;
  const plans=new Map(entries.filter(e=>e.kind==='action.proposed').map(e=>{
    const plan=JSON.parse(e.payload);return [plan.id,plan] as const;
  }));
  const approved=new Set(entries.filter(e=>['action.approved','action.rejected','action.expired','action.denied','action.failed'].includes(e.kind)).map(e=>JSON.parse(e.payload).id));
  const followups=new Map(entries.filter(e=>e.kind==='assignment_followup.queued').map(e=>[e.delivery,JSON.parse(e.payload)]));
  const answered=new Set(entries.filter(e=>e.kind==='attention.answered').map(e=>JSON.parse(e.payload).request));
  const closing=entries.find(e=>e.kind==='case.closed');
  const closed=Boolean(closing);
  return <>{entries.map(event=>{
    const data = JSON.parse(event.payload);
    let role:string, caption:string, text:string, kind:string;
    let assignment:Assignment|undefined;
    const plan=plans.get(data.id);
    const action=plan?.description||'现场动作';
    if(event.kind==='case.closed')return <div key={event.seq} className="conversation-outcome" data-event={event.kind} data-seq={event.seq} data-testid="case-conversation-outcome">
      <span>✓ {data.accepted_by}{data.mode==='diagnosis'?'确认诊断结案 · 无现场动作':'确认独立复验通过'}</span><button onClick={openReport}>打开验证报告</button></div>;
    switch (event.kind) {
      case 'action.proposed':
        role=data.by?employeeName(data.by):'现场处置';caption='提出方案';text=[action,plan?.decision?.benefit,plan?.decision?.cost,plan?.reassessment].filter(Boolean).join(' · ');kind='decision';break;
      case 'approval.requested':
        role=data.requester;caption='提请批准';text=action+' · 等待 '+data.reviewer;kind='decision';break;
      case 'action.approved':
        role=data.by;caption=data.via==='takeover'?'接管人批准':'批准';text=action;kind='decision';break;
      case 'action.rejected':
        role=data.by;caption='退回总控补查';text=action+' · '+data.reason;kind='decision';break;
      case 'action.expired':
        role='现场处置';caption='提案过期';text=action+' · 需重新核实现状';kind='decision';break;
      case 'case.replanned':
        role=data.actor;caption='调整调查目标';text=data.goal;kind='decision';break;
      case 'action.background_started':
        role='ADX 沙箱';caption='后台命令已启动';text=action+' · '+data.id;kind='decision';
        assignment=assignments.find(a=>a.id===data.assignment);break;
      case 'action.background_unconfirmed':
        role='ADX 沙箱';caption='需要按原编号核查';text=data.id;kind='decision';break;
      case 'command_result.queued':
        role='ADX 沙箱';caption='退出回执已排队送给原员工';text=data.source_event?.id||'';kind='decision';break;
      case 'ticket.bound':
        role='外部工单';caption='已绑定原委派';text=data.source+' / '+data.object;kind='decision';
        assignment=assignments.find(a=>a.id===data.assignment);break;
      case 'ticket.evidence':
        role='外部工单';caption='已留存线索，未派给员工';text=data.text;kind='decision';break;
      case 'action.checked':
        role=data.actor;caption='核查原动作';text=data.id;kind='decision';break;
      case 'action.executed':
        role='现场回执';caption=closing&&event.seq>closing.seq?'归档后补记回执':'已执行';text=action+(closing&&event.seq>closing.seq?' · 查看原归档':' · 待独立复验');kind='decision';break;
      case 'action.unknown':
      case 'action.denied':
      case 'action.failed':
        role='现场回执';caption=event.kind==='action.unknown'?'结果未知，核查原编号':event.kind==='action.denied'?'下发前已拦截':'执行失败';text=action;kind='decision';break;
      case 'action.auto_authorized':
        kind='decision'; role='站点策略'; caption='事前授权条件已核对'; text=data.scope; break;
      case 'site.takeover':
        role=data.actor;caption=data.enabled?'人工接管':'交还现场';text='';kind='decision';break;
      case 'observation.scheduled':
        role=data.owner;caption='安排复查';text=data.condition+' · '+new Date(data.deadline*1000).toLocaleString();kind='decision';break;
      case 'case.handoff_offered':
      case 'case.handed_off':
      case 'case.handoff_cancelled':
        role=data.actor||data.from;caption=event.kind==='case.handed_off'?'确认接班':event.kind==='case.handoff_offered'?'发起交班':'取消交班';text=[data.from+' → '+data.to,data.notes].filter(Boolean).join(' · ');kind='decision';break;
      case 'intake.queued':
        kind = 'request'; role = origin==='alert'?'监控告警':'任务发起人'; caption = '提交给 HyperAgent';
        const initial = JSON.parse(data.text);
        const summary = initial.alert_data?.annotations?.summary;
        text = typeof summary === 'string' && summary.trim() ? summary : initial.goal.split('\n')[0];
        if(origin==='alert')return <div className="conversation-turn turn-request" key={event.seq} data-event={event.kind} data-seq={event.seq}>
          <div className="turn-line"><Bell size={14} aria-hidden/><b>{role}</b><span>{caption}</span>
            <time title={event.at+' UTC'}>{event.at.slice(11,16)} UTC</time></div>
          <p className="plain-message">{text}</p>
          <details className="source-attachment"><summary>查看原始告警材料</summary><pre>{initial.goal}</pre></details>
        </div>;
        break;
      case 'alert.admitted':
        kind='decision';role='告警接单';caption=data.decision==='manual'?'值班员确认接单':'规则自动接单';
        text=data.reason+' · 规则版本 '+data.revision;break;
      case 'attention.requested': {
        const target=assignments.find(a=>a.id===data.assignment);
        return <div key={event.seq} id={'attention-'+event.seq} tabIndex={-1} className="conversation-turn turn-decision" data-event={event.kind}>
          <div className="turn-line"><Bell size={14}/><b>{employeeName(data.worker)}</b><span>{answered.has(event.seq)?'已收到答复':'需要值班员确认'}</span></div>
          <p className="plain-message">{data.question}</p>
          <small>{!answered.has(event.seq)&&(operator?'等待 '+operator+' · ':'待值班员认领 · ')}期限 {new Date(data.deadline*1000).toLocaleString()}</small>
          {data.receipt&&<button onClick={()=>openEvidence(data.receipt)}>查看依据 #{data.receipt}</button>}
          {target&&addClue&&!answered.has(event.seq)&&<button onClick={()=>addClue(target)}>回复这项待办</button>}
        </div>;
      }
      case 'assignment_followup.queued': {
        kind='request'; role=data.sender; caption=(data.source_event?.kind==='ticket.updated'
          ?data.source_event.source+' / '+data.source_event.object+' · ':'')+'补充给 '+employeeName(data.agent)+' 的原任务';
        const accepted=entries.some(e=>e.delivery===event.delivery&&e.kind==='host.accepted');
        if(!accepted) caption+=' · 已排队，将在原员工可继续时送达';
        text=data.text;assignment=assignments.find(a=>a.id===data.assignment);break;
      }
      case 'followup.queued':
        kind = 'request'; role = data.sender || (origin==='alert'?'告警补充':'任务补充'); caption = data.source_event?.kind==='alertmanager.resolved'?'告警已解除 · 仍需确认业务': '发给 HyperAgent';
        text = data.text;
        break;
      case 'delegation.queued':
        kind = 'dispatch'; role = 'HyperAgent'; caption = '派给 '+employeeName(data.agent);
        text = data.text;
        assignment = assignments.find(a=>a.id===event.delivery);
        break;
      case 'evidence.collected':
        return <div key={event.seq} className="turn-evidence" data-event={event.kind} data-seq={event.seq}>
          <b>现场回执 #{event.seq}</b><span>{data.scope} · {data.method}</span>
          <button className="turn-trace" onClick={()=>openEvidence(event.seq)}>查看证据 #{event.seq}</button>
        </div>;
      case 'host.denied':
        kind='decision'; role='权限检查'; caption='已拒绝工具调用'; text=(data.tools||[]).join('、'); break;
      case 'host.scope_changed':
        kind='decision'; role=employeeName(data.worker); caption='按最新授权继续'; text='暂停的调用已取消，系统自动重试本项调查。'; break;
      case 'host.accepted': {
        const followup=followups.get(event.delivery);
        if(!followup)return null;
        role=employeeName(followup.agent);caption='已受理原委派补充线索';text='';kind='decision';break;
      }
      case 'host.ended': {
        assignment = assignments.find(a=>a.id===event.delivery);
        const followup=followups.get(event.delivery);
        if(followup){
          const original=assignments.find(a=>a.id===followup.assignment);
          if(original)assignment={...original,request_id:data.request_id};
        }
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
      {kind==='decision'&&<div className="turn-links"><button className="turn-trace" onClick={()=>openRecord(event.seq)}>查看记录 #{event.seq}</button>
        {event.kind==='action.proposed'&&!closed&&!approved.has(data.id)&&<button onClick={()=>review(data.id)}>处理方案</button>}</div>}
      {trace&&kind==='dispatch'&&addClue&&<button onClick={()=>addClue(trace)}>补充线索</button>}
      {trace&&<button className="turn-trace" onClick={()=>inspect(trace)}>{kind==='reply'?'查看本次调查依据':'查看这次派工轨迹'}</button>}
    </div>;
  })}</>;
}
