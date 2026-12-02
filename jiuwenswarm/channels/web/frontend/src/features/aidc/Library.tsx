import React,{useEffect,useState} from 'react';
type Api=(path:string,body?:unknown)=>Promise<any>;
type Doc={ref:string;kind:string;name:string;summary:string;source:string};
export function Library({api,token,manage}:{api:Api;token:string;manage:boolean}){
  const [docs,setDocs]=useState<Doc[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [agents,setAgents]=useState<{id:string;name:string}[]>([]),[agent,setAgent]=useState(''),[selected,setSelected]=useState<string[]>([]);
  useEffect(()=>{let live=true;api('team').then(v=>{if(live)setAgents(v);}).catch(e=>live&&setError(String(e)));return()=>{live=false;};},[]);
  useEffect(()=>{let live=true;api('library').then(v=>live&&setDocs(v)).catch(e=>live&&setError(String(e)));return()=>{live=false;};},[]);
  return <article><h1>Skill 与知识</h1>{docs.map(d=><section key={d.ref}><b>{d.name}</b><small>{d.kind} · {d.ref}</small><p>{d.summary}</p><small>来源 · {d.source}</small></section>)}
    {manage&&<><h2>发布员工的经验选择</h2><label>员工<select value={agent} onChange={e=>{setAgent(e.target.value);setSelected([]);}}><option value="">选择员工</option>{agents.map(a=><option value={a.id} key={a.id}>{a.name}</option>)}</select></label>
    {docs.map(d=><label key={d.ref}><input style={{width:'auto'}} type="checkbox" checked={selected.includes(d.ref)} onChange={e=>setSelected(e.target.checked?[...selected,d.ref]:selected.filter(r=>r!==d.ref))}/>{d.name} · {d.kind}</label>)}
    <button disabled={busy||!agent} onClick={async()=>{setBusy(true);try{const r=await fetch('/api/team/'+agent+'/experience',{method:'PUT',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(selected)});if(!r.ok)throw Error(String(r.status));setError('员工已发布 '+(await r.json()).version);}catch(e){setError(String(e));}finally{setBusy(false);}}}>用所选经验发布新版本</button>
    <h2>发布经验版本</h2><form onSubmit={async e=>{e.preventDefault();const f=e.currentTarget;setBusy(true);setError('');
      try{await api('library',Object.fromEntries(new FormData(f)));setDocs(await api('library'));f.reset();}catch(e){setError(String(e));}finally{setBusy(false);}}}>
    <label>类型<select name="kind"><option value="skill">排查步骤 · Skill</option><option value="memory">现场记忆 · Memory</option></select></label>
    <label>名称<input name="name" required pattern="[a-z][a-z0-9-]{0,47}" placeholder="storage-read-latency"/></label>
    <label>适用条件与摘要<input name="summary" required/></label><label>来源工单或手册<input name="source" required/></label>
    <label>正文<textarea name="body" required/></label><button disabled={busy}>发布版本</button></form></>}<output>{error}</output></article>
}
