import React,{useEffect,useState} from 'react';
import {QRCodeSVG} from 'qrcode.react';
type Setup={wecom:{revision:number};wechat:{phase:string;qr?:{kind:string;value:string}}};
export function ChannelSetup({api}:{api:(path:string,body?:unknown)=>Promise<any>}){
  const [state,setState]=useState<Setup>(),[message,setMessage]=useState(''),[busy,setBusy]=useState(false);
  useEffect(()=>{let live=true;let timer:number;async function poll(){try{const v=await api('site/channel-setup');if(live)setState(v)}catch(e){if(live)setMessage(String(e))}if(live)timer=window.setTimeout(poll,3500)}poll();return()=>{live=false;clearTimeout(timer)}},[]);
  const qr=state?.wechat.qr;
  return <details><summary>连接微信和企业微信</summary><h3>个人微信扫码</h3>
    {qr?.kind==='encode'?<QRCodeSVG value={qr.value} size={180} marginSize={3}/>:qr?.kind==='data_url'&&/^data:image\/(png|jpeg|webp);base64,/.test(qr.value)?<img alt="网关登录二维码" width={180} src={qr.value}/>:qr?.kind==='url'&&qr.value.startsWith('https://')?<a href={qr.value} target="_blank" rel="noreferrer">打开网关提供的登录二维码</a>:
    <p>{state?.wechat.phase==='success'?'设备登录成功':'等待本站个人微信网关提供扫码信息。'}</p>}
    <h3>企业微信机器人</h3><small>当前配置版本 {state?.wecom.revision||0} · 受管网关自动载入新版本</small>
    <form onSubmit={async e=>{e.preventDefault();if(!state)return;const f=e.currentTarget;setBusy(true);
      try{const v=await api('site/channel-setup/wecom',{revision:state.wecom.revision,...Object.fromEntries(new FormData(f))});setState({...state,wecom:v});f.reset();setMessage('机器人凭据已保存，可在渠道状态检查网关连接。')}catch(e){setMessage(String(e))}finally{setBusy(false)}}}>
    <label>企业微信 Bot ID<input name="bot_id" autoComplete="off" required/></label><label>机器人 Secret<input name="secret" type="password" autoComplete="new-password" required/></label>
    <button disabled={busy||!state}>保存机器人配置</button></form><output>{message}</output></details>;
}
