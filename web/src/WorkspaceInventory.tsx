import React, {useEffect, useState} from 'react';
import {Activity, Bell, Cable, Layers} from 'lucide-react';

type Tool = {name: string; title: string; category: string; access: 'read' | 'approval' | 'discovered'};
type Reading = {binding: string; kind: 'resource' | 'observation'; title: string; scope?: string;
  state: string; fields: Record<string, string | number | boolean>; reason?: string};
type Connection = {name: string; discovery: string; checked_at: number | null; readings?: Reading[]; tools?: Tool[]};
type Inventory = {connectors: Connection[]; alert: {enabled: boolean; received: number;
  latest: {source: string; status: string; at: string} | null}};
type Props = {api: (path: string, body?: unknown) => Promise<any>; manage: boolean; configure: () => void; compact?: boolean};
const categories: Record<string, string> = {resource: '资源', observation: '观测', event: '事件', tool: '工具'};
const alertState: Record<string, string> = {resolved:'已解除', observe:'观察待接单', unmatched:'未匹配接单规则'};
const access: Record<string, string> = {read: '可按案授权读取', approval: '需处置授权', discovered: '仅工具发现'};

export function WorkspaceInventory({api, manage, configure, compact = false}: Props) {
  const [value, setValue] = useState<Inventory>();
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    let timer: number;
    async function poll() {
      try {
        const next = await api('site/workspace');
        if (active) {setValue(next); setMessage('');}
      } catch {
        if (active) setMessage('暂时无法读取现场，系统会重试。');
      }
      if (active) timer = window.setTimeout(poll, 7000);
    }
    void poll();
    return () => {active = false; window.clearTimeout(timer);};
  }, []);
  return <section className="panel site-inventory" data-testid="site-workspace">
    <div className="panel-heading"><h2><Cable size={18}/>现场接入</h2>
      {manage && <button className="quiet" onClick={configure}>配置连接器</button>}</div>
    {message && <p role="status">{message}</p>}
    {!value ? <p>正在读取现场状态…</p> : <>
      {!value.connectors.length && <p>尚未接入 MCP 现场。连接后会在这里显示已发现的工具和实际读到的数据。</p>}
      {value.connectors.map(source => {
        const reachable = source.discovery === 'reachable';
        const stale = source.checked_at && Date.now() / 1000 - source.checked_at > 180;
        return <section className="inventory-source" key={source.name} data-testid={'connector-' + source.name}>
          <div className="panel-heading"><h3>{source.name}</h3><span className={reachable && !stale ? 'inventory-online' : 'muted'}>
            工具发现 · {stale ? '采样过期' : reachable ? '成功' : source.discovery === 'pending' ? '待检查' : '连接失败'}
          </span></div>
          {source.checked_at && <small>最近检查 {new Date(source.checked_at * 1000).toLocaleString()}</small>}
          {reachable && !stale && <><div className="inventory-readings">
            {(source.readings || []).map(reading => <div className="inventory-reading" key={reading.binding}>
              <h4>{reading.kind === 'resource' ? <Layers size={14}/> : <Activity size={14}/>} {reading.title}</h4>
              {reading.scope && <small><code>{reading.scope}</code></small>}
              {reading.state === 'verified' ? <dl>{Object.entries(reading.fields).map(([key, field]) =>
                <div key={key}><dt>{key}</dt><dd>{String(field)}</dd></div>)}</dl> : <p>已发现工具，现场读取未通过。</p>}
            </div>)}
          </div>
            {!source.readings?.length && <p className="muted">此连接未发布工作台读取项目。</p>}
            <details open={!compact ? undefined : false}><summary>已发现 {source.tools?.length || 0} 个工具</summary>
              {source.tools?.map(tool => <div className="inventory-tool" key={tool.name}><code>{tool.name}</code>
                <small>{categories[tool.category] || '工具'} · {access[tool.access]}</small>
                {manage && !compact && <CategoryEditor tool={tool} server={source.name} api={api} saved={setValue}/>}
              </div>)}</details></>}
        </section>;
      })}
      <section className="inventory-source"><h3><Bell size={15}/> 事件入口</h3>
        <p>{value.alert.enabled ? value.alert.latest ? '已收到真实告警' : '入口已启用，等待首条告警' : '告警入口未启用'}</p>
        {value.alert.latest && <small>最近来源 {value.alert.latest.source} · {alertState[value.alert.latest.status] || '告警触发'} · {value.alert.latest.at} UTC</small>}
      </section>
      {manage && !compact && value.connectors.length > 0 && <button disabled={busy} onClick={async () => {
        setBusy(true);
        try {setValue(await api('site/workspace/refresh', {}));}
        catch {setMessage('现场刷新失败，请检查连接后重试。');}
        finally {setBusy(false);}
      }}>{busy ? '正在刷新…' : '刷新现场数据'}</button>}
    </>}
  </section>;
}


function CategoryEditor({tool, server, api, saved}: {tool: Tool; server: string; api: Props['api']; saved: (v: Inventory) => void}) {
  const [category, setCategory] = useState(tool.category);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  async function change(suggest: boolean) {
    setBusy(true); setMessage('');
    const path = 'site/workspace/' + encodeURIComponent(server) + (suggest ? '/suggest-category' : '/category');
    try {
      const result = await api(path, {tool: tool.name, category});
      if (suggest) {setCategory(result.category); setMessage('模型建议 ' + categories[result.category] + '，请确认后保存。');}
      else {saved(result); setMessage('类别已保存');}
    } catch (error) {setMessage(String(error));}
    finally {setBusy(false);}
  }
  return <details className="inventory-category"><summary>整理类别</summary>
    <select aria-label={tool.name + ' 显示类别'} value={category} onChange={e => setCategory(e.target.value)}>
      {Object.entries(categories).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select>
    <button disabled={busy} onClick={() => void change(true)}>让模型建议</button>
    <button disabled={busy} onClick={() => void change(false)}>保存类别</button>
    {message && <small role="status">{message}</small>}
  </details>;
}
