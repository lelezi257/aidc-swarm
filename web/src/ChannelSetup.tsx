import {StandardChannelForm} from '../upstream/features/settings/modules/channels/forms/StandardChannelForm';
import {useForm} from '../upstream/components/form';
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
    <WecomConfiguration disabled={busy||!state} save={async values=>{
      if(!state)return;setBusy(true);
      try{const wecom=await api('site/channel-setup/wecom',{revision:state.wecom.revision,...values});
        setState(current=>current&&({...current,wecom}));setMessage('机器人凭据已保存，可在渠道状态检查网关连接。');return true;
      }catch(e){setMessage(String(e));return false;}finally{setBusy(false);}
    }}/><output>{message}</output></details>;
}

type Credentials={bot_id:string;secret:string};
const items=[
  {name:'bot_id',label:'企业微信 Bot ID',component:'input',required:true},
  {name:'secret',label:'机器人 Secret',component:'input',type:'password',required:true,
    passwordVisibilityLabels:{show:'显示密钥',hide:'隐藏密钥'}}
] as const;
const rules={bot_id:[{validator:(value:string)=>value.trim()?undefined:'请输入机器人 ID'}],
  secret:[{validator:(value:string)=>value.trim()?undefined:'请输入机器人密钥'}]};
function WecomConfiguration({disabled,save}:{disabled:boolean;save:(values:Credentials)=>Promise<boolean|void>}){
  const form=useForm({initialValues:{bot_id:'',secret:''}});
  return <form onSubmit={async e=>{e.preventDefault();if(disabled)return;
    const result=form.validate();if(result.valid && await save(result.values))form.reset({bot_id:'',secret:''});
  }}><StandardChannelForm controller={{form,saving:disabled}} items={items} rules={rules}/>
    <button disabled={disabled} type="submit">保存机器人配置</button></form>;
}
