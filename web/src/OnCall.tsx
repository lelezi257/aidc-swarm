import React,{useEffect,useState} from 'react';

type Shift={cancelled:boolean;id:string;starts:number;ends:number;primary_member:string;backup:string;severity:string;timeout:number};
export function OnCall({api}:{api:(path:string,body?:unknown)=>Promise<any>}){
  const [schedule,setSchedule]=useState<{members:string[];shifts:Shift[];fallback?:{primary:string|null;backup:string|null;configured:boolean;timeout_minutes:number}}>({members:[],shifts:[]});
  const [note,setNote]=useState(''),[busy,setBusy]=useState(false);
  useEffect(()=>{let active=true;api('duty/shifts').then(v=>active&&setSchedule(v)).catch(e=>active&&setNote(String(e)));return()=>{active=false}},[]);
  return <section className="panel"><h2>值班与通知</h2><p>新告警按到站时间和等级匹配班次。主班未认领，到期通知升级接收人。</p>
    {schedule.fallback&&<details><summary>无人排班时通知 · {schedule.fallback.primary||'尚无接收人'}</summary>
      <p>{schedule.fallback.configured?'站点已指定接收人':'当前按本站管理员名单兜底'}。超时升级给 {schedule.fallback.backup||'尚未指定第二位成员'}。</p>
      <form onSubmit={async e=>{e.preventDefault();const data=new FormData(e.currentTarget);setBusy(true);try{
        await api('duty/fallback',{primary:data.get('primary'),backup:data.get('backup'),timeout_minutes:Number(data.get('minutes'))});
        setSchedule(await api('duty/shifts'));setNote('已保存无人排班通知规则');
      }catch(err){setNote(String(err));}finally{setBusy(false);}}}>
        {(['primary','backup'] as const).map(k=><label key={k}>{k==='primary'?'兜底负责人':'兜底升级接收人'}
          <select required name={k} defaultValue={schedule.fallback?.[k]||''}><option value="">选择成员</option>{schedule.members.map(n=><option key={n}>{n}</option>)}</select></label>)}
        <label>兜底升级时间（分钟）<input required type="number" name="minutes" min="1" max="1440" defaultValue={schedule.fallback.timeout_minutes}/></label>
        <button disabled={busy}>保存兜底规则</button></form></details>}
    {schedule.shifts.map(s=><p key={s.id}><b>{s.primary_member} → {s.backup}</b> · {s.severity} · {s.timeout/60} 分钟
      <small>{new Date(s.starts*1000).toLocaleString()} — {new Date(s.ends*1000).toLocaleString()}</small>{s.cancelled?'已撤销':s.ends>Date.now()/1000&&<button disabled={busy} onClick={async()=>{setBusy(true);try{await api('duty/shifts/'+s.id+'/cancel',{});setSchedule(await api('duty/shifts'));setNote('此班次已停止接收新告警，已有案件继续按原规则办理。')}catch(e){setNote(String(e))}finally{setBusy(false)}}}>停止向此班次分配新告警</button>}</p>)}
    <details><summary>新增值班安排</summary><form onSubmit={async e=>{e.preventDefault();setBusy(true);setNote('');try{
      const data=Object.fromEntries(new FormData(e.currentTarget));
      await api('duty/shifts',{...data,starts:new Date(String(data.starts)).toISOString(),ends:new Date(String(data.ends)).toISOString(),timeout_minutes:Number(data.timeout_minutes)});
      setSchedule(await api('duty/shifts'));setNote('已发布班次');
    }catch(err){setNote(String(err));}finally{setBusy(false);}}}>
    {['starts','ends'].map((k,i)=><label key={k}>{i?'下班时间':'上班时间'}<input type="datetime-local" name={k} required/></label>)}
    {['primary','backup'].map((k,i)=><label key={k}>{i?'升级接收人':'主班成员'}<select name={k} required defaultValue=""><option value="">选择成员</option>{schedule.members.map(n=><option key={n}>{n}</option>)}</select></label>)}
    <label>告警等级<input required name="severity" defaultValue="*"/></label>
    <label>无人认领后升级（分钟）<input required type="number" min="1" max="1440" name="timeout_minutes" defaultValue="10"/></label><button disabled={busy}>发布班次</button></form></details><output>{note}</output></section>;
}
