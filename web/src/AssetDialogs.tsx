import React,{useEffect,useRef,useState} from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {FileUp,X} from 'lucide-react';

export type AssetKind='skill'|'memory';
export type Content={kind:AssetKind;name:string;title:string;summary:string;source:string;scope:string;tags:string[];requires:string[];body:string;files:Record<string,string>};
export type Version={ref:string;number:number;source:string};
export type Use={agent:string;name:string;version:string;refs:string[];pending:string[]};
export type Asset=Omit<Content,'body'|'files'>&{id:string;origin:'builtin'|'site'|'case'|'import';archived:boolean;has_draft:boolean;latest:string|null;version:number;builtin_version:string|null;revision:string};
export type Detail=Asset&Partial<Pick<Content,'body'|'files'>>&{versions:Version[];usages?:Use[];missing_requires?:string[]};
export type Api=(path:string,body?:unknown)=>Promise<any>;
export const typeName=(kind:AssetKind)=>kind==='skill'?'Skill':'知识';
export const assetName=(item:Pick<Content,'name'|'title'>)=>item.title||item.name;
export const assetStatus=(item:Asset)=>item.archived?'已归档':item.has_draft?'待发布':item.latest?'已发布':'可安装';
export const originLabel={builtin:'内置',site:'本站创建',case:'工单沉淀',import:'文件导入'};
const template={skill:'# 适用条件\n\n# 排查步骤\n\n# 验收方法\n',memory:'# 已知事实\n\n# 适用环境\n\n# 证据与复核日期\n'};
const newContent:Content={kind:'skill',name:'',title:'',summary:'',source:'本站编写',scope:'',tags:[],requires:[],body:template.skill,files:{}};
const participants=(value:string)=>value.split(/[,，\n]/).map(t=>t.trim()).filter(Boolean);
export const keyOf=(kind:AssetKind,name:string)=>kind+':'+name;

export function AssetBody({body}:{body:string}){
  return <div className="asset-markdown"><Markdown skipHtml remarkPlugins={[remarkGfm]}
    components={{img:({alt})=><span>{alt}</span>,a:({href,children})=><a href={href} target="_blank" rel="noopener noreferrer">{children}</a>}}>{body}</Markdown></div>;
}

export function AssetDialog({title,close,children}:{title:string;close:()=>void;children:React.ReactNode}){
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const dialog=ref.current;dialog?.showModal();return()=>dialog?.close();},[]);
  return <dialog ref={ref} className="asset-dialog" aria-labelledby="asset-dialog-title" onCancel={e=>{e.preventDefault();close();}}>
    <header><h2 id="asset-dialog-title">{title}</h2><button className="quiet" onClick={close} aria-label="关闭"><X size={16}/></button></header>{children}
  </dialog>;
}

function fromDetail(detail:Detail):Content{
  const {kind,name,title,summary,source,scope,tags,requires,body='',files={}}=detail;
  return {kind,name,title,summary,source,scope,tags,requires,body,files};
}

export function AssetEditor({existing,mode,api,onSaved}:{existing?:Detail;mode:'new'|'edit'|'copy';api:Api;onSaved:(key:string,message:string)=>void}){
  const [value,setValue]=useState(()=>existing?fromDetail(existing):newContent);
  const [tags,setTags]=useState(value.tags.join('，')),[requires,setRequires]=useState(value.requires.join('，'));
  const [preview,setPreview]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  function update<K extends keyof Content>(key:K,v:Content[K]){setValue(old=>({...old,[key]:v}));}
  return <form onSubmit={async e=>{
    e.preventDefault();setBusy(true);setError('');
    try {const data=await api('experience/drafts',{asset:{...value,tags:participants(tags),requires:participants(requires)},revision:mode==='edit'?existing?.revision:null});
      onSaved(data.id,'草稿已保存');}catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }}><fieldset disabled={busy}><div className="asset-fields">
    <label>类型<select value={value.kind} disabled={mode!=='new'} onChange={e=>{const kind=e.target.value as AssetKind;setValue(old=>({...old,kind,body:old.body===template[old.kind]?template[kind]:old.body}));}}><option value="skill">Skill</option><option value="memory">知识</option></select></label>
    <label>显示名称<input required value={value.title} maxLength={120} onChange={e=>update('title',e.target.value)}/></label>
    <label>短标识<input required value={mode==='copy'&&existing?.name===value.name?'':value.name} disabled={mode==='edit'} pattern="[a-z][a-z0-9\-]{0,47}" maxLength={48} placeholder="例如 storage-slow-read" onChange={e=>update('name',e.target.value)}/></label>
    <label>来源<input required value={value.source} maxLength={1000} readOnly={mode==='edit'&&existing?.origin==='case'} onChange={e=>update('source',e.target.value)}/></label>
    <label>适用范围<input value={value.scope} maxLength={1500} placeholder="例如 共享存储卷读延迟异常" onChange={e=>update('scope',e.target.value)}/></label>
    <label>标签<input value={tags} placeholder="用逗号分隔" onChange={e=>setTags(e.target.value)}/></label>
  </div><label>依赖连接器<input value={requires} placeholder="填写站点中的连接器名称，以逗号分隔" onChange={e=>setRequires(e.target.value)}/></label>
  <label>摘要<input required value={value.summary} maxLength={1500} onChange={e=>update('summary',e.target.value)}/></label>
  <label>正文<textarea aria-label="正文" required rows={8} maxLength={96000} value={value.body} onChange={e=>update('body',e.target.value)}/></label>
  {!!Object.keys(value.files).length&&<details><summary>随包参考文件 · {Object.keys(value.files).length}</summary>{Object.keys(value.files).map(name=><p key={name}><code>{name}</code></p>)}</details>}
  <div className="asset-actions"><button type="button" aria-pressed={preview} onClick={()=>setPreview(v=>!v)}>{preview?'收起预览':'预览正文'}</button><button type="submit" className="primary">保存草稿</button></div>
  {preview&&<AssetBody body={value.body}/>}</fieldset>{error&&<p className="asset-error" role="alert">{error}</p>}</form>;
}

type ImportAction='new'|'version'|'copy'|'skip';
type Preview={asset:Content;status:'new'|'conflict'|'duplicate'|'copy_only';revision:string|null};
const actionsByStatus:Record<Preview['status'],ImportAction[]>={new:['new','skip'],conflict:['skip','version','copy'],duplicate:['skip','copy'],copy_only:['skip','copy']};
const previewLabel={new:'可导入',conflict:'同名，内容不同',duplicate:'内容已存在',copy_only:'可另存副本'};
const actionLabel={new:'新建草稿',version:'作为新版本草稿',copy:'另存副本',skip:'跳过'};

async function upload(file:File){
  const bytes=new Uint8Array(await file.arrayBuffer());let chars='';
  for(let offset=0;offset<bytes.length;offset+=8192)chars+=String.fromCharCode(...bytes.subarray(offset,offset+8192));
  return {name:file.name,content:btoa(chars)};
}

export function AssetImport({api,onSaved}:{api:Api;onSaved:(key:string,message:string)=>void}){
  const [rows,setRows]=useState<Preview[]>([]),[choices,setChoices]=useState<ImportAction[]>([]);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  return <><label className="asset-pick"><FileUp size={23}/><b>选择 Markdown 或 ZIP 资产包</b><small>可以多选，先预览再保存为草稿。</small>
    <input type="file" accept=".md,.markdown,.zip" aria-label="选择 Markdown 或 ZIP 资产包" multiple disabled={busy} onChange={async e=>{
      const files=Array.from(e.currentTarget.files||[]);e.currentTarget.value='';if(!files.length)return;
      setRows([]);setChoices([]);setError('');setBusy(true);
      try{
        if(files.length>40||files.reduce((n,file)=>n+file.size,0)>4*1024*1024)throw Error('每次最多 40 个文件、合计 4 MiB');
        const preview:Preview[]=await api('experience/import/preview',{files:await Promise.all(files.map(upload))});
        setRows(preview);setChoices(preview.map(row=>row.status==='new'?'new':'skip'));
      }catch(e){setError((e as Error).message);}finally{setBusy(false);}
    }}/></label>
    {rows.map((row,i)=><div key={keyOf(row.asset.kind,row.asset.name)} className="asset-import-row"><div><strong>{assetName(row.asset)}</strong>
      <small>{typeName(row.asset.kind)} · {previewLabel[row.status]}{Object.keys(row.asset.files).length>0&&` · ${Object.keys(row.asset.files).length} 个参考文件`}</small>
      <details><summary>查看导入内容</summary><AssetBody body={row.asset.body}/></details></div>
      <select aria-label={`${assetName(row.asset)} 导入方式`} value={choices[i]} disabled={busy} onChange={e=>setChoices(values=>values.map((v,j)=>i===j?e.target.value as ImportAction:v))}>
        {actionsByStatus[row.status].map(action=><option key={action} value={action}>{actionLabel[action]}</option>)}</select></div>)}
    {rows.length>0&&<div className="asset-actions"><button className="primary" disabled={busy||choices.every(v=>v==='skip')} onClick={async()=>{
      setBusy(true);setError('');try{const saved:Asset[]=await api('experience/import',{entries:rows.map((row,i)=>({asset:row.asset,revision:row.revision,action:choices[i]}))});
        onSaved(saved[0]?.id||'',`导入 ${saved.length} 份草稿`);}catch(e){setError((e as Error).message);}finally{setBusy(false);}
    }}>导入为草稿</button></div>}
    {error&&<p className="asset-error" role="alert">{error}</p>}</>;
}

type Employee={id:string;name:string;version:string;enabled:boolean};
type Binding={refs:string[];revision:number;version:string;unpublished:boolean;only_asset_draft?:boolean};
export function AssetAssignment({item,api,token,onSaved}:{item:Detail;api:Api;token:string;onSaved:(key:string,message:string)=>void}){
  const [team,setTeam]=useState<Employee[]>([]),[selected,setSelected]=useState('');
  const [ref,setRef]=useState(item.latest||''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  useEffect(()=>{let live=true;api('team').then(v=>{if(live)setTeam(v);}).catch(e=>{if(live)setError(String(e));});return()=>{live=false;};},[]);
  const use=item.usages?.find(row=>row.agent===selected);
  return <><p>{assetName(item)}</p><label>员工<select value={selected} disabled={busy} onChange={e=>{const id=e.target.value;setSelected(id);setRef(item.usages?.find(u=>u.agent===id)?.refs[0]||item.latest||'');}}>
    <option value="">选择员工</option>{team.map(person=><option key={person.id} value={person.id}>{person.name}{person.enabled?'':'（停用）'}</option>)}</select></label>
    {selected&&<><label>使用版本<select value={ref} onChange={e=>setRef(e.target.value)} disabled={busy}>
      <option value="">解除引用</option>{item.versions.map(v=><option key={v.ref} value={v.ref}>v{v.number}{v.ref===item.latest?' · 最新':''}</option>)}</select></label>
      <p className="muted">发布新的员工版本后，新任务采用此配置。</p>
      <div className="asset-actions"><button className="primary" disabled={busy||(!ref&&!use)} onClick={async()=>{
        setBusy(true);setError('');try{
          const path='team/'+encodeURIComponent(selected)+'/experience';const current:Binding=await api(path);
          const own=new Set(item.versions.map(v=>v.ref));const refs=current.refs.filter(r=>!own.has(r));if(ref)refs.push(ref);
          const reply=await fetch('/api/'+path+'?revision='+current.revision,{method:'PUT',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(refs)});
          const result=await reply.json();if(!reply.ok)throw Error(typeof result.detail==='string'?result.detail:'员工发布失败');
          onSaved(item.id,ref?'员工已发布 '+result.version:'已解除引用，员工版本 '+result.version);
        }catch(e){setError((e as Error).message);}finally{setBusy(false);}
      }}>确认并发布员工</button></div></>}{error&&<p className="asset-error" role="alert">{error}</p>}</>;
}
