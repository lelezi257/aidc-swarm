import React,{useEffect,useState} from 'react';
import {ArrowUpRight, Bell, Plus, Settings2, Workflow} from 'lucide-react';
import {CaseSummary,caseTitle,Page,Stats,Status,TeamPreview} from './Workspace';
import type {Worker} from './WorkerRole';
type Ready={model:string;chief:boolean;workers:number;connectors:number;channel_bindings:number};
type Notice={id:string;case_id:string;phase:string;state:string;deadline:number};
const deliveryState:Record<string,string>={queued:'等待投递',inbox_only:'已入站内收件箱',awaiting_wecom:'等待企业微信网关',sending:'正在投递',submitted:'接收端已受理',failed:'投递失败',unknown:'投递结果待核查',cancelled:'外发已取消'};
type Props={api:(path:string)=>Promise<any>;select:(id:string)=>void;manage:boolean;navigate:(page:Page)=>void;
  cases:CaseSummary[];team:Worker[];tasks:boolean;inbox:Notice[];canEdit:boolean;member:string};
const attention=(c:CaseSummary)=>!c.closed&&Boolean((c.unstaffed&&!c.owner)||c.unsettled||c.pending||c.handoff||c.waiting||c.review_due);
export function nextAction(c:CaseSummary){
  if(c.closed)return '查看归档与独立复验';
  if(c.unsettled)return '核对原动作回执，禁止重发';
  if(c.unstaffed&&!c.owner)return c.duty_recipient?'无匹配班次，待兜底成员认领':'无匹配班次，请安排人员认领';
  if(c.handoff)return '等待接班人确认';
  if(c.review_due)return '观察到期，复查现场';
  if(c.pending)return '请有批准资格的成员审阅方案';
  if(c.waiting)return '员工等待补充或确认';
  if(c.has_execution)return '核对独立业务复验';
  return c.active?'等待员工调查回报':c.owner?'查看回报并决定下一步':'认领并核实影响';
}
export function Overview({api,select,manage,navigate,cases,team,tasks,inbox,canEdit,member}:Props){
  const [readiness,setReady]=useState<Ready>(),[filter,setFilter]=useState('全部'),[search,setSearch]=useState(''),[error,setError]=useState('');
  useEffect(()=>{let live=true;if(manage)api('site/readiness').then(x=>live&&setReady(x)).catch(e=>live&&setError(String(e)));return()=>{live=false}},[manage]);
  const [domains,setDomains]=useState<{name:string;url?:string;local?:boolean}[]>([]);
  useEffect(()=>{let active=true;api('site/domains').then(v=>active&&setDomains(v)).catch(e=>active&&setError(String(e)));return()=>{active=false}},[]);
  const open=cases.filter(c=>!c.closed);
  const priority=(c:CaseSummary)=> !c.closed&&(me&&(c.handoff_to===me||c.pending&&c.reviewer===me))?3:!c.closed&&attention(c)?2:!c.closed?1:0;
  const me=member;
  const sorted=[...cases].sort((a,b)=>Number(priority(b))-Number(priority(a))||Number(b.mine)-Number(a.mine));
  const first=sorted.find(c=>!c.closed);
  const visible=sorted.filter(c=>(filter==='全部'||filter==='我负责'&&c.mine||filter==='待人工处理'&&attention(c)||filter==='未结案'&&!c.closed||filter==='已结案'&&c.closed)
    &&[c.id,c.goal,c.owner,...c.scope].join(' ').toLowerCase().includes(search.toLowerCase().trim()));
  const stamp=(c:CaseSummary)=>Math.max(0,Math.floor((Date.now()-Date.parse(c.opened?.replace(' ','T')+'Z'))/60000));
  const setup=<div className="setup-links">{[['models','连接模型',readiness?.model==='missing'?'待配置凭据':'检查模型连接'],['team','发布员工',readyCount()],['site','接入现场',String(readiness?.connectors??0)+' 个 MCP 服务']].map(([k,title,desc])=><button key={k} onClick={()=>navigate(k as Page)}><b>{title}</b><small>{desc}</small></button>)}</div>;
  function readyCount(){return (readiness?.chief?'总控已启用':'总控待启用')+' · '+(readiness?.workers??0)+' 位专项员工';}
  function rows(items:CaseSummary[]){return items.map(c=><button className="case-row" key={c.id} onClick={()=>select(c.id)} title={c.goal}>
    <span className="case-meta"><code>{c.id.slice(0,12)}</code><Status c={c}/></span><strong>{caseTitle(c.goal)}</strong>
    <small>涉及对象 · {c.scope.join('、')||'待核实'}　工单已开 · {Number.isFinite(stamp(c))?stamp(c)+' 分钟':'待核实'}</small>
    <small>等谁 · {c.handoff_to||c.reviewer||c.owner||c.duty_recipient||'待认领'}　下一步 · {nextAction(c)}</small>{!c.closed&&c.inaction&&<small>继续等待 · {c.inaction}</small>}</button>)}
  return <article className="board"><div className="page-head"><div><h1>{tasks?'运维任务':'全厂运行态势'}</h1><p>{tasks?'按工单追踪调查、处置和交班':'当班任务与待决策事件'}</p></div>
    {canEdit&&<button className="primary" onClick={()=>navigate('new')}><Plus/>发起任务</button>}</div>
    {readiness&&readiness.model==='missing'&&<div className="notice"><Settings2/><b>站点待配置</b> HyperAgent 缺少可用模型。<button className="quiet" onClick={()=>navigate('models')}>查看准备情况 ›</button></div>}
    <Stats values={[[ '待人工处理',cases.filter(attention).length ],['未结案',open.length],['已结案',cases.length-open.length]]}/>
    {inbox.length>0&&<section className="panel"><h2><Bell/>我的值班通知</h2>{inbox.slice(0,8).map(n=><button key={n.id} onClick={()=>select(n.case_id)}>{n.phase==='escalated'?'超时升级':n.phase==='fallback'?'无人排班 · 兜底通知':'主班通知'} · {n.case_id.slice(0,12)}<small>{deliveryState[n.state]||n.state} · 升级期限 {new Date(n.deadline*1000).toLocaleString()}</small></button>)}</section>}
    {!tasks&&<div className="board-grid"><section className="panel spotlight"><div className="panel-heading"><b>继续跟进</b><code>{first?.id.slice(0,12)}</code></div>
      <h2>{first?nextAction(first):'启用本站的第一项运维任务'}</h2><p>{first?caseTitle(first.goal):'由总控接单，专项员工按本站授权调查。'}</p>
      {first?<><Status c={first}/> <button className="primary" onClick={()=>select(first.id)}>打开调查现场 <ArrowUpRight/></button></>:manage?setup:<small>当前没有你可查看的工单。</small>}</section>
      <section className="panel"><div className="panel-heading"><h2>事件队列</h2><button className="quiet" onClick={()=>navigate('tasks')}>全部任务 ↗</button></div>{rows(sorted.slice(0,4))}{!sorted.length&&<p className="muted">尚未收到告警或人工委托。</p>}</section>
      <TeamPreview team={team} manage={manage} go={()=>navigate('team')}/>{domains.length>0&&<section className="panel"><h2>全厂业务域</h2>{domains.map(d=>d.local?<button key={d.name} className="domain" onClick={()=>navigate('tasks')}><Workflow/>{d.name}</button>:<a key={d.name} className="domain" href={d.url} target="_blank" rel="noreferrer">{d.name} ↗</a>)}</section>}</div>}
    {tasks&&<section className="panel"><div className="case-filters">{['全部','我负责','待人工处理','未结案','已结案'].map(f=><button key={f} aria-pressed={filter===f} onClick={()=>setFilter(f)}>{f}</button>)}</div>
      <input type="search" aria-label="查找工单" placeholder="搜索案号、现象、对象或负责人" value={search} onChange={e=>setSearch(e.target.value)}/>{rows(visible)}{!visible.length&&<p className="muted">没有匹配的工单。</p>}</section>}
    <output>{error}</output></article>;
}
