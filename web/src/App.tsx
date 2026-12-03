import {CaseOutcome} from './CaseOutcome';
import {CaseReplay} from './CaseReplay';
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
import {CaseConversation, type CaseEvent} from './CaseConversation';
import { SceneActions } from './SceneActions';

type Task = { id: string; goal: string; origin: string };
import {CaseReport,ReportFiles} from "./CaseReport";
import {ReportLessons} from "./ReportLessons";
import {ResourceIndex,Observations} from './Resources';
import { Related } from './Related';
import { WorkerRole, Worker } from './WorkerRole';
type Entry = CaseEvent;
const labels: Record<string, string> = {
  'approval.requested':'已提请审批','observation.scheduled':'已安排复查','observation.due':'观察到期',
  'action.unknown':'结果未知，不得重发','action.approved':'已批准，正在核查回执','action.denied':'下发已拦截',
  'duty.paged':'已通知主班','duty.unstaffed':'当前告警没有匹配班次','duty.escalated':'超时已升级','duty.transport':'通知投递记录',
  'case.handoff_offered':'已发起交班，等待接班人确认','case.handoff_cancelled':'本次交班已取消',
  'channel.accepted':'私聊问题已入案','channel.dispatching':'渠道已领取回信，等待结果',
  'channel.submitted_unverified':'适配器已返回，收件人尚未确认','channel.confirmed':'原私聊收件人已确认收到',
  'channel.unknown':'发送结果待核查','channel.cancelled':'渠道授权已撤销，回信已停止',
  'channel.agent_failed':'总控未完成，本次回信已停止','channel.route_unavailable':'原会话回信凭据无法读取',
  'case.closed':'工单已结案', 'site.matched':'告警现场范围已核对', 'intake.queued': 'HyperAgent 收到任务', 'delegation.queued': '总控已委派',
  'host.accepted': '员工宿主已受理', 'evidence.collected':'现场证据已入案', 'host.paused':'等待确认', 'host.denied':'案件权限检查拒绝调用', 'host.scope_changed':'现场授权变化，调查自动重试', 'action.proposed':'待审提案', 'action.executed':'动作已执行，等待复验', 'host.ended': '执行已结束',
  'report.queued': '回报已送往总控队列', 'followup.queued': '值班员追加了问题',
};
function App() {
  const [key, setKey] = useState('');
  const [entered, setEntered] = useState(false);
  useEffect(() => {
    if (location.port !== '18872' || !['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)) return;
    const controller = new AbortController();
    fetch('/api/local-demo/login-prefill', {signal: controller.signal, cache: 'no-store'})
      .then(async response => {
        if (!response.ok) return;
        const {credential} = await response.json();
        if (typeof credential === 'string' && !controller.signal.aborted) setKey(current => current || credential);
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);
  const [siteRole,setSiteRole]=useState('');
  const [refreshError,setRefreshError]=useState('');
  const [rights,setRights]=useState<CaseRights>();
  const messageIntent=React.useRef<{caseId:string;text:string;key:string}|undefined>(undefined);
  const [page,setPage]=useState<Page>(()=>readRoute().page);
  const [identity,setIdentity]=useState({member:'',tenant:''}),[menu,setMenu]=useState(false);
  const [tab,setTab]=useState('任务与派工'),[inbox,setInbox]=useState<any[]>([]);
  const drafts=React.useRef(new Map<string,{input:string;tab:string}>());
  const chatHistory=React.useRef<HTMLDivElement>(null);
  const pinLatest=React.useRef(false);
  const [decision,setDecision]=useState<any>();
  const [list, setList] = useState<CaseSummary[]>([]);
  const [team, setTeam] = useState<Worker[]>([]);
  const [id, setId] = useState(()=>readRoute().id);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [assignments,setAssignments] = useState<Assignment[]>([]);
  const [inspected,setInspected] = useState<Assignment>();
  const tracePanel=React.useRef<HTMLHeadingElement>(null);
  const [runs, setRuns] = useState<{request:string;event:string; occurred_at:string; execution:string; agent:string; kind:string; tool?:string; status?:string; version:string; referenced_documents?:string[]}[]>([]);
  const [input, setInput] = useState('');
  const [sent, setSent] = useState('');
  const [report, setReport] = useState('');
  const reportPanel = React.useRef<HTMLElement>(null);
  useEffect(() => {
    const panel = reportPanel.current;
    if (report && panel) {
      panel.scrollIntoView({block: 'start'});
      panel.focus({preventScroll: true});
    }
  }, [report]);
  const activeCase = React.useRef(id);
  const chatInput = React.useRef<HTMLTextAreaElement>(null);
  const [name, setName] = useState('');
  const [specialty, setSpecialty] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [revision, setRevision] = useState(0);
  async function readStatus(path:string, label:string, signal:AbortSignal) {
    try { return await api(path,undefined,signal); } catch(e) {
      if (e instanceof TypeError) throw new Error(label+'暂时连不上站点，正在自动重试。');
      throw e;
    }
  }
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
          readStatus('overview','任务列表',controller.signal), readStatus('team','员工列表',controller.signal),
          id ? readStatus('cases/' + id,'工单记录',controller.signal) : Promise.resolve([]),
          id ? readStatus('cases/' + id + '/executions','执行轨迹',controller.signal) : Promise.resolve([]),
          id ? readStatus('cases/' + id + '/assignments','员工派工',controller.signal) : Promise.resolve([]),
          id ? readStatus('cases/' + id + '/access','工单权限',controller.signal) : Promise.resolve(undefined),
          readStatus('duty/inbox','值班通知',controller.signal),
          id?readStatus('cases/'+id+'/decision','处置决策',controller.signal):Promise.resolve(undefined),
        ]);
        if (!controller.signal.aborted) { setRefreshError('');setDecision(decisions);setInbox(notices);setList(tasks); setTeam(people); setEntries(events); setRuns(liveRuns); setAssignments(delegated); setRights(currentRights); }
      } catch (e) {
        if (!controller.signal.aborted) {
          setRefreshError(e instanceof Error?e.message:String(e));
          if ([401,403,404].includes(Number((e as {status?:number}).status))) {
            setEntries([]);setRuns([]);setReport('');setList([]);setTeam([]);
            if (id) { route('home'); drafts.current.delete(id);setError('无法访问刚才的工单，请核对当前账号和工单权限。'); }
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
    pinLatest.current=false;setRefreshError('');setError('');
    const saved=drafts.current.get(next||'new');
    activeCase.current=next;setSent('');setRights(undefined);messageIntent.current=undefined;setInspected(undefined);
    setAssignments([]);setReport('');setDecision(undefined);setEntries([]);setRuns([]);setId(next);setMenu(false);
    setInput(saved?.input||'');setTab(saved?.tab||'任务与派工');setPage(dest);
    if(push)history.pushState(null,'',next?'#case/'+next:'#'+dest);
  }
  function select(next:string){route(next?'scene':'new',next);}
  function go(dest:Page){route(dest);}
  useEffect(()=>{function back(){const target=readRoute();route(target.page,target.id,false);}
    window.addEventListener('popstate',back);return()=>window.removeEventListener('popstate',back);},[id,input,tab]);
  async function act(f: () => Promise<void>) {
    if (pending) return;
    setError(''); setPending(true);
    try { await f(); setRevision(v => v + 1); } catch (e) { setError(e instanceof TypeError?'连接中断，未收到此次操作的回执。请核对当前状态。':e instanceof Error?e.message:String(e)); }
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
  function inspectAssignment(item:Assignment) {
    setInspected(item);setTab('任务与派工');
    requestAnimationFrame(()=>tracePanel.current?.scrollIntoView({block:'nearest'}));
  }
  function openRecord(seq:number){
    setTab('交班与报告');
    requestAnimationFrame(()=>{
      const record=document.getElementById('event-'+seq) as HTMLDetailsElement|null;
      if(record){record.open=true;record.scrollIntoView({block:'center'});record.focus({preventScroll:true});}
    });
  }
  function openReport(){setTab('交班与报告');void showReport();}
  function showReport() {
    return act(async()=>{
      const selected=id;
      const response=await fetch('/api/cases/'+id+'/report',{headers:{Authorization:'Bearer '+key}});
      if(!response.ok)throw Error('无法读取报告');
      const body=await response.text();
      if(activeCase.current===selected){
        setReport(body);
        requestAnimationFrame(()=>document.querySelector('.report-body')?.scrollIntoView({block:'nearest'}));
      }
    });
  }
  function dutyPanel(){setTab('交班与报告');requestAnimationFrame(()=>{const el=document.querySelector<HTMLDetailsElement>('.case-work details.duty-card');if(el)el.open=true;});}
  return <>{entered?<Topbar user={identity.member} tenant={identity.tenant} role={siteRole} page={page==='scene'&&id?'tasks':page} toggle={()=>setMenu(!menu)} ask={openChat} takeover={id?dutyPanel:undefined}/>:<header className="topbar"><Brand/></header>}
    {(error||refreshError)&&<aside role="alert">{error||refreshError} {error?
      <button onClick={()=>setError('')}>关闭</button>:
      <button onClick={()=>setRevision(v=>v+1)}>立即重试</button>}</aside>}
    {!entered ? <section className="login"><h1>进入值班工作台</h1><label>站点访问凭据<input type="password" autoComplete="off" value={key} onChange={e => setKey(e.target.value)}/></label>
      <button disabled={pending || !key.trim()} onClick={() => act(async () => { const me=await api('me');await api('cases');setIdentity(me);setSiteRole(me.role);setEntered(true); })}>进入</button></section> :
    <main className="app-shell"><Navigation open={menu} page={page==='scene'&&id?'tasks':page} go={go}/><div className="workspace" key={page==='scene'?'scene':page}>
    {['site','models','channels','initialization'].includes(page) ? <ProductSettings key={page} initial={page} api={api} token={key} select={select} manage={siteRole==='admin'}/> : (page==='scene'&&!id)?<ResourceIndex api={api} manage={siteRole==='admin'} configure={()=>go('site')} cases={list} select={select}/>:(page==='home'||page==='tasks') ? <Overview member={identity.member} api={api} select={select} tasks={page!=='home'} manage={siteRole==='admin'} navigate={go} team={team} cases={list} inbox={inbox} canEdit={siteRole!=='view'}/> : page === 'library' ? <Library api={api} token={key} manage={siteRole==='admin'}/> : page === 'team' ? <article><h1>Agent 团队</h1>{siteRole==='admin'&&<button disabled={pending} onClick={() => act(async () => { await api('team/chief', {}); })}>启用 HyperAgent</button>}
      {team.map(w => <WorkerRole key={w.id} worker={w} manage={siteRole==='admin'} save={async(path,body)=>{
        const result=await api(path,body);setRevision(v=>v+1);return result;}}/>)}
      {siteRole==='admin'&&<><h2>新增专项员工</h2><label>姓名<input value={name} onChange={e=>setName(e.target.value)}/></label>
      <label>职责与证据要求<textarea value={specialty} onChange={e=>setSpecialty(e.target.value)}/></label>
      <button disabled={pending || !name || !specialty} onClick={()=>act(async()=>{ await api('team',{name,specialty});setName('');setSpecialty('');})}>发布员工</button></>}</article> :
    <div className="field-grid"><div className="page-head"><div><small>运维自愈 {id&&' / '+id.slice(0,12)}</small><h1 title={task?.goal}>{task?caseTitle(task.goal):id?'正在读取工单':'发起运维任务'}</h1>
      <p>{id?(task?.origin==='alert'?'监控告警':'人工委托')+' · 负责人 '+(rights?.owner||'待认领')+' · HyperAgent 总控':'提交目标、调查范围和需要核实的结果。'}</p></div>
      {rights&&<span className="identity">我的任务权限 · {rights.edit?'Edit 可协作':'View 只读'}</span>}</div>
    <CaseQueue rows={list} id={id} select={select} create={()=>go('new')}/>
    <article className="case-work">{id?<><CaseOutcome task={task} entries={entries} owner={rights?.owner} openRecord={openRecord} openReport={openReport}/>
      <div className="case-filters">{['本案现场','任务与派工','交班与报告'].map(t=><button key={t} aria-pressed={tab===t} onClick={()=>setTab(t)}>{t}</button>)}</div>
      {rights?.awaiting_member&&<div className="notice">等待 {rights.awaiting_member} 确认接班 <button onClick={dutyPanel}>查看交班单</button></div>}
      {tab==='本案现场'&&<><Stats values={[[ '证据来源',new Set(entries.filter(e=>e.kind==='evidence.collected').map(e=>JSON.parse(e.payload).server)).size],['观测对象',task?.scope.length||0],['工具回执',task?.evidence_count||0],['子委派',assignments.length]]}/>
      {task&&<details><summary>原始委托</summary><p>{task.goal}</p></details>}<div className="phase-strip">{[['发现',task?.origin==='alert'?'告警受理':'人工提交'],['定界',task?.scope.length?'有现场记录':'等待取证'],['定位',assignments.length?assignments.length+' 次专项调查':'等待派工'],['恢复',task?.closed?'已结案':task?.has_execution?'动作已执行，待复验':'尚未确认恢复']].map(([a,b])=><div key={a}><b>{a}</b><small>{b}</small></div>)}</div>
<section className="panel"><h2>现场组件</h2>{task?.scope.length?task.scope.map(k=><button key={k} onClick={()=>ask('请核对本案对象 '+k+' 的观测、时段和证据缺口。')}>{k}</button>):<p className="muted">尚无回执指明现场对象。</p>}</section><Observations entries={entries} ask={ask}/><Evidence key={id} caseId={id} token={key} entries={entries} ask={ask}/></>}
      {tab==='任务与派工'&&<><Assignments items={assignments} ask={ask} inspect={inspectAssignment}/>
      <h2 ref={tracePanel}>原始执行轨迹</h2>{inspected&&<div data-testid="aidc-worker-trace"><b>{inspected.employee_name} · {inspected.version}</b><small>{inspected.request_id}</small>{inspected.request_id&&<ExperienceTrace key={inspected.request_id} request={inspected.request_id} path={id} api={api}/>}<button onClick={()=>setInspected(undefined)}>查看全案轨迹</button>{entries.filter(entry=>entry.delivery===inspected.id&&entry.kind==='evidence.collected').map(entry=>{
        const receipt=JSON.parse(entry.payload);return <button key={entry.seq} onClick={()=>openRecord(entry.seq)}>现场回执 · {receipt.binding} · #{entry.seq}</button>;
      })}{visibleRuns.length===0&&<p>本轮尚无工具或结束事件。</p>}</div>}{visibleRuns.map(r=><details key={r.event}><summary>{employeeName(r.agent)} · {r.tool || r.kind}{r.status&&' · '+r.status}</summary><small><time dateTime={r.occurred_at}>{new Date(r.occurred_at).toLocaleString()}</time> · {r.execution} · {r.version} · {r.kind}</small>{r.referenced_documents?.map(ref=><code key={ref}>{ref}</code>)}</details>)}
      </>}{tab==='交班与报告'&&<><CaseDuty rights={rights} key={id+'-duty'} id={id} token={key} alert={task?.origin==='alert'} entries={entries}/>
      <Related key={id+'-related'} id={id} token={key} edit={Boolean(rights?.edit)} select={select}/>
      <button onClick={showReport}>查看工单报告</button>
      {report&&<section className="case-report" ref={reportPanel} tabIndex={-1} aria-labelledby="report-heading"><h2 id="report-heading">工单报告</h2><button onClick={()=>setReport('')}>收起报告</button><CaseReport body={report} eventIds={new Set(entries.map(entry=>entry.seq))}/><ReportFiles id={id} token={key} files={entries.filter(e=>e.kind==="report.attached")}/></section>}
      <button onClick={()=>act(async()=>{const r=await fetch('/api/cases/'+id+'/report',{headers:{Authorization:'Bearer '+key}});if(!r.ok) throw Error('报告无权读取');const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=id+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);})}>下载工单报告</button><>{task?.closed&&<CaseReplay key={id+'-replay'} api={api} id={id} edit={Boolean(rights?.edit)} admin={siteRole==='admin'}/>}</><ReportLessons key={id} id={id} entries={entries} edit={Boolean(rights?.edit)} admin={siteRole==='admin'} api={api}/><h2>执行时间线</h2>
      {entries.map(e=><details key={e.seq} id={'event-'+e.seq} tabIndex={-1}><summary>{labels[e.kind] || e.kind} <small>{e.at} UTC</small></summary>
        <pre>{JSON.stringify(JSON.parse(e.payload),null,2)}</pre></details>)}</>}</> :
      <section className="panel"><h2><Workflow/>交给 HyperAgent</h2><p>在右侧写下任务。总控从本站已发布的专项员工中选人，派工和每次回报都进入同一张工单。</p><small>当前可派专项员工 {team.filter(w=>w.enabled&&w.version&&!w.chief).length} 位</small></section>}</article>
    <section className="dialog"><div className="dialog-title"><span className="brand-mark"><Workflow/></span><div><h2>HyperAgent · 运维总控</h2><small>{id?id.slice(0,12)+' · 本案共享对话':'新任务 · 人工会话'}</small></div></div>
      <div className="dialog-history" ref={chatHistory} onScroll={e=>{
        const n=e.currentTarget;pinLatest.current=n.scrollHeight-n.scrollTop-n.clientHeight<45;
      }}>
        {id?<CaseConversation entries={entries} assignments={assignments} employeeName={employeeName}
          origin={task?.origin} inspect={inspectAssignment}
          openRecord={openRecord}
          review={key=>{const panel=document.querySelector<HTMLDetailsElement>('.conversation-decision');
            if(panel){panel.open=true;document.getElementById('proposal-'+key)?.scrollIntoView({block:'nearest'});}}}
          openReport={openReport}/>:
          <p className="conversation-empty">把要办的事发给 HyperAgent，派工和回报会出现在这里。</p>}
      </div>
      {id&&!task?.closed&&<details key={id} className="conversation-decision"><summary>
        {task?.unsettled?'现场动作待核查 · 禁止重发':task?.pending?'有处置提案待审阅':'查看处置与观察选项'}</summary>
        <SceneActions decision={decision} rights={rights} id={id} token={key} proposals={entries}/></details>}
      <footer className="chat-composer">
        <div className="composer-bar"><label htmlFor="case-message">{id?(task?.closed?'向总控追问归档证据':'继续与总控对话'):'交给总控'}</label>
          {id&&<details className="conversation-shortcuts"><summary>快捷追问</summary><div className="prompts">
            {['看判断依据','还有哪项待查？','整理交班摘要'].map(q=><button key={q} onClick={e=>{
              e.currentTarget.closest('details')?.removeAttribute('open');ask(q);
            }}>{q}</button>)}</div></details>}</div>
        {sent&&<small role="status">{entries.some(e=>e.delivery===sent&&e.kind==='host.ended')?'总控已完成处理':
          entries.some(e=>e.delivery===sent&&e.kind==='host.accepted')?'总控已受理补充':'补充已提交，等待总控受理'}</small>}
        <div className="compose-row"><textarea id="case-message" ref={chatInput} rows={2} placeholder={id?'追问进展，或补充一条指令…':'输入任务…'}
          readOnly={id?!rights?.edit:siteRole==='view'} value={input} onChange={e=>setInput(e.target.value)}/>
      <button disabled={pending || !input.trim() || (id?!rights?.edit:siteRole==='view')} onClick={()=>act(async()=>{
        const old=messageIntent.current;
        const intent=old && old.caseId===id && old.text===input ? old : {caseId:id,text:input,key:crypto.randomUUID()};
        messageIntent.current=intent;pinLatest.current=true;
        const result=await api(id?'cases/'+id+'/messages':'cases',{key:intent.key,text:intent.text});
        if(activeCase.current===id && messageIntent.current===intent){
          messageIntent.current=undefined;if(!id){select(result.id);drafts.current.delete('new');}else{setSent(result.id);}setInput(current=>current===intent.text?'':current);
        }})}>发送 <ArrowUp/></button></div></footer></section></div>}</div></main>}</>;
}
createRoot(document.getElementById('root')!).render(<App/>);
