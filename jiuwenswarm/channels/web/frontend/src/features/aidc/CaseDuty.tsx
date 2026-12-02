import React,{useState} from 'react';

export type CaseRights={member:string;owner:string|null;edit:boolean;manage:boolean;claim:boolean;takeover:boolean;approve:boolean;awaiting_member?:string;offer_seq?:number};
type Props={rights?:CaseRights;id:string;token:string;alert:boolean;entries:{kind:string;payload:string}[]};

export function CaseDuty({id,token,alert,entries,rights}:Props) {
  const [message,setMessage]=useState(''),[pending,setPending]=useState(false);
  const last=entries.filter(e=>e.kind==='site.takeover').slice(-1)[0];
  const manual=last && JSON.parse(last.payload).enabled;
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
  return <details><summary>值班与交接 · {manual?'人工接管中':'按审批处置'}</summary>
    <p>人工接管会拦住尚未提交的新指令。已经发出的动作仍须查回执，员工可以继续只读取证。</p>
    {rights&&<p>{rights.member} · {rights.edit?'Edit':'View'} · {t('负责人','Owner')} {rights.owner || t('待认领','Unassigned')}</p>}
    {alert&&rights?.claim&&<button disabled={pending} onClick={()=>run('claim','POST')}>认领告警</button>}
    <button disabled={pending||!rights?.takeover} onClick={()=>run('takeover?enabled='+!manual,'PUT')}>{manual?'恢复审批处置':'人工接管现场'}</button>
    {rights?.offer_seq&&<div><p>{t('等待接班人确认','Awaiting handoff')} · {rights.awaiting_member}</p>
      {rights.member===rights.awaiting_member&&<button disabled={pending} onClick={()=>run('handoff/'+rights.offer_seq+'?accept=true','POST')}>{t('确认接班','Accept handoff')}</button>}
      {(rights.manage||rights.member===rights.awaiting_member)&&<button disabled={pending} onClick={()=>run('handoff/'+rights.offer_seq+'?accept=false','POST')}>{t('取消本次交班','Cancel handoff')}</button>}
    </div>}
    <form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);run('handoff','POST',{key:d.get('member'),text:d.get('note')});}}>
      <label>接班成员 ID<input name="member" required/></label>
      <label>交班说明<textarea name="note" required/></label>
      <button disabled={pending||!rights?.manage}>发起交班</button></form>
    {rights?.manage&&<form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);
      run('members/'+encodeURIComponent(String(d.get('subject')))+'?'+new URLSearchParams({level:String(d.get('level'))}),'PUT');}}>
      <label>{t('协作成员 ID','Collaborator ID')}<input name="subject" required/></label>
      <label>{t('本案权限','Case access')}<select name="level" aria-label={t('本案权限','Case access')}><option value="view">View</option><option value="edit">Edit</option>
        <option value="none">{t('收回本案访问','Remove case access')}</option></select></label>
      <button disabled={pending}>{t('更新成员权限','Update collaborator')}</button></form>}
    <output>{message}</output></details>;
}
