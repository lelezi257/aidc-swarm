import React,{useEffect,useState} from 'react';
type Option={server:string;binding:string;description:string;scope:string};
type Props={id:string; token:string; proposals:{seq:number;kind:string;payload:string}[]};
export function SceneActions({id,token,proposals}:Props){
  const [options,setOptions]=useState<Option[]>([]),[note,setNote]=useState(''),[busy,setBusy]=useState(false);
  async function request(path:string,method:string){
    const result=await fetch('/api/cases/'+id+'/'+path,{method,headers:{Authorization:'Bearer '+token}});
    if(!result.ok)throw Error((await result.json()).detail||String(result.status));return result.json();
  }
  useEffect(()=>{let live=true;setNote('');setOptions([]);request('actions','GET').then(rows=>{if(live)setOptions(rows);})
    .catch(e=>live&&setNote(String(e)));return()=>{live=false;};},[id]);
  async function act(path:string,method:string){
    setBusy(true);try{const result=await request(path,method);
      setNote(result.state || (result.edit===true?'现场 Edit 已启用':result.edit===false?'现场已切回 View':'提案已登记'));}
    catch(e){setNote(String(e));}finally{setBusy(false);}
  }
  const proposed=proposals.filter(e=>e.kind==='action.proposed').map(e=>JSON.parse(e.payload));
  if(!options.length&&!proposed.length&&!note)return null;
  return <section><h2>现场处置</h2><button disabled={busy} onClick={()=>act('scene?enabled=true','PUT')}>切换现场 Edit</button>
    <button disabled={busy} onClick={()=>act('scene?enabled=false','PUT')}>切回 View</button>
    {options.map(o=><p key={o.server+o.binding}><b>{o.description}</b><small>{o.scope}</small>
      <button disabled={busy} onClick={()=>act('proposals?'+new URLSearchParams({server:o.server,binding:o.binding}),'POST')}>生成提案</button></p>)}
    {proposed.map(p=><p key={p.id}>{p.description} <button disabled={busy||proposals.some(e=>e.kind.startsWith('action.')&&e.kind!=='action.proposed'&&JSON.parse(e.payload).id===p.id)} onClick={()=>act('actions/'+p.id+'/approve','POST')}>批准此动作</button></p>)}
    <button disabled={busy||!proposals.some(e=>e.kind==='action.executed')||proposals.some(e=>e.kind==='case.closed')} onClick={()=>act('verify','POST')}>核对独立复验并结案</button><output>{note}</output></section>;
}
