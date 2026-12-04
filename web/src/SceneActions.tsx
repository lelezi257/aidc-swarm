import React,{useEffect,useState} from 'react';
import type {CaseRights} from './CaseDuty';
type Option={server:string;binding:string;takeover_eligible?:boolean;command_required?:boolean;executable?:boolean;unavailable_reason?:string;description:string;scope:string;decision?:Record<string,string>};
type Props={writesPaused:boolean;managePlan:boolean;decision?:{reviewers:string[];observation?:{deadline:number;condition:string;due:boolean};unknown_action_ids:string[];verification?:{state:string;message?:string;seq?:number}};rights?:CaseRights;id:string; token:string; employeeName:(id:string)=>string; proposals:{seq:number;kind:string;payload:string}[]};
export function SceneActions({id,token,proposals,rights,decision,writesPaused,managePlan,employeeName}:Props){
  const [review,setReview]=useState(''),[reviewer,setReviewer]=useState(''),[when,setWhen]=useState(''),[condition,setCondition]=useState('');
  const [commands,setCommands]=useState<Record<string,string>>({});
  const [expected,setExpected]=useState<Record<string,string>>({});
  const [reviewAction,setReviewAction]=useState(''),[reviewSource,setReviewSource]=useState('');
  const [reviewReason,setReviewReason]=useState('');
  const [diagnosis,setDiagnosis]=useState('');
  const [goal,setGoal]=useState('');
  const replanId=React.useRef<{goal:string;key:string}|undefined>(undefined);
  const [manualOptions, setManualOptions] = useState<{server:string;binding:string;scope:string;signature:string}[]>([]);
  const [manualBinding, setManualBinding] = useState('');
  const [manualReason, setManualReason] = useState('');
  const [reasons,setReasons]=useState<Record<string,string>>({});
  const [session] = useState(() => crypto.randomUUID());
  const [options,setOptions]=useState<Option[]>([]),[note,setNote]=useState(''),[busy,setBusy]=useState(false);
  async function request(path:string,method:string,body?:unknown){
    const result=await fetch('/api/cases/'+id+'/'+path,{method,body:body===undefined?undefined:JSON.stringify(body),headers:{'Content-Type':'application/json',Authorization:'Bearer '+token,'X-AIDC-Scene':session}});
    if(!result.ok)throw Error((await result.json()).detail||String(result.status));return result.json();
  }
  useEffect(()=>{let live=true;setNote('');setOptions([]);setCommands({});request('actions','GET').then(rows=>{if(live)setOptions(rows);})
    .catch(e=>live&&setNote(String(e)));return()=>{live=false;};},[id]);
  useEffect(()=>{
    setManualOptions([]);setManualBinding('');setManualReason('');
    if(!rights?.edit)return;
    let live=true;
    request('manual-recovery','GET').then(rows=>{if(live){setManualOptions(rows);if(rows.length===1)setManualBinding(rows[0].signature);}}).catch(()=>{});
    return()=>{live=false;};
  },[id,rights?.edit]);
  async function act(path:string,method:string,body?:unknown){
    setBusy(true);try{const result=await request(path,method,body);
      setNote(stateLabels[result.state] || result.state || (result.edit===true?'现场 Edit 已启用':result.edit===false?'现场已切回 View':'提案已登记'));}
    catch(e){setNote(String(e));}finally{setBusy(false);}
  }
  const english = document.documentElement.lang === 'en';
  const reconcileLabel = english ? 'Check external receipt' : '按原动作编号核查现场';
  const stateLabels:Record<string,string> = english
    ? {expired:'Proposal expired.',rejected:'Returned for investigation.',unknown:'Result unknown. Check the original command.', failed:'Command ended unsuccessfully. Check the exit result.', executed:'Execution confirmed. Verify the service next.', denied:'Blocked before dispatch.', closed:'Verification passed.'}
    : {expired:'提案已过期，请重新核实现场。',rejected:'已退回总控补查。',unknown:'现场结果未知，请核查原动作。', failed:'命令已结束，执行失败。请核对回执后重新提案。', executed:'动作已有执行回执，接下来请复验业务。', denied:'指令在下发前已被拦截。', closed:'独立复验通过。', manual_recorded:'已记录人工处置，等待 HyperAgent 派独立复验。'};
  function needsCheck(id:string) {
    const changes=proposals.filter(e=>['action.unknown','action.background_started','action.background_unconfirmed','action.executed','action.failed','action.denied','action.not_executed'].includes(e.kind) && JSON.parse(e.payload).id===id);
    return ['action.unknown','action.background_unconfirmed'].includes(changes.at(-1)?.kind||'');
  }
  const proposed=proposals.filter(e=>e.kind==='action.proposed').map(e=>JSON.parse(e.payload));
  const takeover=proposals.filter(e=>e.kind==='site.takeover').at(-1);
  const currentTakeover=takeover?JSON.parse(takeover.payload):null;
  const canTakeoverExecute=currentTakeover?.enabled&&currentTakeover.actor===rights?.member&&rights?.approve;
  if(proposals.some(e=>e.kind==='case.closed'))return <section><h2>现场处置</h2><p>本案已结案。可以在右侧追问归档证据。</p></section>;
  async function perform(f:()=>Promise<string>){setBusy(true);try{setNote(await f());}catch(e){setNote(String(e));}finally{setBusy(false);}}
  return <section className="decision-box"><h2>处置决策</h2>
    {managePlan&&<details><summary>调整调查目标</summary>
      <p>待审批方案会失效，已发出的动作仍按原编号核查。</p>
      <label>新的调查目标<textarea value={goal} onChange={e=>setGoal(e.target.value)} maxLength={16000}/></label>
      <button disabled={busy||!goal.trim()} onClick={()=>perform(async()=>{
        const previous=replanId.current;
        const change=previous?.goal===goal?previous:{goal,key:crypto.randomUUID()};
        replanId.current=change;
        await request('replan','POST',{key:change.key,text:change.goal});
        replanId.current=undefined;setGoal('');return '已交给 HyperAgent 重新调查';
      })}>提交新调查目标</button>
    </details>}
    {writesPaused&&<p className="notice">现场已暂停自动处置。仍可核查已发出动作的原回执。</p>}
    {options.filter(o=>!proposed.some(p=>p.server===o.server&&p.binding===o.binding)).map(o=><div className="option" key={o.server+o.binding}><b>{o.description}</b><small>{o.scope} · {o.server}/{o.binding}</small>
      <details><summary>影响、代价与退路</summary>{[['basis','方案依据'],['prerequisite','前提'],['benefit','预期收益'],['cost','代价'],['inaction','继续等待的影响'],['rollback','退路'],['risk','风险']].map(([k,l])=><p key={k}>{l} · {o.decision?.[k]||'站点尚未提供依据'}</p>)}</details>
      {o.command_required&&<label>拟在沙箱执行的命令<textarea maxLength={8192} value={commands[o.server+'/'+o.binding]||''} onChange={e=>setCommands({...commands,[o.server+'/'+o.binding]:e.target.value})}/></label>}
      {o.command_required&&<label>预期复验结果<input maxLength={500} value={expected[o.server+'/'+o.binding]||''}
        onChange={e=>setExpected({...expected,[o.server+'/'+o.binding]:e.target.value})}/></label>}
      {o.unavailable_reason&&<p className="notice">{o.unavailable_reason}</p>}<button disabled={busy||writesPaused&&(!canTakeoverExecute||!o.takeover_eligible)||!rights?.edit||o.executable===false||(o.command_required&&(!commands[o.server+'/'+o.binding]?.trim()||!expected[o.server+'/'+o.binding]?.trim()))} onClick={()=>act('proposals?'+new URLSearchParams({server:o.server,binding:o.binding,takeover:String(writesPaused)}),'POST',o.command_required?{command:commands[o.server+'/'+o.binding],expected:expected[o.server+'/'+o.binding]}:undefined)}>生成提案</button></div>)}
    {proposed.map(p=>{const ended=proposals.find(e=>['action.expired','action.rejected','action.denied','action.failed','action.not_executed'].includes(e.kind)&&JSON.parse(e.payload).id===p.id);
      const canRenew=ended&&!proposed.some(other=>other.supersedes===p.id);
      const selfApproval=p.command_required&&rights?.member===p.by;
      const result=proposals.filter(e=>['action.executed','action.failed'].includes(e.kind)).map(e=>JSON.parse(e.payload)).find(e=>e.id===p.id)?.command_result;
      const terminal=proposals.some(e=>['action.approved','action.executed','action.unknown','action.denied','action.failed','action.rejected','action.expired','action.not_executed'].includes(e.kind)&&JSON.parse(e.payload).id===p.id);
      return <div className="option" key={p.id} id={'proposal-'+p.id} tabIndex={-1}><b>{p.description}</b>{p.command&&<pre aria-label="待审批的沙箱命令">{p.command}</pre>}<small>对象 {p.scope} · ACT-{p.id.slice(0,10).toUpperCase()}</small>
        <details><summary>查看完整动作编号</summary><code>{p.id}</code></details>
        {p.expected&&<p>预期复验结果 · {p.expected}</p>}
        {p.verification?.checks?.length>0&&<details className="verification-contract">
          <summary>查看独立复验条件</summary>
          <p>复验来源 · {p.verification.server} / {p.verification.binding}</p>
          {p.verification.employees?.length>0&&<p>独立员工 · {p.verification.employees.map(employeeName).join('、')}</p>}
          <ul>{p.verification.checks.map((check:{path:(string|number)[];nonempty?:boolean;equals?:unknown},i:number)=>{
            const field=check.path.at(-1);
            return <li key={i}><code>{field}</code> {check.nonempty?'须有值':'须等于 '+JSON.stringify(check.equals)}</li>;
          })}</ul>
        </details>}
        {proposals.some(e=>e.kind==='action.background_started'&&JSON.parse(e.payload).id===p.id)&&!result&&!needsCheck(p.id)&&<p>正在后台运行，退出后会把回执交回本案。</p>}
        {result&&<details><summary>命令回执 · 退出码 {result.exit_code??'无'} · {result.status}</summary><pre>{result.stdout}</pre>{result.stderr&&<pre>{result.stderr}</pre>}</details>}
        {p.reassessment&&<p className="proposal-evidence">申请依据 · {p.reassessment}</p>}
        <p>{p.decision?.benefit} {p.decision?.cost&&" · "+p.decision.cost}</p><details><summary>依据、风险与退路</summary>{["basis","prerequisite","risk","inaction","rollback"].map(k=>p.decision?.[k]&&<p key={k}>{p.decision[k]}</p>)}</details>
        {p.valid_until&&!terminal&&<small>有效至 {new Date(p.valid_until*1000).toLocaleString()}</small>}
        {ended&&<p>{ended.kind==='action.not_executed'?'已确认未执行':stateLabels[ended.kind.slice(7)]||'已终止'} {JSON.parse(ended.payload).reason}</p>}
        {canRenew&&rights?.edit&&<details><summary>重新提案</summary><label>刚核实的现场情况<input maxLength={2000} value={reasons[p.id]||''} onChange={e=>setReasons({...reasons,[p.id]:e.target.value})}/></label>
          <button disabled={busy||writesPaused||!reasons[p.id]?.trim()} onClick={()=>perform(async()=>{await request('proposals?'+new URLSearchParams({server:p.server,binding:p.binding}),'POST',{reason:reasons[p.id],command:p.command_required?p.command:undefined,expected:p.expected});return '新提案已登记，须重新审批';})}>提交新提案</button></details>}
        {!terminal&&rights?.approve&&<details><summary>退回补查</summary><label>退回理由<input maxLength={2000} value={reasons[p.id]||''} onChange={e=>setReasons({...reasons,[p.id]:e.target.value})}/></label>
          <button disabled={busy||!reasons[p.id]?.trim()} onClick={()=>perform(async()=>{const r=await request('actions/'+p.id+'/reject','POST',{reason:reasons[p.id]});return stateLabels[r.state]||r.state;})}>确认退回总控</button></details>}
        {!terminal&&rights?.approve&&!selfApproval&&(!writesPaused||canTakeoverExecute&&p.takeover_eligible!==false&&!p.command)&&
          <button onClick={()=>setReview(p.id)}>{writesPaused?'审阅接管处置':'审阅并批准'}</button>}
        {rights?.approve&&review===p.id&&!terminal&&<div>
          <p>{writesPaused?'确认由你以接管人身份执行':'确认启用本会话的现场 Edit 并批准'}对 {p.scope} 的这一个动作？</p>
          <button disabled={busy||writesPaused&&(!canTakeoverExecute||p.takeover_eligible===false||p.command)} onClick={()=>perform(async()=>{
            if(!writesPaused)await request('scene?enabled=true','PUT');
            const r=await request('actions/'+p.id+(writesPaused?'/takeover-execute':'/approve'),'POST');
            setReview('');return r.command_status?'命令已进入后台，员工可以继续处理线索。':stateLabels[r.state]||r.state;
          })}>{writesPaused?'确认执行此固定动作':'确认批准此动作'}</button><button onClick={()=>setReview('')}>取消</button></div>}
        {!terminal&&rights?.edit&&(!rights.approve||selfApproval)&&<><select aria-label="审批人" value={reviewer} onChange={e=>setReviewer(e.target.value)}><option value="">选择有资格的审批人</option>{decision?.reviewers.filter(x=>!p.command_required||x!==p.by).map(x=><option key={x}>{x}</option>)}</select>
          <button disabled={busy||!reviewer} onClick={()=>perform(async()=>{await request('review','POST',{key:p.id,text:reviewer});return '已提请 '+reviewer+' 审批';})}>提请批准</button></>}
        {needsCheck(p.id)&&<>
          <button disabled={busy||!rights?.approve} onClick={()=>act('actions/'+p.id+'/reconcile','POST')}>{reconcileLabel}</button>
          {rights?.approve&&<button onClick={()=>{setReviewAction(p.id);setReviewSource('');setReviewReason('');}}>记录人工核查</button>}
          {reviewAction===p.id&&<div><p>人工核查会留下线索。要确认执行结果，请另点「按原动作编号核查现场」取得外部回执。</p>
            <label>外部记录编号或链接<input maxLength={500} value={reviewSource} onChange={e=>setReviewSource(e.target.value)}/></label>
            <label>人工核查依据<textarea maxLength={2000} value={reviewReason} onChange={e=>setReviewReason(e.target.value)}/></label>
            <button disabled={busy||!reviewSource.trim()||!reviewReason.trim()} onClick={()=>perform(async()=>{const result=await request('actions/'+p.id+'/manual-review','POST',{outcome:"unknown",source:reviewSource,reason:reviewReason});setReviewAction('');return '已记录人工核查，'+stateLabels[result.state];})}>保存人工核查</button>
            <button onClick={()=>setReviewAction('')}>取消记录</button></div>}
        </>}</div>})}
    {!options.length&&!proposed.length&&<p className="muted">当前没有绑定到此案的可执行动作。</p>}
    {decision?.observation&&<p>{decision.observation.due?'复查已到期':'已安排观察'} · {new Date(decision.observation.deadline*1000).toLocaleString()} · {decision.observation.condition}</p>}
    {rights?.edit&&<details><summary>先观察，安排复查</summary><label>复查条件<input value={condition} onChange={e=>setCondition(e.target.value)}/></label>
      <label>复查时间<input type="datetime-local" value={when} onChange={e=>setWhen(e.target.value)}/></label>
      <button disabled={busy||!condition.trim()||!when} onClick={()=>perform(async()=>{await request('observe','POST',{condition,deadline:Math.floor(new Date(when).getTime()/1000)});return '已登记观察期限';})}>安排复查</button></details>}
    {rights?.approve&&<button disabled={busy} onClick={()=>act('scene?enabled=false','PUT')}>切回现场 View</button>}
    {rights?.edit&&manualOptions.length>0&&!proposals.some(e=>e.kind==='action.executed')&&
      <details><summary>现场人工处置后交回复验</summary>
        <label>本案独立复验范围<select value={manualBinding} onChange={e=>setManualBinding(e.target.value)}>
          <option value="">选择复验范围</option>{manualOptions.map(row=><option key={row.signature} value={row.signature}>
            {row.scope} · {row.server}/{row.binding}</option>)}</select></label>
        <label>人工处置记录<textarea maxLength={2000} value={manualReason}
          onChange={e=>setManualReason(e.target.value)}/></label>
        <button disabled={busy||!manualBinding||!manualReason.trim()}
          onClick={()=>act('manual-recovery','POST',{key:manualBinding,text:manualReason})}>记录并请总控安排复验</button>
      </details>}
    {proposals.some(e=>e.kind==='action.executed'||e.kind==='case.manual_recovery_recorded')?
      <><p>独立复验 · {decision?.verification?.state==='passed'?'通过':decision?.verification?.state==='failed'?'未通过':'待检查'}{decision?.verification?.seq&&` · #${decision.verification.seq}`}</p>
        <button disabled={busy||!rights?.edit||decision?.verification?.state!=='passed'} onClick={()=>act('verify','POST')}>核对独立复验并结案</button></>:
      rights?.edit&&!decision?.unknown_action_ids.length&&<details><summary>按无现场动作结案</summary><label>诊断结论与依据<textarea maxLength={2000} value={diagnosis}
        onChange={e=>setDiagnosis(e.target.value)}/></label>
        <button disabled={busy||!diagnosis.trim()} onClick={()=>act('close-diagnosis','POST',{reason:diagnosis})}>确认诊断结案</button>
      </details>}<output>{note}</output></section>;
}
