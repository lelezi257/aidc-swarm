import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './console.css';
import { ExperienceTrace } from './ExperienceTrace';
import { Assignment, Assignments } from './Assignments';
import { Overview } from './Overview';
import { Site } from './Site';
import { Library } from './Library';
import { Models } from './Models';
import { CaseDuty, CaseRights } from './CaseDuty';
import { Evidence } from './Evidence';
import { SceneActions } from './SceneActions';

type Task = { id: string; goal: string; origin: string };
import { Related } from './Related';
import { WorkerRole, Worker } from './WorkerRole';
type Entry = { seq: number; delivery: string; kind: string; at: string; payload: string };
const labels: Record<string, string> = {
  'case.handoff_offered':'已发起交班，等待接班人确认','case.handoff_cancelled':'本次交班已取消',
  'channel.accepted':'私聊问题已入案','channel.dispatching':'渠道已领取回信，等待结果',
  'channel.submitted_unverified':'适配器已返回，收件人尚未确认','channel.confirmed':'原私聊收件人已确认收到',
  'channel.unknown':'发送结果待核查','channel.cancelled':'渠道授权已撤销，回信已停止',
  'channel.agent_failed':'总控未完成，本次回信已停止','channel.route_unavailable':'原会话回信凭据无法读取',
  'case.closed':'独立复验通过，工单已结案', 'site.matched':'告警现场范围已核对', 'intake.queued': 'HyperAgent 收到任务', 'delegation.queued': '总控已委派',
  'host.accepted': '员工宿主已受理', 'evidence.collected':'现场证据已入案', 'host.paused':'等待确认', 'action.proposed':'待审提案', 'action.executed':'动作已执行，等待复验', 'host.ended': '执行已结束',
  'report.queued': '回报已送往总控队列', 'followup.queued': '值班员追加了问题',
};
function App() {
  const [key, setKey] = useState('');
  const [entered, setEntered] = useState(false);
  const [siteRole,setSiteRole]=useState('');
  const [rights,setRights]=useState<CaseRights>();
  const messageIntent=React.useRef<{caseId:string;text:string;key:string}|undefined>(undefined);
  const [page, setPage] = useState(location.hash.startsWith('#case/')?'tasks':'home');
  const [list, setList] = useState<Task[]>([]);
  const [team, setTeam] = useState<Worker[]>([]);
  const [id, setId] = useState(location.hash.startsWith('#case/')?location.hash.slice(6):'');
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
        const [tasks, people, events, liveRuns, delegated, currentRights] = await Promise.all([
          api('cases', undefined, controller.signal), api('team', undefined, controller.signal),
          id ? api('cases/' + id, undefined, controller.signal) : Promise.resolve([]),
          id ? api('cases/' + id + '/executions', undefined, controller.signal) : Promise.resolve([]),
          id ? api('cases/' + id + '/assignments', undefined, controller.signal) : Promise.resolve([]),
          id ? api('cases/' + id + '/access', undefined, controller.signal) : Promise.resolve(undefined),
        ]);
        if (!controller.signal.aborted) { setList(tasks); setTeam(people); setEntries(events); setRuns(liveRuns); setAssignments(delegated); setRights(currentRights); }
      } catch (e) {
        if (!controller.signal.aborted) {
          setError(String(e));
          if ([401,403,404].includes(Number((e as {status?:number}).status))) {
            setEntries([]);setRuns([]);setReport('');setList([]);setTeam([]);
            if (id) select('');
          }
        }
      }
      if (!controller.signal.aborted) timer = window.setTimeout(update, 1800);
    }
    update();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [entered, id, revision]);
  function select(next: string) { activeCase.current=next; setRights(undefined); messageIntent.current=undefined; setInspected(undefined); setAssignments([]); setReport(''); history.replaceState(null,'',next?'#case/'+encodeURIComponent(next):'#tasks'); setEntries([]); setRuns([]); setId(next); setInput(''); setPage('tasks'); }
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
  const task = list.find(t => t.id === id);
  return <><header><b>AIDC Swarm</b><span>运维工作台</span>{entered && <button onClick={() => location.reload()}>退出</button>}</header>
    {error && <aside role="alert">{error}</aside>}
    {!entered ? <section className="login"><h1>进入值班工作台</h1><label>站点访问凭据<input type="password" autoComplete="off" value={key} onChange={e => setKey(e.target.value)}/></label>
      <button disabled={pending} onClick={() => act(async () => { const me=await api('me');await api('cases'); setSiteRole(me.role);setEntered(true); })}>进入</button></section> :
    <main><nav><button onClick={()=>setPage('home')}>值班总览</button><button onClick={() => select('')}>新建运维任务</button><button onClick={() => setPage('team')}>Agent 团队</button><button onClick={()=>setPage('models')}>模型与凭据</button><button onClick={()=>setPage('library')}>Skill 与知识</button><button onClick={()=>setPage('site')}>站点接入</button>
      {list.map(t => <button aria-current={t.id === id} key={t.id} onClick={() => select(t.id)}>{t.goal}<small>{t.origin} · {t.id.slice(0, 12)}</small></button>)}</nav>
    {page === 'site' ? <Site api={api} token={key}/> : page === 'home' ? <Overview api={api} select={select} manage={siteRole==='admin'} navigate={setPage}/> : page === 'library' ? <Library api={api} token={key} manage={siteRole==='admin'}/> : page === 'models' ? <Models api={api} manage={siteRole==='admin'}/> : page === 'team' ? <article><h1>Agent 团队</h1>{siteRole==='admin'&&<button disabled={pending} onClick={() => act(async () => { await api('team/chief', {}); })}>启用 HyperAgent</button>}
      {team.map(w => <WorkerRole key={w.id} worker={w} manage={siteRole==='admin'} save={async(path,body)=>{
        const result=await api(path,body);setRevision(v=>v+1);return result;}}/>)}
      {siteRole==='admin'&&<><h2>新增专项员工</h2><label>姓名<input value={name} onChange={e=>setName(e.target.value)}/></label>
      <label>职责与证据要求<textarea value={specialty} onChange={e=>setSpecialty(e.target.value)}/></label>
      <button disabled={pending || !name || !specialty} onClick={()=>act(async()=>{ await api('team',{name,specialty});setName('');setSpecialty('');})}>发布员工</button></>}</article> :
    <><article><h1>{task?.goal || '新建运维任务'}</h1>{id ? <><small>{id}</small><Assignments items={assignments} ask={ask} inspect={item=>{setInspected(item);tracePanel.current?.scrollIntoView({block:"start"});}}/><Related key={id+'-related'} id={id} token={key} edit={Boolean(rights?.edit)} select={select}/><CaseDuty rights={rights} key={id+'-duty'} id={id} token={key} alert={task?.origin==='alert'} entries={entries}/><SceneActions rights={rights} key={id} id={id} token={key} proposals={entries}/><Evidence key={id+"-evidence"} caseId={id} token={key} entries={entries} ask={ask}/>
      <h2 ref={tracePanel}>原始执行轨迹</h2>{inspected&&<div data-testid="aidc-worker-trace"><b>{inspected.employee_name} · {inspected.version}</b><small>{inspected.request_id}</small>{inspected.request_id&&<ExperienceTrace key={inspected.request_id} request={inspected.request_id} path={id} api={api}/>}<button onClick={()=>setInspected(undefined)}>查看全案轨迹</button>{visibleRuns.length===0&&<p>本轮尚无工具或结束事件。</p>}</div>}{visibleRuns.map(r=><details key={r.event}><summary>{employeeName(r.agent)} · {r.tool || r.kind}</summary><small><time dateTime={r.occurred_at}>{new Date(r.occurred_at).toLocaleString()}</time> · {r.execution} · {r.version} · {r.kind}</small>{r.referenced_documents?.map(ref=><code key={ref}>{ref}</code>)}</details>)}
      <button onClick={()=>act(async()=>{const selected=id;const response=await fetch('/api/cases/'+id+'/report',{headers:{Authorization:'Bearer '+key}});
        if(!response.ok)throw Error('无法读取报告');const body=await response.text();if(activeCase.current===selected)setReport(body);})}>查看工单报告</button>
      {report&&<section><h2>工单报告</h2><button onClick={()=>setReport('')}>收起报告</button><pre>{report}</pre></section>}
      <button onClick={()=>act(async()=>{const r=await fetch('/api/cases/'+id+'/report',{headers:{Authorization:'Bearer '+key}});if(!r.ok) throw Error('报告无权读取');const url=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=url;a.download=id+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);})}>下载工单报告</button><h2>执行时间线</h2>
      {entries.map(e=><details key={e.seq}><summary>{labels[e.kind] || e.kind} <small>{e.at} UTC</small></summary>
        <pre>{JSON.stringify(JSON.parse(e.payload),null,2)}</pre></details>)}</> :
      <p>写下目标、受影响对象和观察时段，HyperAgent 将从站点已发布的员工中选择调查人。</p>}</article>
    <section className="dialog"><h2>HyperAgent</h2><div className="dialog-history">{entries.filter(e=>['host.ended','followup.queued'].includes(e.kind) || e.kind.startsWith('channel.')).map(e=>{
      const p=JSON.parse(e.payload);
      if(e.kind.startsWith('channel.'))return <p key={e.seq}><strong>{p.channel==='wecom'?'企业微信':'个人微信'} · {p.member}</strong><br/>{labels[e.kind] || e.kind}</p>;
      return <p key={e.seq}><strong>{p.text ? p.sender || '值班员' : employeeName(p.worker) || '员工'}</strong><br/>{p.text || p.replies?.join('\n') || '本轮没有文本回报'}</p>;})}</div>
      {id&&rights&&<small>{rights.member} · {rights.edit?'Edit':'View'}</small>}
      <label>{id?(entries.some(e=>e.kind==='case.closed')?'向总控追问归档证据':'继续跟进这张任务'):'交给总控'}<textarea ref={chatInput} readOnly={id?!rights?.edit:siteRole==='view'} value={input} onChange={e=>setInput(e.target.value)}/></label>
      <button disabled={pending || !input.trim() || (id?!rights?.edit:siteRole==='view')} onClick={()=>act(async()=>{
        const old=messageIntent.current;
        const intent=old && old.caseId===id && old.text===input ? old : {caseId:id,text:input,key:crypto.randomUUID()};
        messageIntent.current=intent;
        const result=await api(id?'cases/'+id+'/messages':'cases',{key:intent.key,text:intent.text});
        if(activeCase.current===id && messageIntent.current===intent){
          messageIntent.current=undefined;if(!id)select(result.id);setInput(current=>current===intent.text?'':current);
        }})}>发送</button></section></>}</main>}</>;
}
createRoot(document.getElementById('root')!).render(<App/>);
