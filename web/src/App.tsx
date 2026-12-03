import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './console.css';
import {BookOpen,MessageSquare,Workflow,ArrowUp} from 'lucide-react';
import {Brand,Topbar,Navigation,CaseQueue,CaseSummary,Page,Stats,readRoute,caseTitle,Status} from './Workspace';
import { ExperienceTrace } from './ExperienceTrace';
import { Assignment, Assignments } from './Assignments';
import { Overview } from './Overview';
import { Site } from './Site';
import { Library } from './Library';
import { ProductSettings } from './ProductSettings';
import { CaseDuty, CaseRights } from './CaseDuty';
import { Evidence } from './Evidence';
import { SceneActions } from './SceneActions';

type Task = { id: string; goal: string; origin: string };
import {CaseReport,ReportFiles} from "./CaseReport";
import {ReportLessons} from "./ReportLessons";
import {ResourceIndex,Observations} from './Resources';
import { Related } from './Related';
import { WorkerRole, Worker } from './WorkerRole';
type Entry = { seq: number; delivery: string; kind: string; at: string; payload: string };
const labels: Record<string, string> = {
  'approval.requested':'已提请审批','observation.scheduled':'已安排复查','observation.due':'观察到期',
  'action.unknown':'结果未知，不得重发','action.approved':'已批准，正在核查回执','action.denied':'下发已拦截',
  'duty.paged':'已通知主班','duty.unstaffed':'当前告警没有匹配班次','duty.escalated':'超时已升级','duty.transport':'通知投递记录',
  'case.handoff_offered':'已发起交班，等待接班人确认','case.handoff_cancelled':'本次交班已取消',
  'channel.accepted':'私聊问题已入案','channel.dispatching':'渠道已领取回信，等待结果',
  'channel.submitted_unverified':'适配器已返回，收件人尚未确认','channel.confirmed':'原私聊收件人已确认收到',
  'channel.unknown':'发送结果待核查','channel.cancelled':'渠道授权已撤销，回信已停止',
  'channel.agent_failed':'总控未完成，本次回信已停止','channel.route_unavailable':'原会话回信凭据无法读取',
  'case.closed':'独立复验通过，工单已结案', 'site.matched':'告警现场范围已核对', 'intake.queued': 'HyperAgent 收到任务', 'delegation.queued': '总控已委派',
  'host.accepted': '员工宿主已受理', 'evidence.collected':'现场证据已入案', 'host.paused':'等待确认', 'host.denied':'已拒绝任务范围外的宿主命令', 'action.proposed':'待审提案', 'action.executed':'动作已执行，等待复验', 'host.ended': '执行已结束',
  'report.queued': '回报已送往总控队列', 'followup.queued': '值班员追加了问题',
};
function App() {
  const [key, setKey] = useState('');
  const [entered, setEntered] = useState(false);
  const [siteRole,setSiteRole]=useState('');
  const [support,setSupport]=useState<string[]>([]);
  const [rights,setRights]=useState<CaseRights>();
  const messageIntent=React.useRef<{caseId:string;text:string;key:string}|undefined>(undefined);
  const [page,setPage]=useState<Page>(()=>readRoute().page);
  const [identity,setIdentity]=useState({member:'',tenant:''}),[menu,setMenu]=useState(false);
  const [tab,setTab]=useState('本案现场'),[inbox,setInbox]=useState<any[]>([]);
  const drafts=React.useRef(new Map<string,{input:string;tab:string}>());
  const chatHistory=React.useRef<HTMLDivElement>(null);
  const pinLatest=React.useRef(true);
  const [decision,setDecision]=useState<any>();
  const [list, setList] = useState<CaseSummary[]>([]);
  const [team, setTeam] = useState<Worker[]>([]);
  const [id, setId] = useState(()=>readRoute().id);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [assignments,setAssignments] = useState<Assignment[]>([]);
  const [inspected,setInspected] = useState<Assignment>();
  const tracePanel=React.useRef<HTMLHeadingElement>(null);
  const [runs, setRuns] = useState<{request:string;event:string; occurred_at:string; execution:string; agent:string; kind:string; tool?:string; version:string; referenced_documents?:string[]}[]>([]);
  const [input, setInput] = useState('');
  const [report, setReport] = useState('');
  const activeCase = React.useRef(id);
  const chatInput = React.useRef<HTMLTextAreaElement>(null);
  const [name, setName] = useState('');
  const [specialty, setSpecialty] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [revision, setRevision] = useState(0);
  async function api(path: string, data?: unknown, signal?: AbortSignal) {
    const r = await fetch('/api/' + path, { method: data === undefined ? 'GET' : 'POST', signal,
      headers: { Authorization: 'Bearer ' + key, 'Content-Type': 'application/json' },
      body: data === undefined ? undefined : JSON.stringify(data) });
    if (!r.ok) throw Object.assign(new Error((await r.json()).detail || '请求失败 ' + r.status),{status:r.status});
    return r.json();
  }
  useEffect(() => {
    if (!entered) return;
    const controller = new AbortController();
    let timer: number;
    async function update() {
      try {
        const [tasks, people, events, liveRuns, delegated, currentRights, notices, decisions] = await Promise.all([
          api('overview', undefined, controller.signal), api('team', undefined, controller.signal),
          id ? api('cases/' + id, undefined, controller.signal) : Promise.resolve([]),
          id ? api('cases/' + id + '/executions', undefined, controller.signal) : Promise.resolve([]),
          id ? api('cases/' + id + '/assignments', undefined, controller.signal) : Promise.resolve([]),
          id ? api('cases/' + id + '/access', undefined, controller.signal) : Promise.resolve(undefined),
          api('duty/inbox',undefined,controller.signal),
          id?api('cases/'+id+'/decision',undefined,controller.signal):Promise.resolve(undefined),
        ]);
        if (!controller.signal.aborted) { setDecision(decisions);setInbox(notices);setList(tasks); setTeam(people); setEntries(events); setRuns(liveRuns); setAssignments(delegated); setRights(currentRights); }
      } catch (e) {
        if (!controller.signal.aborted) {
          setError(String(e));
          if ([401,403,404].includes(Number((e as {status?:number}).status))) {
            setEntries([]);setRuns([]);setReport('');setList([]);setTeam([]);
            if (id) { route('home'); drafts.current.delete(id); }
          }
        }
      }
      if (!controller.signal.aborted) timer = window.setTimeout(update, 1800);
    }
    update();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [entered, id, revision]);
  function route(dest:Page,next='',push=true) {
    if(dest===page && next===id){setMenu(false);setRevision(v=>v+1);return;}
    if(id||page==='new') drafts.current.set(id||'new',{input,tab});
    pinLatest.current=true;
    const saved=drafts.current.get(next||'new');
    activeCase.current=next;setRights(undefined);messageIntent.current=undefined;setInspected(undefined);
    setAssignments([]);setReport('');setDecision(undefined);setEntries([]);setRuns([]);setId(next);setMenu(false);
    setInput(saved?.input||'');setTab(saved?.tab||'本案现场');setPage(dest);
    if(push)history.pushState(null,'',next?'#case/'+next:'#'+dest);
  }
  function select(next:string){route(next?'scene':'new',next);}
  function go(dest:Page){route(dest);}
  useEffect(()=>{function back(){const target=readRoute();route(target.page,target.id,false);}
    window.addEventListener('popstate',back);return()=>window.removeEventListener('popstate',back);},[id,input,tab]);
  async function act(f: () => Promise<void>) {
    if (pending) return;
    setError(''); setPending(true);
    try { await f(); setRevision(v => v + 1); } catch (e) { setError(String(e)); }
    finally { setPending(false); }
  }
  function ask(question:string) { setInput(question);chatInput.current?.focus(); }
  const roster=React.useMemo<Record<string,{name:string}>>(()=>{
    const intake=entries.find(e=>e.kind==='intake.queued');
    if(!intake)return {};
    return JSON.parse(JSON.parse(intake.payload).text).workers || {};
  },[entries]);
  function employeeName(agent:string){return roster[agent]?.name || team.find(w=>w.id===agent)?.name || agent;}
  const visibleRuns=inspected ? runs.filter(r=>r.request===inspected.request_id) : runs;
  React.useLayoutEffect(()=>{const node=chatHistory.current;if(node&&pinLatest.current)node.scrollTop=node.scrollHeight;},[entries.length,id]);
  const task = list.find(t => t.id === id);
  function openChat(){if(page==='scene'&&id||page==='new'){chatInput.current?.focus();return;}go('new');}
  function dutyPanel(){setTab('交班与报告');requestAnimationFrame(()=>{const el=document.querySelector<HTMLDetailsElement>('.case-work details.duty-card');if(el)el.open=true;});}
  return <>{entered?<Topbar user={identity.member} tenant={identity.tenant} role={siteRole} page={page} toggle={()=>setMenu(!menu)} ask={openChat} takeover={id?dutyPanel:undefined}/>:<header className="topbar"><Brand/></header>}
    {error && <aside role="alert">{error}{entered&&<small>配置负责人 · {support.join('、')||'尚未登记'} {siteRole==='admin'&&<button onClick={()=>go('site')}>检查站点配置</button>}</small>}</aside>}
    {!entered ? <section className="login"><h1>进入值班工作台</h1><label>站点访问凭据<input type="password" autoComplete="off" value={key} onChange={e => setKey(e.target.value)}/></label>
      <button disabled={pending} onClick={() => act(async () => { const me=await api('me');await api('cases');setSupport((await api('site/support')).administrators); setIdentity(me);setSiteRole(me.role);setEntered(true); })}>进入</button></section> :
    <main className="app-shell"><Navigation open={menu} page={page} go={go}/><div className="workspace" key={page==='scene'?'scene':page}>
    {['site','models','channels'].includes(page) ? <ProductSettings key={page} initial={page} api={api} token={key} select={select} manage={siteRole==='admin'}/> : (page==='scene'&&!id)?<ResourceIndex cases={list} select={select}/>:(page==='home'||page==='tasks') ? <Overview member={identity.member} api={api} select={select} tasks={page!=='home'} manage={siteRole==='admin'} navigate={go} team={team} cases={list} inbox={inbox} canEdit={siteRole!=='view'}/> : page === 'library' ? <Library api={api} token={key} manage={siteRole==='admin'}/> : page === 'team' ? <article><h1>Agent 团队</h1>{siteRole==='admin'&&<button disabled={pending} onClick={() => act(async () => { await api('team/chief', {}); })}>启用 HyperAgent</button>}
      {team.map(w => <WorkerRole key={w.id} worker={w} manage={siteRole==='admin'} save={async(path,body)=>{
        const result=await api(path,body);setRevision(v=>v+1);return result;}}/>)}
      {siteRole==='admin'&&<><h2>新增专项员工</h2><label>姓名<input value={name} onChange={e=>setName(e.target.value)}/></label>
      <label>职责与证据要求<textarea value={specialty} onChange={e=>setSpecialty(e.target.value)}/></label>
      <button disabled={pending || !name || !specialty} onClick={()=>act(async()=>{ await api('team',{name,specialty});setName('');setSpecialty('');})}>发布员工</button></>}</article> :
    <><div className="page-head"><div><small>运维自愈 {id&&' / '+id.slice(0,12)}</small><h1 title={task?.goal}>{task?caseTitle(task.goal):id?'正在读取工单':'发起运维任务'}</h1>
      <p>{id?(task?.origin==='alert'?'监控告警':'人工委托')+' · 负责人 '+(rights?.owner||'待认领')+' · HyperAgent 总控':'提交目标、调查范围和需要核实的结果。'}</p></div>
      {rights&&<span className="identity">我的任务权限 · {rights.edit?'Edit 可协作':'View 只读'}</span>}</div>
    <div className="field-grid"><CaseQueue rows={list} id={id} select={select} create={()=>go('new')}/>
    <article className="case-work">{id?<><Stats values={[[ '证据来源',new Set(entries.filter(e=>e.kind==='evidence.collected').map(e=>JSON.parse(e.payload).server)).size],['观测对象',task?.scope.length||0],['工具回执',task?.evidence_count||0],['子委派',assignments.length]]}/>
      {task&&<details><summary>原始委托</summary><p>{task.goal}</p></details>}<div className="phase-strip">{[['发现',task?.origin==='alert'?'告警受理':'人工提交'],['定界',task?.scope.length?'有现场记录':'等待取证'],['定位',assignments.length?assignments.length+' 次专项调查':'等待派工'],['恢复',task?.closed?'独立复验通过':task?.has_execution?'动作已执行，待复验':'尚未确认恢复']].map(([a,b])=><div key={a}><b>{a}</b><small>{b}</small></div>)}</div>
      <div className="case-filters">{['本案现场','任务与派工','交班与报告'].map(t=><button key={t} aria-pressed={tab===t} onClick={()=>setTab(t)}>{t}</button>)}</div>
      {rights?.awaiting_member&&<div className="notice">等待 {rights.awaiting_member} 确认接班 <button onClick={dutyPanel}>查看交班单</button></div>}
      {tab==='本案现场'&&<><section className="panel"><h2>现场组件</h2>{task?.scope.length?task.scope.map(k=><button key={k} onClick={()=>ask('请核对本案对象 '+k+' 的观测、时段和证据缺口。')}>{k}</button>):<p className="muted">尚无回执指明现场对象。</p>}</section><Observations entries={entries} ask={ask}/><Evidence key={id} caseId={id} token={key} entries={entries} ask={ask}/></>}
      {tab==='任务与派工'&&<><Assignments items={assignments} ask={ask} inspect={item=>{setInspected(item);tracePanel.current?.scrollIntoView({block:"start"});}}/>
      <h2 ref={tracePanel}>原始执行轨迹</h2>{inspected&&<div data-testid="aidc-worker-trace"><b>{inspected.employee_name} · {inspected.version}</b><small>{inspected.request_id}</small>{inspected.request_id&&<ExperienceTrace key={inspected.request_id} request={inspected.request_id} path={id} api={api}/>}<button onClick={()=>setInspected(undefined)}>查看全案轨迹</button>{visibleRuns.length===0&&<p>本轮尚无工具或结束事件。</p>}</div>}{visibleRuns.map(r=><details key={r.event}><summary>{employeeName(r.agent)} · {r.tool || r.kind}</summary><small><time dateTime={r.occurred_at}>{new Date(r.occurred_at).toLocaleString()}</time> · {r.execution} · {r.version} · {r.kind}</small>{r.referenced_documents?.map(ref=><code key={ref}>{ref}</code>)}</details>)}
      </>}{tab==='交班与报告'&&<><CaseDuty rights={rights} key={id+'-duty'} id={id} token={key} alert={task?.origin==='alert'} entries={entries}/>
      <Related key={id+'-related'} id={id} token={key} edit={Boolean(rights?.edit)} select={select}/>
      <button onClick={()=>act(async()=>{const selected=id;const response=await fetch('/api/cases/'+id+'/report',{headers:{Authorization:'Bearer '+key}});
        if(!response.ok)throw Error('无法读取报告');const body=await response.text();if(activeCase.current===selected)setReport(body);})}>查看工单报告</button>
      {report&&<section><h2>工单报告</h2><button onClick={()=>setReport('')}>收起报告</button><CaseReport body={report} eventIds={new Set(entries.map(entry=>entry.seq))}/><ReportFiles id={id} token={key} files={entries.filter(e=>e.kind==="report.attached")}/></section>}
      <button onClick={()=>act(async()=>{const r=await fetch('/api/cases/'+id+'/report',{headers:{Authorization:'Bearer '+key}});if(!r.ok) throw Error('报告无权读取');const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=id+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);})}>下载工单报告</button><ReportLessons key={id} id={id} entries={entries} edit={Boolean(rights?.edit)} admin={siteRole==='admin'} api={api}/><h2>执行时间线</h2>
      {entries.map(e=><details key={e.seq} id={'event-'+e.seq} tabIndex={-1}><summary>{labels[e.kind] || e.kind} <small>{e.at} UTC</small></summary>
        <pre>{JSON.stringify(JSON.parse(e.payload),null,2)}</pre></details>)}</>}</> :
      <section className="panel"><h2><Workflow/>交给 HyperAgent</h2><p>在右侧写下任务。总控从本站已发布的专项员工中选人，派工和每次回报都进入同一张工单。</p><small>当前可派专项员工 {team.filter(w=>w.enabled&&w.version&&!w.chief).length} 位</small></section>}</article>
    <section className="dialog"><div className="dialog-title"><span className="brand-mark"><Workflow/></span><div><h2>HyperAgent · 运维总控</h2><small>{id?id.slice(0,12)+' · 本案共享对话':'新任务 · 人工会话'}</small></div></div>
      {id&&task&&<div className="conversation-status"><b>{task.closed?'已归档':task.unsettled?'禁止重发，等待现场核查':task.pending?'当前等待审阅':'调查进展'}</b><span>{decision?.unknown_action_ids?.length?decision.unknown_action_ids.join('、'):task.reviewer&&!task.closed?'审批人 · '+task.reviewer:task.evidence_count+' 条现场回执 · '+assignments.length+' 次专项委派'}</span></div>}
      <div className="dialog-history" ref={chatHistory} onScroll={e=>{const n=e.currentTarget;pinLatest.current=n.scrollHeight-n.scrollTop-n.clientHeight<45}}>{entries.filter(e=>['host.ended','followup.queued','evidence.collected','delegation.queued','approval.requested'].includes(e.kind)||['channel.','action.','observation.','duty.'].some(k=>e.kind.startsWith(k))).map(e=>{
        const p=JSON.parse(e.payload);const who=p.text?p.sender||'值班员':employeeName(p.worker)||'HyperAgent';
        const content=e.kind==='host.ended'?p.replies?.join('\n'):e.kind==='followup.queued'?p.text:
          [p.scope,p.method,p.description,p.id,p.reviewer,p.recipient,p.condition,p.state].filter(Boolean).join(' · ');
        return <div className="stream-row" key={e.seq}><small><b>{e.kind==='host.ended'||e.kind==='followup.queued'?who:labels[e.kind]||e.kind}</b> {e.at.slice(11)} UTC</small>
          {content?.length>220?<details><summary>{content.slice(0,145)}…</summary><p>{content}</p></details>:<p>{content}</p>}</div>})}
      {id&&decision?.unknown_action_ids?.length>0&&<p className="notice">原动作待核查，不得重发 · {decision.unknown_action_ids.join('、')}</p>}
      {id&&<SceneActions decision={decision} rights={rights} key={id} id={id} token={key} proposals={entries}/>}</div>
      {id&&<div className="prompts">{['看判断依据','还有哪项待查？','整理交班摘要'].map(q=><button key={q} onClick={()=>ask(q)}>{q}</button>)}</div>}
      {id&&rights&&<small>{rights.member} · {rights.edit?'Edit':'View'}</small>}
      <label>{id?(entries.some(e=>e.kind==='case.closed')?'向总控追问归档证据':'继续跟进这张任务'):'交给总控'}<textarea ref={chatInput} readOnly={id?!rights?.edit:siteRole==='view'} value={input} onChange={e=>setInput(e.target.value)}/></label>
      <button disabled={pending || !input.trim() || (id?!rights?.edit:siteRole==='view')} onClick={()=>act(async()=>{
        const old=messageIntent.current;
        const intent=old && old.caseId===id && old.text===input ? old : {caseId:id,text:input,key:crypto.randomUUID()};
        messageIntent.current=intent;
        const result=await api(id?'cases/'+id+'/messages':'cases',{key:intent.key,text:intent.text});
        if(activeCase.current===id && messageIntent.current===intent){
          messageIntent.current=undefined;if(!id){select(result.id);drafts.current.delete('new');}setInput(current=>current===intent.text?'':current);
        }})}>发送 <ArrowUp/></button></section></div></>}</div></main>}</>;
}
createRoot(document.getElementById('root')!).render(<App/>);
