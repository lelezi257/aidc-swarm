import React,{useEffect,useState} from 'react';
import {ArrowUpRight, Bell, Plus, Settings2, Workflow} from 'lucide-react';
import {CaseSummary,caseTitle,Page,Stats,Status,TeamPreview} from './Workspace';
import {WorkspaceInventory} from './WorkspaceInventory';
import type {Worker} from './WorkerRole';
import {caseNextStep, type NextStep} from './CaseNextStep';
type Ready={model:string;chief:boolean;workers:number;connectors:number;channel_bindings:number};
type Admission={id:string;title:string;source:string;mode:string;revision:number;reason:string;case_id?:string;resolved:boolean};
type Notice={id:string;case_id:string;phase:string;state:string;deadline:number};
const deliveryState:Record<string,string>={queued:'等待投递',inbox_only:'已入站内收件箱',awaiting_wecom:'等待企业微信网关',sending:'正在投递',submitted:'接收端已受理',failed:'投递失败',unknown:'投递结果待核查',cancelled:'外发已取消'};
type Props={api:(path:string, body?:unknown)=>Promise<any>;select:(id:string, step?:NextStep)=>void;manage:boolean;navigate:(page:Page)=>void;
  cases:CaseSummary[];team:Worker[];tasks:boolean;inbox:Notice[];canEdit:boolean;member:string};
const attention=(c:CaseSummary)=>!c.closed&&Boolean((c.unstaffed&&!c.owner)||c.unsettled||c.proposals?.length||c.handoff||c.waiting||c.review_due||c.takeover||c.verification_seq||c.interrupted_seq||c.expired_action||c.notification_problem||c.verification_overdue||c.verification?.state==='failed');
const awaiting=(c:CaseSummary)=>c.next_owner===undefined?(c.handoff_to||c.reviewer||c.owner||c.duty_recipient||'待认领'):(c.next_owner||'待分配有权限的值班员');
export function Overview({api,select,manage,navigate,cases,team,tasks,inbox,canEdit,member}:Props){
  const [readiness,setReady]=useState<Ready>(),[filter,setFilter]=useState('全部'),[search,setSearch]=useState(''),[error,setError]=useState('');
  useEffect(()=>{let live=true;if(manage)api('site/readiness').then(x=>live&&setReady(x)).catch(e=>live&&setError(String(e)));return()=>{live=false}},[manage]);
  const [domains,setDomains]=useState<{name:string;url?:string;local?:boolean}[]>([]);
  useEffect(()=>{let active=true;api('site/domains').then(v=>active&&setDomains(v)).catch(e=>active&&setError(String(e)));return()=>{active=false}},[]);
  const open=cases.filter(c=>!c.closed);
  const next = (c:CaseSummary) => caseNextStep(c,member);
  const priority = (c:CaseSummary) => next(c).mine ? 3 : attention(c) ? 2 : c.closed ? 0 : 1;
  const sorted=[...cases].sort((a,b)=>priority(b)-priority(a)||Number(b.mine)-Number(a.mine));
  const mine = sorted.filter(c=>!c.closed && next(c).mine);
  const first=sorted.find(c=>!c.closed);
  const visible=sorted.filter(c=>(filter==='全部'||filter==='我负责'&&c.mine||filter==='待人工处理'&&attention(c)||filter==='未结案'&&!c.closed||filter==='已结案'&&c.closed)
    &&[c.id,c.goal,c.owner,...c.scope].join(' ').toLowerCase().includes(search.toLowerCase().trim()));
  const stamp=(c:CaseSummary)=>Math.max(0,Math.floor((Date.now()-Date.parse(c.opened?.replace(' ','T')+'Z'))/60000));
  const setup=<div className="setup-links"><button className="primary" onClick={()=>navigate('initialization')}>
    <b>站点初始化</b><small>编辑默认模板 · 保存并启用</small></button></div>;
  function rows(items:CaseSummary[]){return items.map(c=><button className="case-row" key={c.id} onClick={()=>select(c.id)} title={c.goal}>
    <span className="case-meta"><code>{c.id.slice(0,12)}</code><Status c={c}/></span><strong>{caseTitle(c.goal)}</strong>
    <small>涉及对象 · {c.scope.join('、')||'待核实'}　工单已开 · {Number.isFinite(stamp(c))?stamp(c)+' 分钟':'待核实'}</small>
    {!c.closed&&<small>当前处理方 · {awaiting(c)}　下一步 · {next(c).title}</small>}{!c.closed&&c.inaction&&<small>继续等待 · {c.inaction}</small>}</button>)}
  return <article className="board"><div className="page-head"><div><h1>{tasks?'运维任务':'值班首页'}</h1><p>{tasks?'按工单追踪调查、处置和交班':'当班任务与待决策事件'}</p></div>
    {canEdit&&<button className="primary" onClick={()=>navigate('new')}><Plus/>发起任务</button>}</div>
    {readiness&&readiness.model==='missing'&&<div className="notice"><Settings2/><b>站点待配置</b> HyperAgent 缺少可用模型。<button className="quiet" onClick={()=>navigate('initialization')}>打开初始化 ›</button></div>}
    {canEdit&&<AlertObservations api={api} select={select}/>}
    <Stats values={[[ tasks?'待人工处理':'等我处理',tasks?cases.filter(attention).length:mine.length ],['未结案',open.length],['已结案',cases.length-open.length]]}/>
    {inbox.length>0&&<section className="panel"><h2><Bell/>我的值班通知</h2>{inbox.slice(0,8).map(n=><button key={n.id} onClick={()=>select(n.case_id)}>{n.phase.startsWith('question-escalated-')?'待办超时升级':n.phase.startsWith('question-')?'员工等待答复':n.phase==='escalated'?'超时升级':n.phase==='fallback'?'无人排班 · 兜底通知':'主班通知'} · {n.case_id.slice(0,12)}<small>{deliveryState[n.state]||n.state}{n.deadline?' · 升级期限 '+new Date(n.deadline*1000).toLocaleString():''}</small></button>)}</section>}
    {!tasks&&<><section className="panel duty-focus"><div className="panel-heading">
      <h2>{mine.length?'等我处理':'下一步推荐'}</h2></div>
      {(mine.length?mine.slice(0,5):first?[first]:[]).map(c=>{
        const step=next(c);
        return <div key={c.id} className="duty-focus-row">
          <div><small>{c.id.slice(0,12)} · {c.scope.join('、')||'范围待核实'}</small><strong>{caseTitle(c.goal)}</strong><small>{step.detail}</small></div>
          <div><Status c={c}/><small>当前处理方 · {awaiting(c)}{step.deadline&&' · 截止 '+new Date(step.deadline*1000).toLocaleTimeString()}</small></div>
          <button className="primary" onClick={()=>select(c.id,step)} data-testid="aidc-duty-open">{step.title}<ArrowUpRight/></button>
        </div>;
      })}
      {!first&&(manage&&readiness&&(readiness.model==='missing'||!readiness.chief||!readiness.connectors)
        ?setup:<p>{cases.length?'当前没有待跟进的工单。':'当前没有你可查看的工单。'}</p>)}</section>
      <div className="board-grid">
      <section className="panel"><div className="panel-heading"><h2>事件队列</h2><button className="quiet" onClick={()=>navigate('tasks')}>全部任务 ↗</button></div>{rows(sorted.slice(0,4))}{!sorted.length&&<p className="muted">暂无已建立的工单。</p>}</section>
      <WorkspaceInventory api={api} manage={manage} configure={()=>navigate('site')} compact/><TeamPreview team={team} manage={manage} go={()=>navigate('team')}/>{domains.length>0&&<section className="panel"><h2>全厂业务域</h2>{domains.map(d=>d.local?<button key={d.name} className="domain" onClick={()=>navigate('tasks')}><Workflow/>{d.name}</button>:<a key={d.name} className="domain" href={d.url} target="_blank" rel="noreferrer">{d.name} ↗</a>)}</section>}</div></>}
    {tasks&&<section className="panel"><div className="case-filters">{['全部','我负责','待人工处理','未结案','已结案'].map(f=><button key={f} aria-pressed={filter===f} onClick={()=>setFilter(f)}>{f}</button>)}</div>
      <input type="search" aria-label="查找工单" placeholder="搜索案号、现象、对象或负责人" value={search} onChange={e=>setSearch(e.target.value)}/>{rows(visible)}{!visible.length&&<p className="muted">没有匹配的工单。</p>}</section>}
    <output>{error}</output></article>;
}

function AlertObservations({api,select}:{api:Props['api'];select:Props['select']}) {
  const [records,setRecords]=useState<Admission[]>([]);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState<string>();
  useEffect(()=>{
    let stopped=false;
    let timer:number;
    const read=async()=>{
      try { const data=await api('site/alert-admissions'); if(!stopped) {setRecords(data);setError('');} }
      catch { if(!stopped) setError('暂时无法读取告警观察记录。'); }
      if(!stopped) timer=window.setTimeout(read,3500);
    };
    void read();
    return()=>{stopped=true;window.clearTimeout(timer);};
  },[]);
  if(!records.length&&!error)return null;
  return <section className="panel" aria-label="告警接单记录"><details open={records.some(row=>!row.case_id&&!row.resolved)}>
    <summary>告警接单记录 · {records.filter(row=>!row.case_id&&!row.resolved).length} 条待判断</summary>
    {error&&<p role="status">{error}</p>}
    {records.map(row=><div className="duty-focus-row" key={row.id}><div><strong>{row.title}</strong>
      <small>{row.source} · 规则版本 {row.revision} · {row.reason}</small></div>
      <small>{row.resolved?'告警已解除':row.case_id?'已接单':row.mode==='observe'?'观察中':'未匹配规则'}</small>
      {row.case_id?<button onClick={()=>select(row.case_id!)}>查看工单</button>:!row.resolved&&<button disabled={Boolean(busy)}
        onClick={async()=>{
          setBusy(row.id);setError('');
          try { const result=await api('site/alert-admissions/'+row.id+'/promote',{}); select(result.id); }
          catch(e){setError(e instanceof Error?e.message:String(e));}
          finally{setBusy(undefined);}
        }}>交给 HyperAgent</button>}</div>)}
  </details></section>;
}
