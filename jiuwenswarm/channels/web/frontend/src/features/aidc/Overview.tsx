import React,{useEffect,useState} from 'react';

type Summary={id:string;goal:string;updated:string;origin:string;pending:number;waiting:boolean;scope:string[];evidence_count:number;
  active:number;handoff:boolean;unsettled:number;closed:boolean;has_execution:boolean;mine:boolean;owner:string|null};
type Ready={model:string;chief:boolean;workers:number;connectors:number;channel_bindings:number};
type Props={api:(path:string)=>Promise<any>;select:(id:string)=>void;manage:boolean;navigate:(page:string)=>void};
const t=(zh:string,en:string)=>document.documentElement.lang==='en'?en:zh;

function stage(c:Summary) {
  if(c.unsettled)return t('待核查现场','Check site receipt');
  if(c.handoff)return t('等待接班确认','Awaiting handoff');
  if(c.pending)return t('待审批','Awaiting approval');
  if(c.closed)return t('已结案','Closed');
  if(c.waiting)return t('员工等待确认','Worker awaiting confirmation');
  if(c.has_execution)return t('待独立复验','Awaiting independent verification');
  if(c.active)return t('正在办理','In progress');
  return t('待值班人跟进','Operator follow-up');
}

export function Overview({api,select,manage,navigate}:Props){
  const [cases,setCases]=useState<Summary[]>([]),[error,setError]=useState('');
  const [readiness,setReadiness]=useState<Ready>(),[filter,setFilter]=useState('all'),[search,setSearch]=useState('');
  useEffect(()=>{let alive=true;let timer:number;async function load(){
    try{const v=await api('overview');if(alive){setCases(v);setError('');}}
    catch(e){if(alive){setCases([]);setError(String(e));}}
    if(alive)timer=window.setTimeout(load,5000);
  }load();return()=>{alive=false;window.clearTimeout(timer);};},[]);
  useEffect(()=>{let live=true;if(manage)api('site/readiness').then(v=>{if(live)setReadiness(v);}).catch(e=>live&&setError(String(e)));
    return()=>{live=false;};},[manage]);
  const filters=[
    ['all',t('全部','All')],['mine',t('我负责','Assigned to me')],['review',t('待人工处理','Needs attention')],
    ['open',t('未结案','Open')],['closed',t('已结案','Closed')],
  ];
  const normalized=search.trim().toLowerCase();
  const visible=cases.filter(c=>(filter==='all'||(filter==='mine'&&c.mine)||(filter==='review'&&(c.waiting||c.unsettled||c.pending||c.handoff))
    ||(filter==='open'&&!c.closed)||(filter==='closed'&&c.closed))&&(!normalized||
    [c.id,c.goal,c.owner,...c.scope].join(' ').toLowerCase().includes(normalized)));
  return <article><h1>值班总览</h1><div className="metrics">
    <section><small>可见任务</small><b>{cases.length}</b></section><section><small>待审批动作</small><b>{cases.reduce((v,c)=>v+c.pending,0)}</b></section>
    <section><small>{t('待核查的现场动作','Unsettled site actions')}</small><b>{cases.reduce((v,c)=>v+c.unsettled,0)}</b></section></div>
    {readiness&&<details className="setup-panel" open={!cases.length && (!readiness.chief||!readiness.workers)}>
      <summary>{t('站点配置','Site setup')}</summary><div className="setup-links">
        <button onClick={()=>navigate('models')}>{t('模型与凭据','Model connection')}<small>{
          readiness.model==='missing'?t('尚未配置','Not configured'):readiness.model==='tested'?t('默认连接已通过工具测试','Default connection tested'):
          t('已配置，可测试工具调用','Configured; tool test available')}</small></button>
        <button onClick={()=>navigate('team')}>HyperAgent<small>{readiness.chief?t('已启用','Enabled'):t('待启用','Needs setup')} · {readiness.workers} {t('位专项员工','workers')}</small></button>
        <button onClick={()=>navigate('site')}>{t('现场与渠道','Site and channels')}<small>{readiness.connectors} MCP · {readiness.channel_bindings} {t('个账号绑定','account bindings')}</small></button>
      </div></details>}
    <h2>最近任务</h2><div className="case-filters" aria-label={t('筛选工单','Case filters')}>
      {filters.map(([key,label])=><button key={key} aria-pressed={filter===key} onClick={()=>setFilter(key)}>{label}</button>)}
    </div><input type="search" aria-label={t('查找工单','Find cases')} placeholder={t('搜索工单号、现象、对象或负责人','Search cases, symptoms, resources or owners')} value={search} onChange={e=>setSearch(e.target.value)}/>
    {!visible.length&&<p>{cases.length?t('没有符合条件的任务。','No matching cases.'):'本站没有你能查看的任务。'}</p>}
    {visible.map(c=><button className="case-row" key={c.id} onClick={()=>select(c.id)}>
      <span className="case-meta">{c.id.slice(0,12)} <b>{stage(c)}</b></span><strong>{c.goal}</strong>
      <small>{c.origin==='alert'?'监控告警':'人工委托'} · {c.owner||t('待认领','Unassigned')} · {c.evidence_count} 项现场回执 · {c.updated} UTC</small>
      {c.scope.map(k=><small key={k}>{k}</small>)}</button>)}<output role="status">{error}</output></article>;
}
