import React,{useEffect,useState} from 'react';
type Api=(path:string,body?:unknown)=>Promise<any>;
type Doc={ref:string;kind:string;name:string;summary:string;source:string};
const t=(zh:string,en:string)=>document.documentElement.lang==='en'?en:zh;
type Starter={id:string;kind:string;title:string;summary:string;body:string;source:string};
type Selection={version:string;revision:number;refs:string[];unpublished:boolean};
function Original({doc,older,api}:{doc:Doc;older:Doc[];api:Api}){
  const [show,setShow]=useState(false),[previous,pick]=useState('');
  const [content,setContent]=useState(''),[error,setError]=useState('');
  useEffect(()=>{
    if(!show)return;
    let live=true;setContent('');setError('');
    api('library/'+encodeURIComponent(doc.ref)+(previous?'?'+new URLSearchParams({previous}):''))
      .then(data=>{if(live)setContent(previous?data.changes:data.document);}).catch(e=>{if(live)setError(String(e));});
    return ()=>{live=false;};
  },[show,previous,doc.ref]);
  return <details onToggle={e=>setShow(e.currentTarget.open)}><summary>{t('查看原文与版本差异','Original document and changes')}</summary>
    {older.length>0&&<label>{t('对照版本','Compare with')}<select value={previous} onChange={e=>pick(e.target.value)}>
      <option value="">{t('只看当前原文','Show original')}</option>{older.map(v=><option key={v.ref} value={v.ref}>{v.ref}</option>)}</select></label>}
    {error?<output>{error}</output>:<pre>{content}</pre>}</details>;
}
export function Library({api,token,manage}:{api:Api;token:string;manage:boolean}){
  const [starter,setStarter]=useState<Starter[]>([]);
  useEffect(()=>{let live=true;api('site/starter-assets').then(v=>live&&setStarter(v)).catch(e=>live&&setError(String(e)));return()=>{live=false;};},[]);
  const [docs,setDocs]=useState<Doc[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [agents,setAgents]=useState<{id:string;name:string}[]>([]),[agent,setAgent]=useState(''),[selected,setSelected]=useState<string[]>([]);
  const [binding,setBinding]=useState<Selection>(),[refresh,setRefresh]=useState(0);
  useEffect(()=>{
    setBinding(undefined);setSelected([]);if(!agent)return;
    let live=true;
    api('team/'+encodeURIComponent(agent)+'/experience').then((v:Selection)=>{if(live){setBinding(v);setSelected(v.refs);}})
      .catch(e=>{if(live)setError(String(e));});
    return ()=>{live=false;};
  },[agent,refresh]);
  useEffect(()=>{let live=true;api('team').then(v=>{if(live)setAgents(v);}).catch(e=>live&&setError(String(e)));return()=>{live=false;};},[]);
  useEffect(()=>{let live=true;api('library').then(v=>live&&setDocs(v)).catch(e=>live&&setError(String(e)));return()=>{live=false;};},[]);
  return <article><h1>Skill 与知识</h1>{starter.length>0&&<section><h2>内置资产</h2>
    {starter.map(d=><details key={d.id}><summary>{d.title} · {d.kind==='skill'?'Skill':'知识'}</summary>
      <p>{d.summary}</p><pre>{d.body}</pre><small>{d.source}</small></details>)}</section>}
    <h2>本站已发布</h2>{docs.map((d,i)=><section key={d.ref}><b>{d.name}</b><small>{d.kind} · {d.ref}</small><p>{d.summary}</p><small>来源 · {d.source}</small>{manage&&<Original doc={d} older={docs.slice(i+1).filter(v=>v.kind===d.kind&&v.name===d.name)} api={api}/>}</section>)}
    {manage&&<><h2>发布员工的经验选择</h2><label>员工<select value={agent} disabled={busy} onChange={e=>{setBinding(undefined);setError('');setAgent(e.target.value);setSelected([]);}}><option value="">选择员工</option>{agents.map(a=><option value={a.id} key={a.id}>{a.name}</option>)}</select></label>
    {binding&&<p>{t('已发布员工版本','Published employee version')} · {binding.version}
      {binding.unpublished&&<> · {t('存在未发布的配置','Unpublished settings exist')}</>}</p>}
    {docs.map(d=><label key={d.ref}><input style={{width:'auto'}} type="checkbox" disabled={!binding||busy} checked={selected.includes(d.ref)} onChange={e=>setSelected(e.target.checked?[...selected,d.ref]:selected.filter(r=>r!==d.ref))}/>{d.name} · {d.kind} · {d.ref.slice(-19)}</label>)}
    <button disabled={busy||!agent} onClick={()=>setRefresh(r=>r+1)}>{t('重新载入员工配置','Reload employee settings')}</button>
    <button disabled={busy||!binding||(!binding.unpublished && binding.refs.length===selected.length && selected.every(v=>binding.refs.includes(v)))} onClick={async()=>{if(!binding)return;setBusy(true);try{const r=await fetch('/api/team/'+agent+'/experience?revision='+binding.revision,{method:'PUT',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(selected)});if(!r.ok)throw Error((await r.json()).detail||String(r.status));const current=await r.json();setBinding(current);setSelected(current.refs);setError('员工已发布 '+current.version);}catch(e){setError(String(e));}finally{setBusy(false);}}}>用所选经验发布新版本</button>
    <h2>发布经验版本</h2><form onSubmit={async e=>{e.preventDefault();const f=e.currentTarget;setBusy(true);setError('');
      try{await api('library',Object.fromEntries(new FormData(f)));setDocs(await api('library'));f.reset();}catch(e){setError(String(e));}finally{setBusy(false);}}}>
    <label>类型<select name="kind"><option value="skill">排查步骤 · Skill</option><option value="memory">现场记忆 · Memory</option></select></label>
    <label>名称<input name="name" required pattern="[a-z][a-z0-9-]{0,47}" placeholder="storage-read-latency"/></label>
    <label>适用条件与摘要<input name="summary" required/></label><label>来源工单或手册<input name="source" required/></label>
    <label>正文<textarea name="body" required/></label><button disabled={busy}>发布版本</button></form></>}<output>{error}</output></article>
}
