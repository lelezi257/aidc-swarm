import {ModelDialog} from '../upstream/features/settings/modules/models/ModelDialog';
const capability={options:[],recommended:null};
const catalog={custom_api:[],coding_plan:[],token_plan:[],reasoning:{protocol_defaults:{openai:capability,anthropic:capability},model_fallbacks:[]}};
import React, { useEffect, useState } from 'react';

type Props = { manage:boolean; api: (path: string, data?: unknown) => Promise<any> };
type Profile = { id:number; label:string; model:string; endpoint:string; status:string; probe:string|null; is_default:boolean };
export function Models({api,manage}:Props) {
  const [editing,setEditing]=useState<Profile>();
  const asEntry=(p:Profile)=>({model_name:p.model,alias:p.label,model_id:String(p.id),model_provider:'OpenAI',
    api_base:p.endpoint,api_key:'',has_api_key:true,is_default:p.is_default});
  const snapshot=React.useMemo(()=>editing ? asEntry(editing) : undefined,[editing]);
  const [dialog,setDialog]=useState(false);
  const [profiles,setProfiles]=useState<Profile[]>([]);
  const [revision,setRevision]=useState(0);
  const [bootstrap,setBootstrap]=useState('');
  const [team,setTeam]=useState<{id:string;name:string;model:string}[]>([]);
  const [employee,setEmployee]=useState('');
  const [model,setModel]=useState('');
  useEffect(()=>{let live=true;api('team').then(rows=>{if(live)setTeam(rows);}).catch(e=>live&&setNotice(String(e)));
    return ()=>{live=false;};},[revision]);
  const [notice,setNotice]=useState('');
  const [rotating,setRotating]=useState<number|null>(null),[newKey,setNewKey]=useState('');
  const [pending,setPending]=useState(false);

  useEffect(()=>{let live=true;api('models').then(value=>{if(live){setProfiles(value.profiles);setBootstrap(value.bootstrap);}})
    .catch(e=>live&&setNotice(String(e)));return ()=>{live=false;};},[revision]);
  async function run(action:()=>Promise<void>) {
    setPending(true);setNotice('');
    try{await action();setRevision(v=>v+1);}catch(e){setNotice(String(e));}finally{setPending(false);}
  }
  return <article>{bootstrap&&<p>部署预置模型 · {bootstrap}</p>}
    {profiles.map(p=><section key={p.id}><strong>{p.label}</strong> {p.is_default?'· 站点默认':''}
      <small>{p.model} · {p.endpoint}</small><p>{p.probe || '等待测试'}</p>
      {manage&&<><button disabled={pending} onClick={()=>run(async()=>{const result=await api('models/'+p.id+'/probe',{});setNotice(result.result);})}>测试工具调用</button>
      <button disabled={pending||p.probe!=='tool_call_ok'} onClick={()=>run(async()=>{await api('models/'+p.id+'/activate',{});})}>设为默认</button>
      <button disabled={pending} onClick={()=>{setEditing(p);setDialog(true)}}>编辑为新版本</button>
      {p.status==='active'&&<button disabled={pending} onClick={()=>{setRotating(p.id);setNewKey('');}}>轮换 API Key</button>}
      {rotating===p.id&&<form onSubmit={e=>{e.preventDefault();void run(async()=>{
        const result=await api('models/'+p.id+'/credential',{api_key:newKey});
        setNotice(result.ok?'新凭据已生效':result.result);if(result.ok){setNewKey('');setRotating(null);}
      });}}><label>新 API Key<input type="password" autoComplete="off" required value={newKey}
        onChange={e=>setNewKey(e.target.value)}/></label><button disabled={pending||!newKey.trim()}>测试并轮换</button>
        <button type="button" onClick={()=>{setNewKey('');setRotating(null);}}>取消</button></form>}
      {p.status==='draft'&&<button disabled={pending} onClick={()=>run(async()=>{await api('models/'+p.id+'/discard',{});})}>移除草稿</button>}</>}</section>)}
    {team.length>0 && <section><h2>员工使用的模型</h2>
      {team.map(w=><p key={w.id}>{w.name} · {w.model}</p>)}
      {manage&&<><label>选择员工<select value={employee} onChange={e=>setEmployee(e.target.value)}><option value="">请选择</option>
        {team.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></label>
      <label>切换到已启用的连接<select value={model} onChange={e=>setModel(e.target.value)}><option value="">请选择</option>
        {profiles.filter(p=>p.status==='active').map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select></label>
      <button disabled={pending||!model||!employee} onClick={()=>run(async()=>{
        const r=await api('team/'+employee+'/model/'+model,{});setNotice('已发布员工版本 '+r.version+'，新任务将使用此版本。');
      })}>发布新模型版本</button></>}</section>}
    {manage&&<button onClick={()=>{setEditing(undefined);setDialog(true)}}>添加模型连接</button>}
    {dialog&&<ModelDialog catalog={catalog} catalogLoading={false} catalogError="" saving={false}
      model={snapshot} models={profiles.map(asEntry)}
      onClose={()=>setDialog(false)} onRetryCatalog={()=>{}} onSave={async entry=>{
        await api(editing?'models/'+editing.id+'/revisions':'models',{label:entry.alias,model:entry.model_name,endpoint:entry.api_base,api_key:entry.api_key});
        setRevision(v=>v+1);setNotice('已保存模型连接。通过工具调用测试后可以启用。');
      }}/>}<p role="status">{notice}</p></article>;
}
