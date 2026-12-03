import {ChannelSetup} from './ChannelSetup';
import {Providers,Trial} from './Providers';
import {SitePacks} from './SitePacks';
import {ConnectionPresets} from './ConnectionPresets';
import { OnCall } from "./OnCall";
import { Dispatch } from "./Dispatch";

import { AlertRules } from './AlertRules';
import React,{useEffect,useState} from 'react';
type Props={api:(path:string,data?:unknown)=>Promise<any>;token:string;select:(id:string)=>void;channelOnly?:boolean};
type Channel={channel:string;account:string;member:string;reply_content:boolean};
type Health={channel:string;ready:boolean;recent:boolean;seen_at:string};
export function Site({api,token,select,channelOnly=false}:Props){
  const [channels,setChannels]=useState<Channel[]>([]),[services,setServices]=useState<{name:string;transport:string;reads:string[]}[]>([]);
  const [probes,setProbes]=useState<Record<string,{at:number;state:string}>>({});
  const [health,setHealth]=useState<Health[]>([]);
  const [connectorRevision,setConnectorRevision]=useState(0);
  const [message,setMessage]=useState(''),[tools,setTools]=useState<Record<string,string[]>>({}),[isAdmin,setAdmin]=useState(false),[busy,setBusy]=useState(false);
  useEffect(()=>{let live=true;async function load(){try{
    const [me,rows]=await Promise.all([api('me'),api('connectors')]);if(!live)return;
    setServices(rows);setAdmin(me.role==='admin');if(me.role==='admin'){const v=await api('channels');if(live)setChannels(v);}
  }catch(e){if(live)setMessage(String(e));}}load();return()=>{live=false;};},[]);
  useEffect(()=>{
    if(!isAdmin)return;
    let live=true;let timer:number;
    async function poll(){
      try{const [result,probe]=await Promise.all([api('channels/health'),api('site/connector-health')]);if(live){setHealth(result);setProbes(probe);}}
      catch(e){if(live){setHealth([]);setMessage(String(e));}}
      if(live)timer=window.setTimeout(poll,5000);
    }
    poll();return ()=>{live=false;window.clearTimeout(timer);};
  },[isAdmin]);
  async function bind(method:string,kind:string,account:string,member:string,replyContent=false){
    setBusy(true);try{const endpoint='/api/channels/'+kind+'/members'+(method==='DELETE'?'?'+new URLSearchParams({account}):'?reply_content='+replyContent);
      const r=await fetch(endpoint,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
        body:method==='DELETE'?undefined:JSON.stringify({key:account,text:member})});
      if(!r.ok) throw Error((await r.json()).detail||String(r.status));setChannels(await api('channels'));setMessage('绑定已更新');
    }catch(e){setMessage(String(e));}finally{setBusy(false);}
  }
  function reloadConnectors(){api('connectors').then(rows=>{setServices(rows);setConnectorRevision(value=>value+1);}).catch(e=>setMessage(String(e)));}
  return <article>{!channelOnly&&<>{isAdmin&&<><SitePacks api={api} select={select} onInstalled={reloadConnectors}/><ConnectionPresets refresh={connectorRevision} api={api} onInstalled={reloadConnectors}/></>}<details><summary>仅试派员工</summary>{isAdmin&&<Trial api={api} select={select}/>}</details><section><h2>MCP 服务</h2>
    {services.length===0&&<p>尚未接入现场服务。展开下面的候选连接，选择获准调查和复验的员工，然后发布。</p>}
    {services.map(s=><section key={s.name}><b>{s.name}</b><small>{s.transport} · 工具发现 {probes[s.name]?(Date.now()/1000-probes[s.name].at>180?'采样过期':probes[s.name].state==='reachable'?'最近握手成功':'最近握手失败'):'等待采样'} · 已发布操作 {s.reads.join('、')||'无'}</small>
      {isAdmin&&<button onClick={async()=>{try{const v=await api('connectors/'+encodeURIComponent(s.name)+'/discover',{});
        setTools(current=>({...current,[s.name]:Object.keys(v)}));}catch(e){setMessage(String(e));}}}>查询当前工具</button>}
      {tools[s.name]?.map(n=><small key={n}>{n}</small>)}</section>)}</section>
    {isAdmin&&<Providers api={api} reload={reloadConnectors}/>}
    {isAdmin&&<Dispatch api={api} token={token}/>}{isAdmin&&<AlertRules api={api} token={token} connectorRevision={connectorRevision}/>}
    {isAdmin&&<OnCall api={api}/>}</>}{channelOnly&&<section>{isAdmin&&<ChannelSetup api={api}/>}<p>网关收取私聊后，按下面的账号映射和案件权限办理。本页显示站点绑定；设备登录和平台送达需分别核实。</p>
    {isAdmin&&<>{['wechat','wecom'].map(kind=>{
      const gateway=health.find(v=>v.channel===kind);
      return <p key={kind}><b>{kind==='wechat'?'个人微信':'企业微信'}</b> · {gateway?(gateway.recent?(gateway.ready?'适配器已就绪':'网关在线，等待适配器就绪'):'网关心跳超时'):'尚未收到网关心跳'}
        {gateway&&<small>{gateway.seen_at} UTC</small>}</p>;
    })}{channels.map(c=><p key={c.channel+c.account}>{c.channel} · {c.account} → {c.member} · {c.reply_content?'回送共享答复':'仅发送办理通知'} <button disabled={busy} onClick={()=>bind('DELETE',c.channel,c.account,'')}>解除绑定</button></p>)}
    <form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget);bind('PUT',String(d.get('kind')),String(d.get('account')),String(d.get('member')),d.has('reply'));}}>
      <label>渠道<select name="kind"><option value="wechat">个人微信</option><option value="wecom">企业微信</option></select></label>
      <label>网关识别的外部用户 ID<input required name="account"/></label><label>站点成员 ID<input required name="member"/></label>
      <label><input style={{width:'auto'}} type="checkbox" name="reply"/> 在该私聊回送本案总控的共享答复</label>
      <button disabled={busy}>绑定账号</button></form></>}</section>}<output>{message}</output></article>;
}
