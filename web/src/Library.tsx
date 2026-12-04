import React,{useEffect,useState} from 'react';
import {BookOpen,Download,FilePlus2,FileUp,Search,Wrench} from 'lucide-react';
import {
  AssetAssignment,AssetBody,AssetDialog,AssetEditor,AssetImport,assetName,assetStatus,originLabel,typeName,
  type Api,type Asset,type AssetKind,type Detail,
} from './AssetDialogs';
import './experience-library.css';

type Tab='body'|'versions'|'use';
type Modal='new'|'copy'|'edit'|'import'|'assign'|'archive'|'discard';
const filters:{id:'all'|AssetKind;label:string}[]=[{id:'all',label:'全部'},{id:'skill',label:'Skill'},{id:'memory',label:'知识'}];
const tabs:{id:Tab;label:string}[]=[{id:'body',label:'内容'},{id:'versions',label:'版本'},{id:'use',label:'使用情况'}];
const modalTitle:Record<Modal,string>={new:'新建资产',copy:'复制为本站资产',edit:'编辑资产',import:'导入资产',assign:'分配给员工',archive:'归档资产',discard:'删除草稿'};
const endpoint=(key:string)=>'experience/assets/'+encodeURIComponent(key);

function AssetVersion({item,api}:{item:Detail;api:Api}){
  const [chosen,setChosen]=useState(item.latest||''),[compare,setCompare]=useState('');
  const [data,setData]=useState<{document:string;changes?:string}>(),[error,setError]=useState('');
  useEffect(()=>{
    let ready=true;setData(undefined);setError('');if(!chosen)return;
    api('library/'+encodeURIComponent(chosen)+(compare?'?'+new URLSearchParams({previous:compare}):''))
      .then(x=>{if(ready)setData(x);}).catch(e=>{if(ready)setError(e.message);});
    return()=>{ready=false;};
  },[chosen,compare]);
  if(!item.versions.length)return <p className="muted">本站发布后可查看版本历史。</p>;
  return <><div className="asset-fields"><label>查看版本<select value={chosen} onChange={e=>{setChosen(e.target.value);setCompare('');}}>
    {item.versions.map(v=><option key={v.ref} value={v.ref}>v{v.number} · {v.ref===item.latest?'本站最新':v.source}</option>)}</select></label>
    <label>比较版本<select value={compare} onChange={e=>setCompare(e.target.value)}><option value="">只看此版</option>
      {item.versions.filter(v=>v.ref!==chosen).map(v=><option key={v.ref} value={v.ref}>v{v.number}</option>)}</select></label></div>
    {!!error&&<p className="asset-error" role="alert">{error}</p>}{data&&<>{compare?<pre aria-label="版本差异">{data.changes||'两版正文相同'}</pre>:<AssetBody body={data.document}/>}</>}</>;
}

function AssetUsage({item}:{item:Detail}){
  return <>{item.usages?.length?<ul className="asset-usage">{item.usages.map(user=><li key={user.agent}><div><strong>{user.name}</strong><small>员工发布版本 {user.version||'未发布'}</small></div><div>
    {user.refs.map(ref=><span className="asset-pill" key={ref}>资产 v{item.versions.find(v=>v.ref===ref)?.number}{ref===item.latest?' · 最新':' · 可更新'}</span>)}
    {!!user.pending.length&&<small>有未发布的资产配置</small>}</div></li>)}</ul>:<p className="muted">没有员工引用此资产。</p>}
    <p className="muted">工单中实际读了哪一版，可以在派工轨迹中核对。</p></>;
}

export function Library({api,token,manage,initial=''}:{api:Api;token:string;manage:boolean;initial?:string}){
  const [items,setItems]=useState<Asset[]>(),[item,setItem]=useState<Detail>();
  const [active,setActive]=useState(initial),[tab,setTab]=useState<Tab>('body'),[refresh,setRefresh]=useState(0);
  const [type,setType]=useState<'all'|AssetKind>('all'),[query,setQuery]=useState(''),[origin,setOrigin]=useState(''),[status,setStatus]=useState('active');
  const [modal,setModal]=useState<Modal>(),[selected,setSelected]=useState<string[]>([]),[selecting,setSelecting]=useState(false);
  const [error,setError]=useState(''),[detailError,setDetailError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
  useEffect(()=>{
    let ready=true;
    api('experience/assets').then(rows=>{if(ready){setItems(rows);setError('');}}).catch(e=>{if(ready)setError(e.message);});
    return()=>{ready=false;};
  },[refresh]);
  const visible=(items||[]).filter(row=>(type==='all'||type===row.kind)&&(!origin||row.origin===origin)&&(status==='all'||(status==='archived')===row.archived)
    &&[row.title,row.name,row.summary,row.source,row.scope,...row.tags].join(' ').toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const selectedKey=visible.some(row=>row.id===active)?active:visible[0]?.id;
  useEffect(()=>{
    setItem(undefined);setDetailError('');let ready=true;
    if(selectedKey)api(endpoint(selectedKey)).then(data=>{if(ready)setItem(data);}).catch(e=>{if(ready)setDetailError(e.message);});
    return()=>{ready=false;};
  },[selectedKey,refresh]);
  useEffect(()=>{setTab('body');},[selectedKey]);
  function saved(key:string,message:string){
    if(key){setActive(key);setType('all');setStatus('active');setOrigin('');setQuery('');}
    setNotice(message);setError('');setModal(undefined);setRefresh(n=>n+1);
  }
  async function transition(operation:string,message:string){
    if(!item)return;setBusy(true);setError('');
    try{
      await api(endpoint(item.id)+'/transition',{revision:item.revision,operation});
      if(operation==='restore'){setActive(item.id);setStatus('active');}
      setNotice(message);setModal(undefined);setRefresh(n=>n+1);
    }catch(e){setError((e as Error).message);}
    finally{setBusy(false);}
  }
  async function exportAssets(keys:string[]){
    setBusy(true);setError('');try{
      const res=await fetch('/api/experience/export',{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify({keys})});
      if(!res.ok){const data=await res.json();throw Error(typeof data.detail==='string'?data.detail:'导出失败');}
      const url=URL.createObjectURL(await res.blob());const link=document.createElement('a');link.href=url;link.download='aidc-assets.zip';link.click();
      setTimeout(()=>URL.revokeObjectURL(url),5000);setNotice(`已导出 ${keys.length} 份资产`);
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  return <article className="experience-library" data-testid="aidc-local-library">
    <header className="page-head asset-head"><div><h1>Skill 与知识</h1><p>管理排障方法、环境资料和从工单沉淀的经验。</p></div>
    {manage&&<div className="asset-actions"><button onClick={()=>{setSelecting(mode=>!mode);setSelected([]);}}>{selecting?'取消选择':'批量导出'}</button>
      <button onClick={()=>setModal('new')}><FilePlus2/>新建</button><button className="primary" onClick={()=>setModal('import')}><FileUp/>导入资产</button></div>}</header>
    <div className="asset-toolbar"><nav aria-label="资产类型">{filters.map(t=><button key={t.id} aria-pressed={type===t.id} onClick={()=>setType(t.id)}>{t.label}</button>)}</nav>
      <label className="asset-search"><Search size={16}/><input type="search" aria-label="搜索资产" placeholder="搜索名称、现象或适用范围" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      <select aria-label="资产来源" value={origin} onChange={e=>setOrigin(e.target.value)}><option value="">全部来源</option>{Object.entries(originLabel).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select>
      <select aria-label="资产状态" value={status} onChange={e=>setStatus(e.target.value)}><option value="active">当前资产</option><option value="archived">已归档</option><option value="all">全部状态</option></select>
    </div>
    {selecting&&<div className="asset-actions asset-selection"><span>已选 {selected.length} 项</span><button className="primary" disabled={!selected.length||busy||selected.length>40} onClick={()=>void exportAssets(selected)}><Download/>导出所选资产</button></div>}
    <div className="asset-layout"><section className="asset-index" aria-label="资产目录"><header><strong>资产目录</strong><small>{visible.length} 项</small></header>
      <div className="asset-rows">{visible.map(row=><div className="asset-row" key={row.id}>
        {selecting&&<input type="checkbox" aria-label={'导出 '+assetName(row)} checked={selected.includes(row.id)} onChange={e=>setSelected(old=>e.target.checked?[...old,row.id]:old.filter(x=>x!==row.id))}/>}
        <button aria-current={selectedKey===row.id} onClick={()=>setActive(row.id)}><span className={'asset-icon '+row.kind}>{row.kind==='skill'?<Wrench size={16}/>:<BookOpen size={16}/>}</span>
          <span><strong>{assetName(row)}</strong><small>{originLabel[row.origin]} · {assetStatus(row)}{row.tags.length>0&&' · '+row.tags.slice(0,2).join(' / ')}</small></span></button>
      </div>)}{!visible.length&&<p className="asset-empty">{items?'没有符合条件的资产':'正在读取资产目录…'}</p>}</div></section>
      <section className="asset-detail" aria-label="资产详情">{item?<><div className="asset-detail-heading"><div className="asset-labels"><span className={'asset-pill '+item.kind}>{typeName(item.kind)}</span>
        <span className="asset-pill">{originLabel[item.origin]}</span><span className="asset-pill">{assetStatus(item)}</span></div>
        <small>{item.latest?`本站 v${item.version}`:''}{item.builtin_version?` · 内置 ${item.builtin_version}`:''}</small></div>
        <h2>{assetName(item)}</h2><p className="asset-summary">{item.summary}</p>
        {manage&&<div className="asset-actions">
          {item.origin==='builtin'?<button onClick={()=>setModal('copy')}>复制为本站资产</button>:!item.archived&&<button onClick={()=>setModal('edit')}>编辑</button>}
          {item.origin==='builtin'&&!item.latest&&<button className="primary" disabled={busy} onClick={()=>void transition('install','内置资产已安装')}>安装到本站</button>}
          {item.has_draft&&<><button className="primary" disabled={busy} onClick={()=>void transition('publish','资产已发布，员工版本可在使用情况里核对')}>发布版本</button><button onClick={()=>setModal('discard')}>删除草稿</button></>}
          {item.latest&&!item.archived&&<button className={!item.has_draft?'primary':undefined} onClick={()=>setModal('assign')}>分配给员工</button>}
          {item.archived?<button className="primary" disabled={busy} onClick={()=>void transition('restore','已恢复资产')}>恢复资产</button>:item.latest&&!item.has_draft&&item.origin!=='builtin'&&<button onClick={()=>setModal('archive')}>归档</button>}
          <button disabled={busy} onClick={()=>void exportAssets([item.id])}><Download/>导出</button>
        </div>}
        <nav className="asset-tabs" aria-label="资产详情视图">{tabs.filter(t=>manage||t.id==='body').map(t=><button key={t.id} aria-pressed={tab===t.id} onClick={()=>setTab(t.id)}>{t.label}{t.id==='use'&&!!item.usages?.length&&` · ${item.usages.length}`}</button>)}</nav>
        {tab==='body'&&<><dl className="asset-facts"><div><dt>短标识</dt><dd>{item.name}</dd></div>{item.scope&&<div><dt>适用范围</dt><dd>{item.scope}</dd></div>}
          <div><dt>来源</dt><dd>{item.origin==='case'?<a href={'#case/'+item.source.split('#')[0]}>{item.source}</a>:item.source}</dd></div>
          {!!item.tags.length&&<div><dt>标签</dt><dd>{item.tags.join('、')}</dd></div>}
          {!!item.requires.length&&<div><dt>依赖连接器</dt><dd>{item.requires.join('、')}{!!item.missing_requires?.length&&<small>待接入 · {item.missing_requires.join('、')}</small>}</dd></div>}
        </dl>{item.body!==undefined?<AssetBody body={item.body}/>:<p className="muted">正文由站点管理员查看。</p>}
          {Object.entries(item.files||{}).map(([name,body])=><details key={name} className="asset-reference"><summary>{name}</summary><pre>{body}</pre></details>)}</>}
        {tab==='versions'&&<AssetVersion key={item.revision} item={item} api={api}/>} {tab==='use'&&<AssetUsage item={item}/>}
      </>:<p className="asset-empty">{detailError||(!visible.length?'选择或导入资产后查看详情。':'正在读取资产详情…')}</p>}</section></div>
    {notice&&<div className="asset-feedback" role="status">{notice}</div>}{error&&!modal&&<p role="alert" className="asset-error">{error}</p>}
    {manage&&modal&&<AssetDialog title={modalTitle[modal]} close={()=>{if(!busy){setModal(undefined);setError('');}}}>
      {modal==='import'&&<AssetImport api={api} onSaved={saved}/>}
      {modal==='new'&&<AssetEditor mode="new" api={api} onSaved={saved}/>}
      {(modal==='copy'||modal==='edit')&&item&&<AssetEditor mode={modal} existing={item} api={api} onSaved={saved}/>}
      {modal==='assign'&&item&&<AssetAssignment item={item} api={api} token={token} onSaved={saved}/>}
      {item&&(modal==='archive'||modal==='discard')&&<><p>{assetName(item)}</p><p className="muted">{modal==='discard'?'删除未发布的草稿，保留已发布版本。':item.usages?.length?'请先解除员工引用或替换所用版本。':'归档后仍可查看历史版本，也可以恢复。'}</p>
        <div className="asset-actions"><button className="primary" disabled={busy||modal==='archive'&&!!item.usages?.length} onClick={()=>void transition(modal,modal==='archive'?'资产已归档':'草稿已删除')}>{modal==='archive'?'确认归档':'确认删除'}</button></div>
      {error&&<p className="asset-error" role="alert">{error}</p>}</>}
    </AssetDialog>}
  </article>;
}
