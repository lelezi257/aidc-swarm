import React,{useEffect,useState} from 'react';
import type {CaseRights} from './CaseDuty';
type Option={server:string;binding:string;description:string;scope:string};
type Props={rights?:CaseRights;id:string; token:string; proposals:{seq:number;kind:string;payload:string}[]};
export function SceneActions({id,token,proposals,rights}:Props){
  const [session] = useState(() => crypto.randomUUID());
  const [options,setOptions]=useState<Option[]>([]),[note,setNote]=useState(''),[busy,setBusy]=useState(false);
  async function request(path:string,method:string){
    const result=await fetch('/api/cases/'+id+'/'+path,{method,headers:{Authorization:'Bearer '+token,'X-AIDC-Scene':session}});
    if(!result.ok)throw Error((await result.json()).detail||String(result.status));return result.json();
  }
  useEffect(()=>{let live=true;setNote('');setOptions([]);request('actions','GET').then(rows=>{if(live)setOptions(rows);})
    .catch(e=>live&&setNote(String(e)));return()=>{live=false;};},[id]);
  async function act(path:string,method:string){
    setBusy(true);try{const result=await request(path,method);
      setNote(stateLabels[result.state] || result.state || (result.edit===true?'现场 Edit 已启用':result.edit===false?'现场已切回 View':'提案已登记'));}
    catch(e){setNote(String(e));}finally{setBusy(false);}
  }
  const english = document.documentElement.lang === 'en';
  const reconcileLabel = english ? 'Check external receipt' : '按原动作编号核查现场';
  const stateLabels:Record<string,string> = english
    ? {unknown:'Result unknown. Check the original command.', executed:'Execution confirmed. Verify the service next.', denied:'Blocked before dispatch.', closed:'Verification passed.'}
    : {unknown:'现场结果未知，请核查原动作。', executed:'动作已有执行回执，接下来请复验业务。', denied:'指令在下发前已被拦截。', closed:'独立复验通过。'};
  function needsCheck(id:string) {
    const changes=proposals.filter(e=>['action.unknown','action.executed'].includes(e.kind) && JSON.parse(e.payload).id===id);
    return changes.at(-1)?.kind==='action.unknown';
  }
  const proposed=proposals.filter(e=>e.kind==='action.proposed').map(e=>JSON.parse(e.payload));
  const lastTransition=proposals.filter(e=>e.kind==='case.closed'||e.kind==='action.executed').at(-1);
  if(lastTransition?.kind==='case.closed')return <section><h2>现场处置</h2><p>本案已结案。可以在右侧追问归档证据。</p></section>;
  if(!options.length&&!proposed.length&&!note)return null;
  return <section><h2>现场处置</h2><button disabled={busy||!rights?.approve} onClick={()=>act('scene?enabled=true','PUT')}>切换现场 Edit</button>
    <button disabled={busy||!rights?.approve} onClick={()=>act('scene?enabled=false','PUT')}>切回 View</button>
    {options.map(o=><p key={o.server+o.binding}><b>{o.description}</b><small>{o.scope}</small>
      <button disabled={busy||!rights?.edit} onClick={()=>act('proposals?'+new URLSearchParams({server:o.server,binding:o.binding}),'POST')}>生成提案</button></p>)}
    {proposed.map(p=><p key={p.id}>{p.description} <button disabled={busy||!rights?.approve||proposals.some(e=>e.kind.startsWith('action.')&&e.kind!=='action.proposed'&&JSON.parse(e.payload).id===p.id)} onClick={()=>act('actions/'+p.id+'/approve','POST')}>批准此动作</button>
      {needsCheck(p.id)&&<button data-testid={'aidc-reconcile-action-'+p.id} disabled={busy||!rights?.approve}
        onClick={()=>act('actions/'+p.id+'/reconcile','POST')}>{reconcileLabel}</button>}</p>)}
    <button disabled={busy||!rights?.edit||!proposals.some(e=>e.kind==='action.executed')||proposals.some(e=>e.kind==='case.closed')} onClick={()=>act('verify','POST')}>核对独立复验并结案</button><output>{note}</output></section>;
}
