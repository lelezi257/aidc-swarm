import React,{useState} from 'react';

export type CaseRights={member:string;owner:string|null;edit:boolean;manage:boolean;handoff_candidates?:string[];claim:boolean;takeover:boolean;approve:boolean;can_accept_handoff:boolean;awaiting_member?:string;offer_seq?:number};
type Props={handoffSummary:string;rights?:CaseRights;id:string;token:string;alert:boolean;entries:{kind:string;payload:string}[]};

export function CaseDuty({id,token,alert,entries,rights,handoffSummary}:Props) {
  const [handoffNote,setHandoffNote]=useState('');
  const [message,setMessage]=useState(''),[pending,setPending]=useState(false);
  const last=entries.filter(e=>e.kind==='site.takeover').slice(-1)[0];
  const manual=last && JSON.parse(last.payload).enabled;
  const handoff=entries.filter(e=>['case.handoff_offered','case.handoff_cancelled','case.handed_off'].includes(e.kind)).at(-1);
  const handoffStatus=handoff ? JSON.parse(handoff.payload) : undefined;
  const en=document.documentElement.lang==='en';
  const t=(zh:string,english:string)=>en?english:zh;
  async function run(path:string,method:string,data?:unknown) {
    setPending(true);
    try{
      const r=await fetch('/api/cases/'+id+'/'+path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
        body:data===undefined?undefined:JSON.stringify(data)});
      const result=await r.json();
      if(!r.ok)throw Error(result.detail || '操作失败');
      setMessage(result.awaiting_member?t('已交给指定接班人确认。','Waiting for the next owner to accept.'):result.member?t('本案成员权限已更新。','Case access updated.'):result.owner?'当前负责人 · '+result.owner : result.enabled?'已暂停新的现场指令。':'已退出人工接管。');
    }catch(e){setMessage(String(e));}finally{setPending(false);}
  }
  return <details className="duty-card" id="case-duty" tabIndex={-1}><summary>值班与交接 · {manual?'人工接管中':'按审批处置'}</summary>
    <p>人工接管会拦住尚未提交的新指令。已经发出的动作仍须查回执，员工可以继续只读取证。</p>
    {rights&&<p>{rights.member} · {rights.edit?'Edit':'View'} · {t('负责人','Owner')} {rights.owner || t('待认领','Unassigned')}</p>}
    {handoff?.kind==='case.handoff_cancelled'&&handoffStatus?.reason&&<p className="notice">{handoffStatus.reason}，原负责人继续跟进。</p>}
    {rights?.awaiting_member&&<section><h3>接班前核对</h3>{(()=>{const offer=entries.filter(e=>e.kind==='case.handoff_offered').at(-1);
      if(!offer)return null;const p=JSON.parse(offer.payload);return <><p>{p.notes||'交班人没有追加说明。'}</p>{p.decisions?.unknown_action_ids?.length>0&&<div className="notice">待核查原动作，不得重发 · {p.decisions.unknown_action_ids.map((id:string)=>'ACT-'+id.slice(0,10).toUpperCase()).join('、')}</div>}{p.decisions?.actions?.map((a:any)=><details key={a.id}><summary>{a.description} · {a.state} · {'ACT-'+a.id.slice(0,10).toUpperCase()}</summary><code>{a.id}</code></details>)}{p.decisions?.pending_assignments?.map((a:any,i:number)=><p key={i}>专项调查待回报 · {a.agent} · {a.request_id||'等待受理'}</p>)}{p.decisions?.recorded_gaps?.map((g:any)=><p key={g.seq}>曾记录证据缺口 · #{g.seq} · {g.kind}</p>)}{p.decisions?.observation&&<p>复查 {p.decisions.observation.condition} · {new Date(p.decisions.observation.deadline*1000).toLocaleString()}</p>}</>})()}</section>}
    {alert&&rights?.claim&&<button disabled={pending} onClick={()=>run('claim','POST')}>认领告警</button>}
    <button disabled={pending||!rights?.takeover} onClick={()=>run('takeover?enabled='+!manual,'PUT')}>{manual?'恢复审批处置':'人工接管现场'}</button>
    {rights?.offer_seq&&<div><p>{t('等待接班人确认','Awaiting handoff')} · {rights.awaiting_member}</p>
      {handoff?.kind==='case.handoff_offered'&&handoffStatus?.expires&&<p>确认期限 · {new Date(handoffStatus.expires*1000).toLocaleString()}</p>}
      {rights.can_accept_handoff&&<button disabled={pending} onClick={()=>run('handoff/'+rights.offer_seq+'?accept=true','POST')}>{t('确认接班','Accept handoff')}</button>}
      {(rights.manage||rights.can_accept_handoff)&&<button disabled={pending} onClick={()=>run('handoff/'+rights.offer_seq+'?accept=false','POST')}>{t('取消本次交班','Cancel handoff')}</button>}
    </div>}
    {rights?.manage&&<form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);run('handoff','POST',{key:d.get('member'),text:d.get('note')});}}>
      {rights?.manage&&!handoffNote&&<button type="button" onClick={()=>setHandoffNote(handoffSummary)}>整理交班摘要</button>}
      <label>接班成员<select name="member" defaultValue="" required><option value="">选择接班成员</option>{rights?.handoff_candidates?.map(m=><option key={m}>{m}</option>)}</select></label>
      <label>交班说明<textarea name="note" value={handoffNote} onChange={e=>setHandoffNote(e.target.value)} placeholder="可选，系统会附上当前动作和观察事项"/></label>
      <button disabled={pending||!rights?.manage}>发起交班</button></form>}
    {rights?.manage&&<form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);
      run('members/'+encodeURIComponent(String(d.get('subject')))+'?'+new URLSearchParams({level:String(d.get('level'))}),'PUT');}}>
      <label>{t('协作成员 ID','Collaborator ID')}<input name="subject" required/></label>
      <label>{t('本案权限','Case access')}<select name="level" aria-label={t('本案权限','Case access')}><option value="view">View</option><option value="edit">Edit</option>
        <option value="none">{t('收回本案访问','Remove case access')}</option></select></label>
      <button disabled={pending}>{t('更新成员权限','Update collaborator')}</button></form>}
    <output>{message}</output></details>;
}
