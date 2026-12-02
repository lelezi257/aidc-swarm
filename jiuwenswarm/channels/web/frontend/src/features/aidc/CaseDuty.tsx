import React,{useState} from 'react';

type Props={id:string;token:string;alert:boolean;entries:{kind:string;payload:string}[]};

export function CaseDuty({id,token,alert,entries}:Props) {
  const [message,setMessage]=useState(''),[pending,setPending]=useState(false);
  const last=entries.filter(e=>e.kind==='site.takeover').slice(-1)[0];
  const manual=last && JSON.parse(last.payload).enabled;
  async function run(path:string,method:string,data?:unknown) {
    setPending(true);
    try{
      const r=await fetch('/api/cases/'+id+'/'+path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
        body:data===undefined?undefined:JSON.stringify(data)});
      const result=await r.json();
      if(!r.ok)throw Error(result.detail || '操作失败');
      setMessage(result.owner?'当前负责人 · '+result.owner : result.enabled?'已暂停新的现场指令。':'已退出人工接管。');
    }catch(e){setMessage(String(e));}finally{setPending(false);}
  }
  return <details><summary>值班与交接 · {manual?'人工接管中':'按审批处置'}</summary>
    <p>人工接管会拦住尚未提交的新指令。已经发出的动作仍须查回执，员工可以继续只读取证。</p>
    {alert&&<button disabled={pending} onClick={()=>run('claim','POST')}>认领告警</button>}
    <button disabled={pending} onClick={()=>run('takeover?enabled='+!manual,'PUT')}>{manual?'恢复审批处置':'人工接管现场'}</button>
    <form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);run('handoff','POST',{key:d.get('member'),text:d.get('note')});}}>
      <label>接班成员 ID<input name="member" required/></label>
      <label>交班说明<textarea name="note" required/></label>
      <button disabled={pending}>移交此案</button></form><output>{message}</output></details>;
}
