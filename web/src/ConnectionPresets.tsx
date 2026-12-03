import React,{useEffect,useState} from 'react';
import type {Worker} from './WorkerRole';

type Api=(path:string,body?:unknown)=>Promise<any>;
type Preset={kind:string;title:string;candidates:string[]};

export function ConnectionPresets({api,onInstalled,refresh}:{api:Api;onInstalled:()=>void;refresh:number}){
  const [presets,setPresets]=useState<Preset[]>([]),[team,setTeam]=useState<Worker[]>([]);
  const [kind,setKind]=useState(''),[candidate,setCandidate]=useState(''),[name,setName]=useState('');
  const [employee,setEmployee]=useState(''),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
  const [preview,setPreview]=useState<{approved:string;checked:{tool:string;scope:string}[]}>();
  useEffect(()=>{
    let live=true;
    Promise.all([api('site/connection-presets'),api('team')]).then(([items,employees])=>{
      if(live){setPresets(items);setTeam(employees.filter((w:Worker)=>!w.chief&&w.enabled&&w.version));}
    }).catch(error=>{if(live)setMessage(String(error));});
    return()=>{live=false};
  },[refresh]);
  async function apply(publish:boolean){
    setMessage('');setBusy(true);
    try{
      const result=await api('site/connection-presets/apply',{kind,candidate,name,employee,approved:publish?preview?.approved:null});
      if(publish){setPreview(undefined);setMessage('只读连接已发布');onInstalled();}else setPreview(result);
    }catch(e){setMessage(String(e));}finally{setBusy(false);}
  }
  return <details className="panel"><summary>附加只读连接</summary>
    <label>连接类型<select value={kind} onChange={e=>{setKind(e.target.value);setCandidate('');setPreview(undefined)}}>
      <option value="">请选择</option>{presets.map(p=><option key={p.kind} value={p.kind}>{p.title}</option>)}
    </select></label>
    {kind&&<><label>本站候选<select value={candidate} onChange={e=>{setCandidate(e.target.value);setPreview(undefined)}}>
      <option value="">请选择</option>{presets.find(p=>p.kind===kind)?.candidates.map(s=><option key={s}>{s}</option>)}
    </select></label>
    <label>发布名称<input value={name} onChange={e=>{setName(e.target.value);setPreview(undefined)}}/></label>
    <label>授权专项员工<select value={employee} onChange={e=>{setEmployee(e.target.value);setPreview(undefined)}}>
      <option value="">请选择</option>{team.map(worker=><option key={worker.id} value={worker.id}>{worker.name}</option>)}
    </select></label>
    <button disabled={busy||!candidate||!name||!employee} onClick={()=>apply(false)}>验证实际读取</button></>}
    {preview&&<><ul>{preview.checked.map(x=><li key={x.tool+x.scope}>{x.tool} · {x.scope}</li>)}</ul>
      <button disabled={busy} onClick={()=>apply(true)}>发布只读连接</button></>}
    <output>{message}</output>
  </details>;
}
