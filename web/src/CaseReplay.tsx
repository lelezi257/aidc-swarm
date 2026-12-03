import React,{useEffect,useState} from 'react';

type Api = (path:string,body?:unknown)=>Promise<any>;
type Review = {id:string;diagnosis:string;dossier?:{model:string;closed_at_seq:number;references:string[]}};

export function CaseReplay({api,id,edit,admin}:{api:Api;id:string;edit:boolean;admin:boolean}){
  const [runs,setRuns]=useState<Review[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [models,setModels]=useState<{id:number;label:string;status:string}[]>([]);
  const [docs,setDocs]=useState<{ref:string;name:string}[]>([]);
  const [ticket,setTicket]=useState<{external_id:string;sent_seq:number;last_error:string}|null>(null);
  const path='cases/'+id+'/';
  useEffect(()=>{
    let active=true;
    Promise.all([api(path+'replays'),api(path+'external-ticket'),api('models'),api('library')]).then(([reviews,link,model,library])=>{
      if(active){setRuns(reviews);setTicket(link);setModels(model.profiles);setDocs(library);}
    }).catch(e=>{if(active)setError(String(e));});
    return()=>{active=false};
  },[id]);
  return <section>
    {ticket&&<p>外部工单 {ticket.external_id} · {ticket.last_error?'送达待重试':ticket.sent_seq?'已同步至记录 '+ticket.sent_seq:'等待同步'}</p>}
    <h2>用归档证据复盘</h2>
    <p>按结案时的证据和执行记录重新判断。可以指定另一个模型或一份经验版本。</p>
    {edit&&<form onSubmit={async e=>{
      e.preventDefault();const form=new FormData(e.currentTarget);setBusy(true);setError('');
      try{
        const profile=form.get('profile'),experience=form.get('experience');
        await api(path+'replays',{profile:profile?Number(profile):null,experience:experience||null});
        setRuns(await api(path+'replays'));
      }catch(e){setError(String(e));}finally{setBusy(false);}
    }}>
      <label>复盘模型<select name="profile"><option value="">本站默认</option>{models.filter(m=>m.status==='active').map(m=><option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
      {admin&&<label>复盘经验<select name="experience"><option value="">本案原来读取的版本</option>{docs.map(doc=><option key={doc.ref} value={doc.ref}>{doc.name} · {doc.ref.slice(-19)}</option>)}</select></label>}
      <button disabled={busy}>{busy?'正在复盘':'开始隔离复盘'}</button>
    </form>}
    {runs.map(turn=><details key={turn.id}><summary>{turn.dossier?.model} · 归档记录 {turn.dossier?.closed_at_seq}</summary>
      <p className="plain-message">{turn.diagnosis}</p><small>{turn.dossier?.references.join('、')}</small>
    </details>)}
    <output>{error}</output>
  </section>;
}
