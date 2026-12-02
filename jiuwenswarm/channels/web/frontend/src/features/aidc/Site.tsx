import { Dispatch } from "./Dispatch";

import { AlertRules } from './AlertRules';
import React,{useEffect,useState} from 'react';
type Props={api:(path:string,data?:unknown)=>Promise<any>;token:string};
type Channel={channel:string;account:string;member:string};
export function Site({api,token}:Props){
  const [channels,setChannels]=useState<Channel[]>([]),[services,setServices]=useState<{name:string;transport:string;reads:string[]}[]>([]);
  const [message,setMessage]=useState(''),[tools,setTools]=useState<Record<string,string[]>>({}),[isAdmin,setAdmin]=useState(false),[busy,setBusy]=useState(false);
  useEffect(()=>{let live=true;async function load(){try{
    const [me,rows]=await Promise.all([api('me'),api('connectors')]);if(!live)return;
    setServices(rows);setAdmin(me.role==='admin');if(me.role==='admin'){const v=await api('channels');if(live)setChannels(v);}
  }catch(e){if(live)setMessage(String(e));}}load();return()=>{live=false;};},[]);
  async function bind(method:string,kind:string,account:string,member:string){
    setBusy(true);try{const endpoint='/api/channels/'+kind+'/members'+(method==='DELETE'?'?'+new URLSearchParams({account}):'');
      const r=await fetch(endpoint,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
        body:method==='DELETE'?undefined:JSON.stringify({key:account,text:member})});
      if(!r.ok) throw Error((await r.json()).detail||String(r.status));setChannels(await api('channels'));setMessage('绑定已更新');
    }catch(e){setMessage(String(e));}finally{setBusy(false);}
  }
  return <article><h1>站点接入</h1><section><h2>MCP 服务</h2>
    {services.length===0&&<p>尚未接入现场服务。管理员可通过部署配置 AIDC_CONNECTORS_FILE 登记服务和获准操作的资源。</p>}
    {services.map(s=><section key={s.name}><b>{s.name}</b><small>{s.transport} · 已发布操作 {s.reads.join('、')||'无'}</small>
      {isAdmin&&<button onClick={async()=>{try{const v=await api('connectors/'+encodeURIComponent(s.name)+'/discover',{});
        setTools(current=>({...current,[s.name]:Object.keys(v)}));}catch(e){setMessage(String(e));}}}>查询当前工具</button>}
      {tools[s.name]?.map(n=><small key={n}>{n}</small>)}</section>)}</section>
    {isAdmin&&<Dispatch api={api} token={token}/>}{isAdmin&&<AlertRules api={api} token={token}/>}
    <section><h2>消息渠道</h2><p>网关收取私聊后，按下面的账号映射和案件权限办理。本页显示站点绑定；设备登录和平台送达需分别核实。</p>
    {isAdmin&&<>{channels.map(c=><p key={c.channel+c.account}>{c.channel} · {c.account} → {c.member} <button disabled={busy} onClick={()=>bind('DELETE',c.channel,c.account,'')}>解除绑定</button></p>)}
    <form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);bind('PUT',String(d.get('kind')),String(d.get('account')),String(d.get('member')));}}>
      <label>渠道<select name="kind"><option value="wechat">个人微信</option><option value="wecom">企业微信</option></select></label>
      <label>网关识别的外部用户 ID<input required name="account"/></label><label>站点成员 ID<input required name="member"/></label>
      <button disabled={busy}>绑定账号</button></form></>}</section><output>{message}</output></article>;
}
