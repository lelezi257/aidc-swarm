import React,{createContext,useContext,useMemo,useRef} from 'react';
import {Cpu,LayoutTemplate,MessagesSquare,Network} from 'lucide-react';
import i18next from 'i18next';
import {initReactI18next} from 'react-i18next';
import zh from '../upstream/i18n/locales/zh.json';
import en from '../upstream/i18n/locales/en.json';
import {SettingsPageLayout} from '../upstream/features/settings/SettingsPageLayout';
import {SettingsServicesProvider} from '../upstream/features/settings/services/SettingsServicesProvider';
import {Models} from './Models';
import {Site} from './Site';
import {StationInitialization} from './StationInitialization';
import {ChannelsModule} from '../upstream/features/settings/modules/channels/ChannelsModule';
import '../upstream/styles/foundation.css';
import '../upstream/styles/themes/default/light.css';
import './native-shell.css';

i18next.use(initReactI18next).init({lng:'zh',fallbackLng:'en',initImmediate:false,
  resources:{zh:{translation:{...zh,aidc:{newCase:'新任务',models:'模型与凭据',channels:'消息渠道',site:'站点接入',initialization:'站点初始化'}}},
  en:{translation:{...en,aidc:{newCase:'New task',models:'Model connections',channels:'Channels',site:'Site integrations',initialization:'Site initialization'}}}},
  interpolation:{escapeValue:false}});
type Props={api:(path:string,data?:unknown)=>Promise<any>;token:string;select:(id:string)=>void;manage:boolean;initial:string};
const SiteContext=createContext<Props|null>(null);
function ModelPanel(){const p=useContext(SiteContext)!;return <Models api={p.api} manage={p.manage}/>;}
function ChannelPanel(){
  const props=useContext(SiteContext)!;
  const [configured,setConfigured]=React.useState(false),[error,setError]=React.useState('');
  React.useEffect(()=>{
    let mounted=true;
    if(props.manage)props.api('site/native-channels').then(v=>mounted&&setConfigured(v.configured))
      .catch(e=>mounted&&setError(String(e)));
    return ()=>{mounted=false;};
  },[props.manage]);
  return <><Site {...props} channelOnly/>{error&&<p role="alert">{error}</p>}
    {configured&&<section><h2>WorkSwarm 消息网关</h2><ChannelsModule/></section>}</>;
}
function SitePanel(){return <Site {...useContext(SiteContext)!}/>;}
function InitializationPanel(){const p=useContext(SiteContext)!;return <StationInitialization api={p.api} manage={p.manage}/>;}
const modules=[{id:'initialization',icon:LayoutTemplate,panel:InitializationPanel},{id:'models',icon:Cpu,panel:ModelPanel},{id:'channels',icon:MessagesSquare,panel:ChannelPanel},
  {id:'site',icon:Network,panel:SitePanel}].map(({id,icon,panel})=>({id,titleKey:'aidc.'+id,icon,
  sections:[{id, separatedRows:true,items:[{id,component:'custom' as const,render:panel}]}]}));
export function ProductSettings(props:Props){
  React.useLayoutEffect(()=>{
    const root=document.documentElement;
    root.dataset.theme='default';root.dataset.colorMode='light';
    return ()=>{delete root.dataset.theme;delete root.dataset.colorMode;};
  },[]);
  const apiRef=useRef(props.api);apiRef.current=props.api;
  const revisions=useRef(new Map<string,string>());
  const request=useMemo(()=>async (method:string,p:any)=>{
    if(method.startsWith('channel.')){
      const channel=method.split('.')[1];
      const result=await apiRef.current('site/native-channels/'+method,{params:p,revision:revisions.current.get(channel)});
      if(result.revision)revisions.current.set(channel,result.revision);
      return result;
    }
    if(method!=='config.validate_model') throw Error('本站未启用此设置接口 '+method);
    const verdict=await apiRef.current('models/validate',{label:p.model,model:p.model,endpoint:p.api_base,api_key:p.api_key});
    if(!verdict.ok)throw Error(verdict.result);
    return verdict;
  },[]);
  const definition=useMemo(()=>({id:'aidc',compositionMode:'extended' as const,modules,
    accessPolicy:{evaluate:()=>({level:'editable' as const})}}),[]);
  return <SiteContext.Provider value={props}><SettingsServicesProvider isConnected connectionState="ready" request={request}>
    <SettingsPageLayout definition={definition} initialModuleId={props.initial}/>
  </SettingsServicesProvider></SiteContext.Provider>;
}
