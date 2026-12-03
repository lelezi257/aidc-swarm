import React, {useEffect, useState} from 'react';

type Api = (path:string, body?:unknown)=>Promise<any>;
type Draft = {name:string; candidate:string; url:string; token:string; namespace:string;
  service:string; alert_source:string; alert_name:string; enable_actions:boolean};
type Catalog = {title:string; version:string; candidates:{name:string;scope:string}[]; sources:string[]; installed:string[]};
type Preview = {approved:string;scope:string;workload:{ready_replicas:number;desired_replicas:number};
  missing:string[];documents:{kind:string;title:string}[];operations:{name:string;method:string;kind:string}[]};

const initial:Draft = {name:'inference-ops',candidate:'',url:'',token:'',namespace:'',service:'',
  alert_source:'',alert_name:'InferenceRequestFailed',enable_actions:false};

export function SitePacks({api, select, onInstalled}:{api:Api;select:(caseId:string)=>void;onInstalled:()=>void}) {
  const [catalog,setCatalog]=useState<Catalog>();
  const [draft,setDraft]=useState(initial),[preview,setPreview]=useState<Preview>();
  const [installed,setInstalled]=useState(''),[question,setQuestion]=useState('请调查所选推理服务的当前健康状态，说明证据和仍待核实的事项。');
  const [busy,setBusy]=useState(false),[message,setMessage]=useState('');
  const [status,setStatus]=useState<{alert_case?:string;notification?:{state:string}}>();
  useEffect(()=>{
    let live=true;
    api('site/packs').then((value:Catalog)=>{
      if(!live)return;
      setCatalog(value);
      setDraft(current=>({...current,candidate:value.candidates[0]?.name||'',alert_source:value.sources[0]||''}));
    }).catch(error=>{if(live)setMessage(String(error));});
    return()=>{live=false;};
  },[]);
  function edit(patch:Partial<Draft>){
    setDraft(current=>({...current,...patch}));setPreview(undefined);setMessage('');
  }
  async function run(task:()=>Promise<void>){
    setBusy(true);setMessage('');
    try{await task();}catch(error){setMessage(String(error));}finally{setBusy(false);}
  }
  const settings={...draft,url:draft.candidate?'':draft.url,token:draft.candidate?'':draft.token};
  return <section className="panel" aria-labelledby="site-packs-title">
    <h2 id="site-packs-title">接入我的环境</h2>
    {catalog&&<><h3>{catalog.title} <small>v{catalog.version}</small></h3>
      <p>安装现场调查和独立复验员工、排查 Skill 与参考知识。发布前核对实际工作负载及授权。</p>
      <fieldset disabled={busy}>
        <label>接入名称<input value={draft.name} onChange={e=>edit({name:e.target.value})}/></label>
        <label>现场连接<select aria-label="现场连接" value={draft.candidate} onChange={e=>edit({candidate:e.target.value,enable_actions:false})}>
          {!catalog.candidates.length&&<option value="">填写受信任的 MCP 地址</option>}
          {catalog.candidates.map(row=><option key={row.name} value={row.name}>{row.scope} · {row.name}</option>)}
          {!!catalog.candidates.length&&<option value="">填写受信任的 MCP 地址</option>}
        </select></label>
        {!draft.candidate&&<>
          <label>MCP 服务地址<input type="url" value={draft.url} onChange={e=>edit({url:e.target.value})}/></label>
          <label>凭据引用<input value={draft.token} placeholder="AIDC_PACK_TOKEN_…" onChange={e=>edit({token:e.target.value})}/></label>
          <label>命名空间<input value={draft.namespace} onChange={e=>edit({namespace:e.target.value})}/></label>
          <label>服务及工作负载名<input value={draft.service} onChange={e=>edit({service:e.target.value})}/></label>
          <label>本站告警来源<select value={draft.alert_source} onChange={e=>edit({alert_source:e.target.value})}>
            <option value="">选择来源</option>
            {catalog.sources.map(source=><option key={source}>{source}</option>)}
          </select></label>
          <label>告警名<input value={draft.alert_name} onChange={e=>edit({alert_name:e.target.value})}/></label>
        </>}
        {draft.candidate&&<label><input type="checkbox" checked={draft.enable_actions} onChange={e=>edit({enable_actions:e.target.checked})}/> 发布候选连接中需人工批准的固定恢复动作</label>}
        <button disabled={busy} onClick={()=>run(async()=>setPreview(await api('site/packs/prepare',settings)))}>检查现场与安装内容</button>
      </fieldset>
      {preview&&<section aria-label="接入预览">
        <h3>已读取 {preview.scope}</h3>
        <p>就绪副本 {preview.workload.ready_replicas} / {preview.workload.desired_replicas} · 告警和通知等待现场测试</p>
        {!!preview.missing?.length&&<p>可以开展工作负载调查。当前未接入 {preview.missing.join('、')}。</p>}
        <ul>{preview.documents.map(doc=><li key={doc.title}>{doc.kind==='skill'?'Skill':'知识'} · {doc.title}</li>)}</ul>
        <ul>{preview.operations.map(op=><li key={op.kind+op.name}>{op.kind==='reads'?'只读':'需人工批准'} · {op.method}</li>)}</ul>
        <button disabled={busy} onClick={()=>run(async()=>{
          const result=await api('site/packs/install',{...settings,approved:preview.approved});
          setInstalled(result.name);setPreview(undefined);setMessage('员工、经验和现场连接已发布');onInstalled();
        })}>发布能力包</button>
      </section>}
      {(installed||catalog.installed.length>0)&&<section>
        <h3>问 HyperAgent</h3>
        <label>已安装的接入<select value={installed||catalog.installed[0]} onChange={e=>{setInstalled(e.target.value);setStatus(undefined);}}>
          {[...new Set([...catalog.installed,...(installed?[installed]:[])])].map(name=><option key={name}>{name}</option>)}
        </select></label>
        <button disabled={busy} onClick={()=>run(async()=>setStatus(await api('site/packs/'+encodeURIComponent(installed||catalog.installed[0])+'/status')))}>核对告警和通知</button>
        {status&&<p>{status.alert_case?<button onClick={()=>select(status.alert_case!)}>打开已接收的告警</button>:'尚未收到匹配的真实告警'}
          {status.notification&&<small>通知 · {({inbox_only:'已进站内收件箱',submitted:'已提交渠道',delivered:'已送达',queued:'等待发送'} as Record<string,string>)[status.notification.state]||status.notification.state}</small>}</p>}
        <label>第一条现场调查<textarea value={question} onChange={e=>setQuestion(e.target.value)}/></label>
        <button disabled={busy||!question.trim()} onClick={()=>run(async()=>{
          const result=await api('site/packs/'+encodeURIComponent(installed||catalog.installed[0])+'/trial',
            {key:crypto.randomUUID(),text:question});select(result.id);
        })}>交给 HyperAgent 调查</button>
      </section>}
    </>}
    <output role="status">{message}</output>
  </section>;
}
