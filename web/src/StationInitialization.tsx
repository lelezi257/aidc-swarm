import React, {useEffect, useState} from 'react';
import {Cable, ChevronDown, Cpu, LayoutTemplate, Save} from 'lucide-react';
import './station.css';

type Api = (path: string, body?: unknown) => Promise<any>;
type Connection = {name: string; preset: string; enabled: boolean; url: string; candidate: string;
  mode: string; credential_ref: string; roles: Record<string, string>; read_bindings?: unknown[]};
type TeamRole = {name: string; specialty: string; enabled: boolean};
type Fallback = {primary: string; backup: string; timeout_minutes: number};
type Shift = Fallback & {starts: string; ends: string; severity: string};
type AdmissionRule = {name: string; labels: Record<string, string>};
type Ingress = {enabled: boolean; source: string; admission: 'observe' | 'auto' | 'off'; rules: AdmissionRule[]};
type Template = {revision: number; model: {enabled: boolean; label: string; model: string; endpoint: string; api_key: string};
  connectors: Connection[]; assets: string[]; team: Record<string, TeamRole>; ingress: Ingress;
  notification: {mode: string; fallback: Fallback | null; shift: Shift | null}; recovery: string};
type Asset = {id: string; kind: string; title: string; summary: string; body: string; version: string; source: string};
type ItemResult = {state: string; detail: string};
type Config = {template: Template; results: Record<string, ItemResult>; assets: Asset[];
  candidates: {name: string; roles: string[]; recovery: boolean}[];
  employees: {id: string; name: string}[];
  identities: {name: string; role: string}[]; notification_recipients: string[]; mcp_origins: string[]; credential_references: string[]};
const labels: Record<string, string> = {adx: 'ADX', kubernetes: 'Kubernetes', prometheus: 'Prometheus',
  loki: 'Loki', grafana:'Grafana', slurm:'Slurm', custom: '自定义 MCP'};
const roleLabels: Record<string, string> = {chief: '总控', investigator: '现场调查', verifier: '独立复验'};
const stateLabels: Record<string, string> = {enabled: '已启用', failed: '配置失败', pending: '待补配置', disabled: '未启用'};

function State({result}: {result?: ItemResult}) {
  if (!result) return null;
  return <p role="status" className={'station-status station-' + result.state}>
    <b>{stateLabels[result.state]}</b><span>{result.detail}</span>
  </p>;
}

function ConnectionEditor({row, config, update, result, remove}: {row: Connection; config: Config;
  update: (value: Connection) => void; result?: ItemResult; remove?: () => void}) {
  const candidate = config.candidates.find(c => c.name === row.candidate);
  const title = labels[row.preset];
  const [bindingDraft,setBindingDraft]=useState(JSON.stringify(row.read_bindings||[],null,2));
  const [bindingError,setBindingError]=useState('');
  return <section className="station-connector" aria-label={title + ' 连接器'}>
    <div className="station-row-title"><div><Cable size={16}/><b>{title}</b><small>{row.name || '新增'}</small></div>
      <label className="station-toggle"><input type="checkbox" checked={row.enabled}
        onChange={e => update({...row, enabled: e.target.checked})}/>启用 {title}</label></div>
    {row.preset === 'custom' && <label>连接名称<input value={row.name} readOnly={result?.state === 'enabled' || result?.state === 'disabled'} onChange={e => update({...row, name: e.target.value})}/></label>}
    {config.candidates.length > 0 && <label>预登记现场连接<select aria-label="预登记现场连接" value={row.candidate}
      onChange={e => update({...row, candidate: e.target.value, mode: 'read', roles: {}})}>
      <option value="">使用 MCP 服务地址</option>{config.candidates.map(c => <option key={c.name} value={c.name}>{c.name}</option>)}</select></label>}
    {row.candidate ? <>
      {candidate?.recovery && <label>连接用途<select value={row.mode} onChange={e => update({...row, mode: e.target.value})}>
        <option value="read">只读取证</option><option value="recovery">取证与已授权的恢复动作</option></select></label>}
      {candidate?.roles.length ? <details><summary>连接器的员工授权</summary>
        {candidate.roles.map(slot => <label key={slot}>{roleLabels[slot] || slot}
          <select aria-label={roleLabels[slot] || slot} value={row.roles[slot] || (slot in roleLabels ? slot : '')}
            onChange={e => update({...row, roles: {...row.roles, [slot]: e.target.value}})}>
            <option value="">选择本站员工</option><option value="investigator">模板现场调查员</option>
            <option value="verifier">模板独立复验员</option>
            {(config.employees || []).map(person => <option key={person.id} value={person.id}>{person.name}</option>)}
          </select></label>)}
      </details> : null}
    </> : <div className="station-fields">
      <label>MCP 服务地址<input type="url" value={row.url} onChange={e => update({...row, url: e.target.value})}/></label>
      <label>MCP 凭据引用<select value={row.credential_ref} onChange={e => update({...row, credential_ref: e.target.value})}>
        <option value="">服务无需认证</option>
        {row.credential_ref&&!config.credential_references?.includes(row.credential_ref)&&<option value={row.credential_ref} disabled>{row.credential_ref}（未配置）</option>}
        {config.credential_references?.map(name=><option key={name}>{name}</option>)}
      </select></label>
      <details><summary>发布只读取证绑定</summary>
        <p>粘贴连接器提供的读取绑定 JSON。绑定指定员工、现场对象和工作台字段。仅显式声明只读的工具可以发布。</p>
        <label>读取绑定 JSON<textarea rows={6} value={bindingDraft} onChange={e=>{
          const value=e.target.value;setBindingDraft(value);
          try {
            const bindings=JSON.parse(value);
            if(!Array.isArray(bindings))throw Error('需要 JSON 数组');
            e.target.setCustomValidity('');setBindingError('');update({...row, read_bindings:bindings});
          } catch {
            e.target.setCustomValidity('请输入有效的读取绑定 JSON 数组');setBindingError('请输入有效的读取绑定 JSON 数组');
          }
        }}/></label>{bindingError&&<small role="status">{bindingError}</small>}
      </details>
    </div>}
    <State result={result}/>{remove && <button type="button" onClick={remove}>移出模板</button>}
  </section>;
}

function DutyFields({value, members, update}: {value: Fallback; members: string[]; update: (value: Fallback) => void}) {
  return <div className="station-fields">
    <label>主班<select aria-label="主班" value={value.primary} onChange={e => update({...value, primary: e.target.value})}>
      <option value="">选择成员</option>{members.map(name => <option key={name}>{name}</option>)}</select></label>
    <label>升级接收人<select aria-label="升级接收人" value={value.backup} onChange={e => update({...value, backup: e.target.value})}>
      <option value="">选择备班</option>{members.map(name => <option key={name}>{name}</option>)}</select></label>
    <label>升级时限（分钟）<input type="number" min="1" max="1440" value={value.timeout_minutes}
      onChange={e => update({...value, timeout_minutes: Number(e.target.value)})}/></label>
  </div>;
}

export function StationInitialization({api, manage, single = false, onSaved}: {api: Api; manage: boolean;
  single?: boolean; onSaved?: () => void}) {
  const [config, setConfig] = useState<Config>();
  const [draft, setDraft] = useState<Template>();
  const [target, setTarget] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!manage) return;
    let active = true;
    api('site/initialization').then((data: Config) => {if (active) { setConfig(data); setDraft(data.template); }})
      .catch(e => {if (active) setNotice(String(e));});
    return () => {active = false;};
  }, [manage]);
  if (!manage) return <p>站点管理员可以编辑初始化配置。</p>;
  if (!draft || !config) return <p role="status">{notice || '正在读取站点模板…'}</p>;
  const current = draft;
  const data = config;
  const recipients = data.identities.filter(p => p.role === 'admin' || p.role === 'edit').map(p => p.name);
  const alerts = data.identities.filter(p => p.role === 'alert');
  function patch(value: Partial<Template>) {setDraft({...current, ...value});}
  async function save() {
    const connections = single ? current.connectors.filter(row => row.name === target) : current.connectors;
    if (single && connections.length !== 1) return;
    setNotice(''); setBusy(true);
    try {
      const value = await api('site/initialization' + (single ? '/connector' : ''),
        {...current, connectors: connections});
      const latest = await api('site/initialization');
      setConfig({...latest, ...value});
      setDraft({...current, revision: value.template.revision, model: {...current.model, api_key: ''}});
      setNotice('配置结果已更新');
      onSaved?.();
    } catch (error) {setNotice(String(error));}
    finally {setBusy(false);}
  }
  function createConnector() {
    const names = new Set(current.connectors.map(c => c.name));
    let suffix = 1;
    while (names.has('custom-' + suffix)) suffix += 1;
    const name = 'custom-' + suffix;
    patch({connectors: [...current.connectors, {name, preset: 'custom', candidate: '', enabled: true,
      url: 'http://127.0.0.1:8080/mcp', mode: 'read', credential_ref: '', roles: {}}]});
    if (single) setTarget(name);
  }
  const model = current.model;
  return <article className="station-editor">
    {!single && <header className="station-heading"><LayoutTemplate size={19}/>
      <p>选择模型、连接器、经验和员工，再配置接单及值班。填写后可一次保存并启用。</p></header>}
    <form onSubmit={e => {e.preventDefault(); void save();}}>
      <fieldset disabled={busy} className="station-fields-root">
        {!single && <section className="station-section"><h2><Cpu size={18}/> 模型与凭据</h2>
          <label className="station-toggle"><input type="checkbox" checked={model.enabled}
            onChange={e => patch({model: {...model, enabled: e.target.checked}})}/>由模板设置默认模型</label>
          <div className="station-fields">
            <label>显示名称<input value={model.label} onChange={e => patch({model: {...model, label: e.target.value}})}/></label>
            <label>模型 ID<input value={model.model} onChange={e => patch({model: {...model, model: e.target.value}})}/></label>
            <label>模型 API 地址<input value={model.endpoint} onChange={e => patch({model: {...model, endpoint: e.target.value}})}/></label>
            <label>模型 API Key<input type="password" autoComplete="new-password" value={model.api_key}
              placeholder="留空时沿用已测试的相同配置" onChange={e => patch({model: {...model, api_key: e.target.value}})}/></label>
          </div><State result={data.results.model}/></section>}
        <section className="station-section"><h2><Cable size={18}/> MCP 连接器</h2>
          <p>直接填写 MCP 地址可连接并检查目录。部署人可预置凭据引用，值班员只需选择名称。</p>
          {data.mcp_origins?.length?<p>站点许可来源 · {data.mcp_origins.join('、')}</p>:
            <p>站点尚未许可手填地址。请部署人设置 <code>AIDC_MCP_ORIGINS</code>，重启后再保存。</p>}
          {single && <label>选择要修改的连接<select value={target} onChange={e => setTarget(e.target.value)}>
            <option value="">选择连接器</option>{current.connectors.map(row => <option key={row.name} value={row.name}>
              {labels[row.preset]} · {row.name}</option>)}</select></label>}
          {current.connectors.map((row, i) => (!single || target === row.name) && <ConnectionEditor key={i} row={row} config={data}
            result={data.results['mcp:' + row.name]} update={value => {
              patch({connectors: current.connectors.map((c, pos) => pos === i ? value : c)});
              if (single && value.name !== row.name) setTarget(value.name);
            }} remove={row.preset === 'custom' && !single ? () => patch({connectors: current.connectors.filter((_, pos) => pos !== i)}) : undefined}/>)}
          <button type="button" onClick={createConnector}>添加 MCP 连接器</button>
        </section>
        {!single && <>
          <section className="station-section"><details open><summary>Skill 与知识 <span>{current.assets.length} 份已选</span><ChevronDown size={14}/></summary>
            {data.assets.map(asset => <div className="station-asset" key={asset.id}>
              <label className="station-toggle"><input type="checkbox" checked={current.assets.includes(asset.id)}
                onChange={e => patch({assets: e.target.checked ? [...current.assets, asset.id] : current.assets.filter(a => a !== asset.id)})}/>
                {asset.title} <small>{asset.kind === 'skill' ? 'Skill' : '知识'} · {asset.version}</small></label>
              <p>{asset.summary}</p><details><summary>查看正文</summary><pre>{asset.body}</pre></details>
            </div>)}</details><State result={data.results.assets}/></section>
          <section className="station-section"><details open><summary>HyperAgent 与专项员工<ChevronDown size={14}/></summary>
            {Object.entries(current.team).map(([key, row]) => <div className="station-asset" key={key}>
              <label className="station-toggle"><input type="checkbox" checked={row.enabled}
                onChange={e => patch({team: {...current.team, [key]: {...row, enabled: e.target.checked}}})}/>启用{roleLabels[key]}</label>
              <label>员工名称<input value={row.name} onChange={e => patch({team: {...current.team, [key]: {...row, name: e.target.value}}})}/></label>
              <label>职责<textarea value={row.specialty}
                onChange={e => patch({team: {...current.team, [key]: {...row, specialty: e.target.value}}})}/></label></div>)}
          </details><State result={data.results.team}/></section>
          <section className="station-section"><h2>告警入口、值班与处置</h2>
            <label className="station-toggle"><input type="checkbox" checked={current.ingress.enabled}
              onChange={e => patch({ingress: {...current.ingress, enabled: e.target.checked}})}/>启用 Alertmanager Webhook</label>
            {current.ingress.enabled && <><label>已登记告警来源<select aria-label="已登记告警来源" value={current.ingress.source}
              onChange={e => patch({ingress: {...current.ingress, source: e.target.value}})}>
              <option value="">任何本站告警身份</option>{alerts.map(p => <option key={p.name}>{p.name}</option>)}</select></label>
              <code>{location.origin}/api/alerts/alertmanager</code></>}
            {current.ingress.enabled && <AdmissionEditor value={current.ingress} update={ingress => patch({ingress})}/>}
            <State result={data.results.ingress}/>
            <label>通知渠道<select value={current.notification.mode}
              onChange={e => patch({notification: {...current.notification, mode: e.target.value}})}>
              <option value="inbox">仅站内收件箱</option><option value="site">站内与已登记的外部渠道</option></select></label>
            {current.notification.mode === 'site' && <p>已登记 Webhook 接收人 {data.notification_recipients.join('、') || '暂无'}。企业微信沿用「消息渠道」的账号绑定。</p>}
            <label className="station-toggle"><input type="checkbox" checked={!!current.notification.fallback}
              onChange={e => patch({notification: {...current.notification, fallback: e.target.checked ?
                {primary: recipients[0] || '', backup: recipients[1] || '', timeout_minutes: 10} : null}})}/>配置兜底与超时升级</label>
            {current.notification.fallback && <DutyFields value={current.notification.fallback} members={recipients}
              update={fallback => patch({notification: {...current.notification, fallback}})}/>}
            <label className="station-toggle"><input type="checkbox" checked={!!current.notification.shift}
              onChange={e => patch({notification: {...current.notification, shift: e.target.checked ? {
                primary: recipients[0] || '', backup: recipients[1] || '', timeout_minutes: 10, severity: '*',
                starts: new Date().toISOString(), ends: new Date(Date.now() + 28800000).toISOString()} : null}})}/>设置首个值班时段</label>
            {current.notification.shift && <>
              <DutyFields value={current.notification.shift} members={recipients}
                update={value => patch({notification: {...current.notification, shift: {...current.notification.shift!, ...value}}})}/>
              <div className="station-fields">{(['starts', 'ends', 'severity'] as const).map((key, pos) =>
                <label key={key}>{['班次开始（含时区）', '班次结束（含时区）', '告警级别（* 为全部）'][pos]}<input value={current.notification.shift![key]}
                  onChange={e => patch({notification: {...current.notification, shift: {...current.notification.shift!, [key]: e.target.value}}})}/></label>)}</div>
            </>}
            <State result={data.results.notification}/>
            <label>恢复策略<select value={current.recovery} onChange={e => patch({recovery: e.target.value})}>
              <option value="approval">由人审批后执行</option><option value="preauthorized">允许命中站点预授权条件的固定动作</option></select></label>
          </section>
        </>}
      </fieldset>
      <footer className="station-footer"><button type="submit" className="primary" disabled={busy || single && !target}>
        <Save size={16}/>{busy ? '正在校验和启用…' : single ? '保存这项连接器' : '保存并启用'}</button>
        <span role="status">{notice}</span></footer>
    </form>
  </article>;
}

function AdmissionEditor({value, update}: {value: Ingress; update: (value: Ingress) => void}) {
  function replaceRule(index: number, rule: AdmissionRule) {
    update({...value, rules: value.rules.map((entry, position) => position === index ? rule : entry)});
  }
  return <>
    <label>告警接单方式<select value={value.admission}
      onChange={event => update({...value, admission: event.target.value as Ingress['admission']})}>
      <option value="off">关闭接单 · 已建工单继续接收更新</option>
      <option value="observe">观察 · 由值班员决定是否建单</option>
      <option value="auto">自动接单 · 按匹配规则派给 HyperAgent</option>
    </select></label>
    {value.admission !== 'off' && <div className="station-asset">
      <p>同一规则的标签须全部匹配。接单方式独立于现场恢复权限。</p>
      {value.rules.map((rule, index) => <section key={index} className="station-connector">
        <label>接单规则名称<input value={rule.name} onChange={event => replaceRule(index, {...rule, name: event.target.value})}/></label>
        {Object.entries(rule.labels).map(([label, match], position) => <div key={position} className="station-fields">
          <label>标签名<input value={label} onChange={event => {
            const key = event.target.value;
            if (key !== label && key in rule.labels) return;
            replaceRule(index, {...rule, labels: Object.fromEntries(Object.entries(rule.labels).map(
              ([name, text]) => [name === label ? key : name, text]))});
          }}/></label>
          <label>匹配值<input value={match} onChange={event => replaceRule(
            index, {...rule, labels: {...rule.labels, [label]: event.target.value}})}/></label>
          <button type="button" onClick={() => replaceRule(index, {...rule, labels: Object.fromEntries(
            Object.entries(rule.labels).filter(([name]) => name !== label))})}>移除标签</button>
        </div>)}
        {Object.keys(rule.labels).length === 0 && <p>此规则匹配所有已授权来源的新告警。</p>}
        <button type="button" disabled={'' in rule.labels} onClick={() => replaceRule(index, {...rule, labels: {...rule.labels, '': ''}})}>添加匹配标签</button>
        <button type="button" onClick={() => update({...value, rules: value.rules.filter((_, position) => position !== index)})}>删除接单规则</button>
      </section>)}
      <button type="button" onClick={() => update({...value, rules: [...value.rules, {name: '新接单规则', labels: {alertname: ''}}]})}>添加接单规则</button>
    </div>}
  </>;
}
