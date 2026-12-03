import React from 'react';
export function CaseReport({body,eventIds}:{body:string; eventIds:ReadonlySet<number>}){
  function line(s:string){
    return s.split(/(\[[^\]]+\]\(#event-\d+\))/g).map((part,i)=>{
      const m=part.match(/^\[([^\]]+)\]\(#event-(\d+)\)$/);
      return m?<button key={i} className="quiet" disabled={!eventIds.has(Number(m[2]))} title={eventIds.has(Number(m[2])) ? undefined : "正在等待可查看的工单记录"} onClick={()=>{const el=document.getElementById('event-'+m[2]) as HTMLDetailsElement|null;
        if(el){el.open=true;el.scrollIntoView({block:'center'});el.focus();}}}>{m[1]}</button>:part;
    });
  }
  return <div className="report-body">{body.split('## 原始工单时间线')[0].split('\n').map((s,i)=>{
    if(s.startsWith('## '))return <h3 key={i}>{s.slice(3)}</h3>;
    if(s.startsWith('# '))return <h4 key={i}>{s.slice(2)}</h4>;
    if(!s.trim()||/^<a id=/.test(s))return null;
    return <p key={i}>{line(s)}</p>;
  })}</div>;
}

export function ReportFiles({id,token,files}:{id:string;token:string;files:{seq:number;payload:string}[]}){
  const [error,setError]=React.useState('');
  if(!files.length)return null;
  return <section><h3>报告附档</h3>{files.map(f=>{const file=JSON.parse(f.payload);
    return <div key={f.seq}><button onClick={async()=>{try{
      const res=await fetch('/api/cases/'+id+'/report-files/'+f.seq,{headers:{Authorization:'Bearer '+token}});
      if(!res.ok)throw Error(res.status===403?'当前成员缺少此来源的原件权限':'文件读取失败');
      const url=URL.createObjectURL(await res.blob());const a=document.createElement('a');a.href=url;a.download=file.name;a.click();
      setTimeout(()=>URL.revokeObjectURL(url),5000);setError('');
    }catch(err){setError(String(err))}}}>下载 {file.name}</button><small>{file.bytes} 字节 · SHA-256 {file.sha256}</small></div>})}<output>{error}</output></section>
}
