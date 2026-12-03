import React, { useEffect, useState } from 'react';

type Rule = {source:string; labels:Record<string,string>};
type Binding = {server:string;kind:string;id:string;scope:string;method:string;revision:string;employees:string[];rule?:Rule};
type Props = {api:(path:string)=>Promise<any>;token:string;connectorRevision?:number};
const en = document.documentElement.lang === 'en';
const label = (zh:string,english:string) => en ? english : zh;
const keyOf = (b:Binding) => JSON.stringify([b.server,b.kind,b.id]);

export function AlertRules({api,token,connectorRevision}:Props) {
  const [bindings,setBindings]=useState<Binding[]>([]), [sources,setSources]=useState<string[]>([]);
  const [team,setTeam]=useState<Record<string,string>>({});
  const [selected,setSelected]=useState(''), [source,setSource]=useState('');
  const [labels,setLabels]=useState<[string,string][]>([['','']]);
  const [pending,setPending]=useState(false),[notice,setNotice]=useState('');
  const current=bindings.find(b=>keyOf(b)===selected);
  async function refresh() {
    const [data,people]=await Promise.all([api('site/alert-rules'),api('team')]);
    setTeam(Object.fromEntries(people.map((w:{id:string;name:string})=>[w.id,w.name])));
    setBindings(data.bindings);setSources(data.sources);
  }
  useEffect(()=>{refresh().catch(e=>setNotice(String(e)));},[connectorRevision]);
  useEffect(()=>{
    setSource(current?.rule?.source || '');
    setLabels(current?.rule ? Object.entries(current.rule.labels) : [['','']]);
  },[selected,current?.revision]);
  async function save(mode:'save'|'disable'|'revert') {
    if(!current)return;
    setPending(true);
    try {
      const names=labels.map(([k])=>k.trim());
      if(mode==='save' && (new Set(names).size!==names.length || labels.some(([k,v])=>!k.trim()||!v.trim()))) {
        throw Error(label('每个标签都需要唯一名称和具体值。','Each label requires a unique name and value.'));
      }
      const url=[current.server,current.kind,current.id].map(encodeURIComponent).join('/');
      const response=await fetch('/api/site/alert-rules/'+url,{method:'PUT',headers:{
        'Content-Type':'application/json',Authorization:'Bearer '+token},body:JSON.stringify({
          revision:current.revision,revert:mode==='revert',rule:mode==='save'?{source,labels:Object.fromEntries(labels)}:null})});
      if(!response.ok)throw Error((await response.json()).detail || String(response.status));
      await refresh();setNotice(label('规则已更新。','Rule updated.'));
    }catch(e){setNotice(String(e));}finally{setPending(false);}
  }
  return <section data-testid="aidc-alert-rules"><h2>{label('告警与现场工具','Alert scope rules')}</h2>
    {bindings.length===0 ? <p>{label('登记 MCP 操作后，可在此选择哪些告警有权使用它。','Register a site operation to assign an alert rule.')}</p> :
    <><label>{label('现场操作','Site operation')}<select data-testid="aidc-rule-operation" value={selected} onChange={e=>{setSelected(e.target.value);setNotice('');}}>
      <option value="">{label('选择已发布的操作','Select a published operation')}</option>
      {bindings.map(b=><option key={keyOf(b)} value={keyOf(b)}>{b.server} / {b.id} · {b.scope}</option>)}</select></label>
    {current && <><p>{current.method} · {current.kind==='reads'?label('只读取证','Read access'):label('动作须逐项批准','Requires approval')}</p>
      {current.kind==='reads' && <p>{label('可取证员工','Authorized employees')} · {
        current.employees.map(id=>team[id] || id).join('、') || label('尚未授权员工','No employees assigned')}</p>}
      <label>{label('告警来源','Authenticated source')}<select data-testid="aidc-rule-source" value={source} onChange={e=>setSource(e.target.value)}>
        <option value="">{label('选择来源身份','Select a source')}</option>
        {sources.map(s=><option key={s}>{s}</option>)}</select></label>
      <p>{label('下列标签全部相等时，新告警可匹配此操作。','New alerts match only when every label equals the configured value.')}</p>
      {labels.map(([k,v],i)=><div key={i} className="alert-label-row">
        <input aria-label={label('标签名','Label name')+' '+(i+1)} data-testid={'aidc-rule-name-'+i} value={k} onChange={e=>setLabels(labels.map((pair,j)=>j===i?[e.target.value,v]:pair))}/>
        <input aria-label={label('标签值','Label value')+' '+(i+1)} data-testid={'aidc-rule-value-'+i} value={v} onChange={e=>setLabels(labels.map((pair,j)=>j===i?[k,e.target.value]:pair))}/>
        <button data-testid={'aidc-rule-remove-'+i} disabled={labels.length===1} onClick={()=>setLabels(labels.filter((_,j)=>j!==i))}>{label('移除','Remove')}</button></div>)}
      <button data-testid="aidc-rule-refresh" disabled={pending} onClick={()=>refresh().catch(e=>setNotice(String(e)))}>{label('重新载入','Reload')}</button>
      <button data-testid="aidc-rule-add" onClick={()=>setLabels([...labels,['','']])}>{label('增加标签','Add label')}</button>
      <button data-testid="aidc-rule-save" disabled={pending||!source} onClick={()=>save('save')}>{label('保存匹配规则','Save rule')}</button>
      <button data-testid="aidc-rule-disable" disabled={pending} onClick={()=>save('disable')}>{label('关闭自动匹配','Disable matching')}</button>
      <button data-testid="aidc-rule-revert" disabled={pending} onClick={()=>save('revert')}>{label('恢复部署配置','Restore deployment rule')}</button>
    </>}</>}
    <output role="status">{notice}</output></section>;
}
