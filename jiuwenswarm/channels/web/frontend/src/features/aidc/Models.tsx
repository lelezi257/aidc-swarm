import React, { useEffect, useState } from 'react';

type Props = { manage:boolean; api: (path: string, data?: unknown) => Promise<any> };
type Profile = { id:number; label:string; model:string; endpoint:string; status:string; probe:string|null; is_default:boolean };
export function Models({api,manage}:Props) {
  const [profiles,setProfiles]=useState<Profile[]>([]);
  const [revision,setRevision]=useState(0);
  const [bootstrap,setBootstrap]=useState('');
  const [team,setTeam]=useState<{id:string;name:string;model:string}[]>([]);
  const [employee,setEmployee]=useState('');
  const [model,setModel]=useState('');
  useEffect(()=>{let live=true;api('team').then(rows=>{if(live)setTeam(rows);}).catch(e=>live&&setNotice(String(e)));
    return ()=>{live=false;};},[revision]);
  const [notice,setNotice]=useState('');
  const [pending,setPending]=useState(false);

  useEffect(()=>{let live=true;api('models').then(value=>{if(live){setProfiles(value.profiles);setBootstrap(value.bootstrap);}})
    .catch(e=>live&&setNotice(String(e)));return ()=>{live=false;};},[revision]);
  async function run(action:()=>Promise<void>) {
    setPending(true);setNotice('');
    try{await action();setRevision(v=>v+1);}catch(e){setNotice(String(e));}finally{setPending(false);}
  }
  return <article><h1>模型与凭据</h1>{bootstrap&&<p>部署预置模型 · {bootstrap}</p>}
    {profiles.map(p=><section key={p.id}><strong>{p.label}</strong> {p.is_default?'· 站点默认':''}
      <small>{p.model} · {p.endpoint}</small><p>{p.probe || '等待测试'}</p>
      {manage&&<><button disabled={pending} onClick={()=>run(async()=>{const result=await api('models/'+p.id+'/probe',{});setNotice(result.result);})}>测试工具调用</button>
      <button disabled={pending||p.probe!=='tool_call_ok'} onClick={()=>run(async()=>{await api('models/'+p.id+'/activate',{});})}>设为默认</button></>}</section>)}
    {team.length>0 && <section><h2>员工使用的模型</h2>
      {team.map(w=><p key={w.id}>{w.name} · {w.model}</p>)}
      {manage&&<><label>选择员工<select value={employee} onChange={e=>setEmployee(e.target.value)}><option value="">请选择</option>
        {team.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select></label>
      <label>切换到已启用的连接<select value={model} onChange={e=>setModel(e.target.value)}><option value="">请选择</option>
        {profiles.filter(p=>p.status==='active').map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select></label>
      <button disabled={pending||!model||!employee} onClick={()=>run(async()=>{
        const r=await api('team/'+employee+'/model/'+model,{});setNotice('已发布员工版本 '+r.version+'，新任务将使用此版本。');
      })}>发布新模型版本</button></>}</section>}
    {manage&&<><h2>添加连接</h2><form onSubmit={e=>{e.preventDefault();const form=e.currentTarget;
      const data=Object.fromEntries(new FormData(form));const secret=form.elements.namedItem('api_key') as HTMLInputElement;
      secret.value='';run(async()=>{await api('models',data);form.reset();setNotice('已保存，请测试此连接。');});}}>
      <label>显示名称<input required name="label" maxLength={100}/></label>
      <label>模型 ID<input required name="model" maxLength={150}/></label>
      <label>OpenAI 兼容端点<input type="url" required name="endpoint" placeholder="https://模型服务/v1"/></label>
      <label>API Key<input required name="api_key" type="password" autoComplete="new-password"/></label>
      <button disabled={pending}>保存连接</button></form></>}<p role="status">{notice}</p></article>;
}
