import React, { useEffect, useState } from 'react';

type Policy = {paused:boolean; active_limit:number; revision:number; queued:number; active:number};
type Props = {api:(path:string)=>Promise<Policy>; token:string};
const t = (zh:string,en:string) => document.documentElement.lang === 'en' ? en : zh;

export function Dispatch({api,token}:Props) {
  const [policy,setPolicy]=useState<Policy>(), [limit,setLimit]=useState('0');
  const [busy,setBusy]=useState(false), [notice,setNotice]=useState('');
  async function refresh() {
    const current=await api('site/dispatch');
    setPolicy(current);
    setLimit(String(current.active_limit));
  }
  useEffect(()=>{refresh().catch(e=>setNotice(String(e)));},[]);
  async function save(paused:boolean) {
    if(!policy)return;
    setBusy(true);
    try {
      const r=await fetch('/api/site/dispatch',{method:'PUT',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
        body:JSON.stringify({revision:policy.revision,paused,active_limit:Number(limit)})});
      if(!r.ok)throw Error((await r.json()).detail || r.status);
      setPolicy(await r.json());setNotice(t('设置已保存。','Settings saved.'));
    }catch(e){setNotice(String(e));}finally{setBusy(false);}
  }
  const invalid=busy || !/^\d+$/.test(limit) || Number(limit)>2147483647;
  return <section data-testid="aidc-dispatch"><h2>{t('Agent 派工队列','Agent dispatch queue')}</h2>
    {policy && <><p>{policy.paused?t('已暂停新派工','New dispatch paused'):t('正在派工','Dispatch enabled')} ·
      {t(' 排队 ',' Queued ')}{policy.queued} · {t('已受理 ','Admitted ')}{policy.active}</p>
      <p>{t('暂停后仍接收新告警。已受理的 Agent 继续运行，队列和设置在重启后保留。',
        'Pause keeps intake open and allows admitted agent turns to finish. The queue and settings survive restart.')}</p>
      <label>{t('同时受理的 Agent 轮数（0 表示不限）','Concurrent agent turns (0 for unlimited)')}
        <input type="number" min="0" step="1" value={limit} onChange={e=>setLimit(e.target.value)}/></label>
      <button disabled={invalid || Number(limit)===policy.active_limit} onClick={()=>save(policy.paused)}>{t('保存并发数','Save concurrency')}</button>
      <button disabled={invalid} onClick={()=>save(!policy.paused)}>{policy.paused?t('继续派工','Resume dispatch'):t('暂停新派工','Pause new dispatch')}</button>
    </>}
    <button disabled={busy} onClick={()=>refresh().then(()=>setNotice('')).catch(e=>setNotice(String(e)))}>{t('刷新队列','Refresh queue')}</button>
    <output role="status">{notice}</output></section>;
}
