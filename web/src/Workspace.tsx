import {SessionSidebar} from '../upstream/components/SessionSidebar';
import React from 'react';
import {Activity, BookOpen, Bot, Cable, CheckCircle2, Cpu, Fingerprint, Inbox, Layers, LayoutDashboard,
  ListChecks, LogOut, Menu, MessageSquare, Network, Plus, Settings, Shield, Workflow} from 'lucide-react';
import type {Worker} from './WorkerRole';

export type CaseSummary = {id:string; goal:string; opened:string; unstaffed?:boolean;duty_recipient?:string;review_due?:boolean;inaction?:string;reviewer?:string;handoff_to?:string; updated:string; origin:string; pending:number; waiting:boolean;
  scope:string[]; evidence_count:number; active:number; handoff:boolean; unsettled:number; closed:boolean;
  has_execution:boolean; mine:boolean; owner:string|null; editable?:boolean; can_approve?:boolean; can_accept_handoff?:boolean;
  unknown_action?:string; background_action?:string; takeover?:boolean; verification_seq?:number; review_deadline?:number;
  expired_action?:string; interrupted_seq?:number; next_owner?:string|null;
  attention?:{seq:number;assignment:string;question:string;deadline:number};
  notification_problem?:boolean; verification_overdue?:boolean;
  verification?:{state:'pending'|'passed'|'failed';seq?:number;message?:string};
  proposals?:{id:string; deadline:number; command:boolean; requester:string; reviewer?:string}[]};
export type Entry = {seq:number;delivery:string;kind:string;at:string;payload:string};
export type Page = 'home'|'tasks'|'scene'|'new'|'team'|'models'|'library'|'site'|'channels'|'initialization';

const groups = [
  {label:'中控', items:[{page:'home',label:'全厂总览',icon:LayoutDashboard}]},
  {label:'域智能体 · 运维自愈',items:[{page:'tasks',label:'运维任务',icon:ListChecks},{page:'scene',label:'现场资源',icon:Layers}]},
  {label:'团队与经验',items:[{page:'team',label:'Agent 团队',icon:Network},{page:'library',label:'Skill 与知识',icon:BookOpen}]},
  {label:'配置与接入',items:[{page:'models',label:'模型与凭据',icon:Cpu},{page:'site',label:'站点接入',icon:Cable}]},
] as const;
export function readRoute(){
  const hash=location.hash.slice(1);
  if(/^case\/OPS-[a-f0-9]{32}$/.test(hash)) return {page:'scene' as Page,id:hash.slice(5)};
  const asset=hash.match(/^library\/((?:skill|memory):[a-z][a-z0-9-]{0,47})$/);
  if(asset)return {page:'library' as Page,id:'',asset:asset[1]};
  const pages=groups.flatMap(g=>g.items.map(i=>String(i.page)));
  return {page:(hash==='new'||hash==='channels'||hash==='initialization'||pages.includes(hash)?hash:'home') as Page,id:''};
}
export function Brand(){return <span className="brand"><span className="brand-mark" aria-hidden="true">∧</span>AIDC Swarm</span>}
export function Topbar({user,tenant,role,page,ask,takeover,toggle}:{user:string;tenant:string;role:string;page:Page;
  ask:()=>void;takeover?:()=>void;toggle:()=>void}){
  const label=groups.flatMap(g=>g.items.map(i=>({page:i.page,label:i.label}))).find(i=>i.page===page)?.label || (page==='initialization'?'站点初始化':'发起任务');
  return <header className="topbar"><button data-testid="aidc-menu" className="mobile-menu" onClick={toggle} aria-label="导航"><Menu size={18}/></button>
    <Brand/><span className="tenant"><i/>{tenant}</span><span className="crumb">{label}</span>
    <div className="top-actions">{takeover&&<button onClick={takeover} data-testid="aidc-top-duty" aria-label="人工接管" title="人工接管"><Shield/><span>人工接管</span></button>}
    <button className="primary" data-testid="aidc-top-chat" onClick={ask} aria-label="问 HyperAgent" title="问 HyperAgent"><MessageSquare/><span>问 HyperAgent</span></button>
    <span className="identity"><Fingerprint/>{user} · {role==='admin'?'管理员':role==='edit'?'协作成员':'只读成员'}</span></div></header>;
}
export function Navigation({page,go,open}:{page:Page;go:(p:Page)=>void;open:boolean}){
  const items=groups.flatMap(group=>group.items.filter(item=>item.page!=='site').map(item=>({
    key:item.page, label:item.page==='models'?'设置':item.label, icon:<item.icon size={18} aria-hidden/>
  })));
  return <SessionSidebar activeNav={page==='new'?'tasks':page==='site'||page==='channels'||page==='initialization'?'models':page}
    onNavigate={key=>go(key as Page)} onNewSession={()=>go('new')} open={open} applicationPlugins={items}
    logo={<span className="brand-mark">∧</span>} footer={<button className="icon-rail-nav-item"
    onClick={()=>location.reload()} data-testid="aidc-sign-out"><LogOut size={17}/>退出</button>}/>;

}
export function status(c:CaseSummary){
  if(c.closed)return '已结案'; if(c.background_action)return '沙箱后台运行'; if(c.unknown_action)return '待核查现场'; if(c.unsettled)return '动作在途';
  if(c.handoff)return '待接班'; if(c.takeover)return '人工接管';
  if(c.interrupted_seq&&!c.active)return '调查中断'; if(c.verification?.state==='failed')return '复验未通过';
  if(c.expired_action&&!c.proposals?.length)return '提案已过期';
  if(!c.owner&&c.origin==='alert')return '待认领';
  if(c.proposals?.length)return '待审批'; if(c.waiting)return '待确认'; if(c.verification_seq)return '复验待核对'; if(c.has_execution)return '待复验';
  return c.active?'调查中':'待跟进';
}
export function Status({c}:{c:CaseSummary}){
  const tone=c.closed?'green':c.handoff||c.unsettled||c.proposals?.length||c.waiting||c.takeover?'amber':'blue';
  return <span className={'status '+tone}><i/>{status(c)}</span>;
}
export function caseTitle(goal:string){
  const first=goal.replace(/^监控告警\s*[：:·]\s*/,'').split(/。|\n/)[0].trim();
  return first.replace(/\b([a-z]+-sandbox-)([a-f0-9]{8})-[a-f0-9-]{27,}\b/g,'$1$2…') || goal;
}
export function CaseQueue({rows,id,select,create}:{rows:CaseSummary[];id:string;select:(id:string)=>void;create:()=>void}){
  return <nav className="case-queue panel" aria-label="事件队列"><div className="panel-heading"><b>事件</b><small>{rows.length}</small></div>
    <div className="queue-items">{rows.map(c=><button key={c.id} onClick={()=>select(c.id)} aria-current={c.id===id} className="queue-item"
      data-testid="aidc-event-item" data-variant={c.id} title={c.goal}><small>{c.id.slice(0,12)}</small><strong>{caseTitle(c.goal)}</strong><Status c={c}/></button>)}
    {!rows.length&&<p className="muted">当前没有可见工单。</p>}</div><button className="quiet" onClick={create}><Plus/>发起任务</button></nav>;
}
export function TeamPreview({team,manage,go}:{team:Worker[];manage:boolean;go:()=>void}){
  const available=team.filter(w=>w.enabled&&w.version).sort((a,b)=>Number(b.chief)-Number(a.chief));
  return <section className="panel"><div className="panel-heading"><h2>当前可派团队</h2><button className="quiet" onClick={go}>全部 {available.length} 位 ›</button></div>
    {available.slice(0,4).map(w=><button className="team-row" key={w.id} onClick={go}><span className="icon-tile">{w.chief?<Workflow/>:<Bot/>}</span><b>{w.name}</b><small>{w.chief?'总控':'专项'} ›</small></button>)}
    {!available.length&&<div className="empty-inline"><Network/><p>本站还没有已发布的员工。</p>{manage&&<button onClick={go}>配置 Agent 团队</button>}</div>}</section>;
}
export function Stats({values}:{values:[string,number,string?][]}){
  const icons=[Inbox,Activity,CheckCircle2,Settings];
  return <div className="metrics">{values.map(([title,value,caption],i)=>{const Icon=icons[i%icons.length];return <div key={title}><small>{title}<Icon/></small>
    <b>{String(value).padStart(2,'0')}</b>{caption&&<small>{caption}</small>}</div>})}</div>;
}
