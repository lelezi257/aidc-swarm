import React,{useState} from 'react';

export type Worker={id:string;name:string;specialty:string;version?:string;chief:boolean;enabled:boolean;revision:number;unpublished:boolean};
type Props={worker:Worker;manage:boolean;save:(path:string,body:unknown)=>Promise<unknown>};

export function WorkerRole({worker:w,manage,save}:Props){
  const [name,setName]=useState(w.name),[specialty,setSpecialty]=useState(w.specialty);
  const [revision,setRevision]=useState(w.revision),[busy,setBusy]=useState(false),[note,setNote]=useState('');
  async function submit(path:string,body:unknown){
    setBusy(true);
    try{await save('team/'+w.id+'/'+path,body);setNote('已保存');}
    catch(e){setNote(String(e));}finally{setBusy(false);}
  }
  return <section><b>{w.name}</b><p>{w.specialty || '总控接收和分派任务'}</p>
    <small>{w.version} · {w.chief?'统一任务入口':w.enabled?'参与新案派工':'已停用'}{w.unpublished?' · 有未发布配置':''}</small>
    {manage&&!w.chief&&<details onToggle={e=>{if(e.currentTarget.open){setName(w.name);setSpecialty(w.specialty);setRevision(w.revision);setNote('');}}}>
      <summary>管理员工</summary>
      <label>员工名称<input value={name} onChange={e=>setName(e.target.value)}/></label>
      <label>调查职责<textarea value={specialty} onChange={e=>setSpecialty(e.target.value)}/></label>
      <button disabled={busy||!name.trim()||!specialty.trim()||revision!==w.revision} onClick={()=>submit('role',{name,specialty,revision})}>发布职责变更</button>
      <button disabled={busy} onClick={()=>submit('availability?enabled='+!w.enabled,{})}>{w.enabled?'停用员工':'启用员工'}</button>
      {revision!==w.revision&&<small>角色已更新，重新打开可编辑最新版本。</small>}<output>{note}</output>
    </details>}</section>;
}
