import React,{useState} from 'react';

export type Worker={id:string;name:string;specialty:string;version?:string;chief:boolean;enabled:boolean;revision:number;unpublished:boolean};
type Props={worker:Worker;manage:boolean;save:(path:string,body:unknown)=>Promise<unknown>};

export function WorkerRole({worker:w,manage,save}:Props){
  const [draft,setDraft]=useState<Worker>(),[busy,setBusy]=useState(false),[note,setNote]=useState('');
  async function submit(path:string,body:unknown){
    setBusy(true);
    try{await save('team/'+w.id+'/'+path,body);setNote('已保存');}
    catch(e){setNote(String(e));}finally{setBusy(false);}
  }
  return <section><b>{w.name}</b><p>{w.specialty || '总控接收和分派任务'}</p>
    <small>{w.version} · {w.chief?'统一任务入口':w.enabled?'参与新案派工':'已停用'}{w.unpublished?' · 有未发布配置':''}</small>
    {manage&&!w.chief&&<><button aria-expanded={Boolean(draft)} onClick={()=>{setDraft(draft?undefined:w);setNote('');}}>管理员工</button>
      {draft&&<form onSubmit={e=>{
        e.preventDefault();
        const data=new FormData(e.currentTarget);
        submit('role',{name:data.get('name'),specialty:data.get('specialty'),revision:draft.revision});
      }}>
        <label>员工名称<input name="name" required maxLength={80} defaultValue={draft.name}/></label>
        <label>调查职责<textarea name="specialty" required maxLength={1000} defaultValue={draft.specialty}/></label>
        <button disabled={busy||draft.revision!==w.revision}>发布职责变更</button>
        <button type="button" disabled={busy} onClick={()=>submit('availability?enabled='+!w.enabled,{})}>{w.enabled?'停用员工':'启用员工'}</button>
        {draft.revision!==w.revision&&<small>角色已更新，重新打开可编辑最新版本。</small>}<output>{note}</output>
      </form>}</>}</section>;
}
