import React from 'react';

export type Assignment = {
  id:string; agent:string; employee_name:string; version:string|null; question:string;
  request_id:string|null; outcome:string|null; chief_request:string;
  awaiting_input:boolean; report:{missing_report:boolean; replies:string[]}|null;
  return_delivery:string|null; return_request:string|null; return_outcome:string|null;
};
type Props = {items:Assignment[]; inspect:(item:Assignment)=>void; ask:(message:string)=>void; addClue?:(item:Assignment)=>void};
const t = (zh:string,en:string) => document.documentElement.lang === 'en' ? en : zh;

function progress(item:Assignment) {
  if(item.awaiting_input)return t('员工正在等待确认','Worker awaiting confirmation');
  if(item.outcome && item.outcome!=='completed')return t('员工轮次异常','Worker turn ended')+' · '+item.outcome;
  if(item.return_outcome && item.return_outcome!=='completed')return t('总控处理回报异常','Coordinator turn ended')+' · '+item.return_outcome;
  if(item.return_outcome)return t('总控已处理回报','Return processed by HyperAgent');
  if(item.return_request)return t('总控正在处理回报','Return admitted by HyperAgent');
  if(item.return_delivery)return t('回报已排队，等待总控','Return queued for HyperAgent');
  if(item.request_id)return t('员工已受理','Worker admitted');
  return t('已派工，等待员工受理','Queued for worker');
}

export function Assignments({items,inspect,ask,addClue}:Props){
  return <section data-testid="aidc-assignments"><h2>{t('HyperAgent 派工','HyperAgent assignments')}</h2>
    {items.length===0 && <p>{t('本案尚无子 Agent 委派记录。','No worker assignment has been recorded for this case.')}</p>}
    <div className="assignment-grid">{items.map(item=><div className="assignment-card" key={item.id}>
      <div><b>{item.employee_name}</b> <small>{item.version}</small></div>
      <p>{item.question}</p><small>{progress(item)}</small>
      <details><summary>查看委派编号</summary><code>{item.id}</code></details>
      {item.report && <details><summary>{t('员工回报','Worker report')}</summary>
        <p>{item.report.missing_report?t('该轮已结束，员工没有提供文本回报。','This turn ended without a written report.'):
          item.report.replies.join('\n')}</p></details>}
      <button disabled={!item.request_id} onClick={()=>inspect(item)}>{t('查看本次员工轨迹','Inspect this worker turn')}</button>
      <button onClick={()=>ask(t('请根据本案的委派记录，说明为什么请','Using this case’s assignment record, explain why you asked ')+
        item.employee_name+t(' 调查以下问题，以及还缺哪些证据。',' to investigate this question and what evidence is missing.')+'\n'+item.question)}>
        {t('向总控追问','Ask HyperAgent')}</button>
      {addClue&&<button onClick={()=>addClue(item)}>补充线索给本任务</button>}
    </div>)}</div></section>;
}
