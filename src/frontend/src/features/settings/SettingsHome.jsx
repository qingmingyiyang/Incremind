import { useEffect, useRef, useState } from 'react';
import { Button, Icon, StatusDot } from '../../shared/ui';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { userStorageKey } from '../../shared/api/deviceTransport';
import { clientCapabilities } from '../../shared/lib/clientCapabilities';
import { compareDateValues, formatLocalShortDate } from '../../shared/lib/time';
import { LOCAL_GENERATION_HINT, REMOTE_PROCESSING_HINT } from '../../shared/lib/privacyMessages';
import { listMemorySnapshots } from './localMemoryVaultApi';
import { devicesApi } from './devicesApi';
import { platformSessionApi } from './platformSessionApi';
import { localGenerationStatus } from './localGenerationStatus';
import { ModelConnectionForm, providerPresetFor } from './ProviderConnections';
import { connectDeepSeekGeneration, officialDeepSeekAddress, selectConnectionPurpose, DEEPSEEK_ASR } from './deepseekPurpose';
import { providerConnectionsApi } from './providerConnectionsApi';
import { useProviderOperations } from './useProviderOperations';
import { EgressSwitch } from './EgressSwitch';
import { saveEgress } from './modelEgress';

// 第一层收起的其余用途，名称与模型组一致
const OTHER_PURPOSES = [['vision', '识图'], ['asr', '转写'], ['embedding', '向量'], ['rerank', '重排'], ['search', '搜索']];
const OTHER_GROUPS = ['privacy', 'project', 'data', 'connect', 'devices'];

// 其余用途里正在使用外接服务的用途；收起的一行据此写现状
export function externalPurposes(model) {
  return OTHER_PURPOSES.map(([key]) => key).filter(key => {
    const row = model[key];
    if (!row) return false;
    if (key === 'vision') return row.mode === 'remote' && row.configured === true;
    if (key === 'embedding') return (row.mode || 'remote') === 'remote' && row.configured === true;
    if (key === 'asr') return row.server_managed === true ? row.available === true : row.has_api_key === true;
    return row.configured === true;
  });
}

function externalProvider(row, purpose, connections) {
  const saved = connections.find(connection => connection.id === row.provider_connection?.id);
  if (saved) return saved.name;
  if (purpose === 'asr') return row.provider_id === DEEPSEEK_ASR ? 'DeepSeek' : row.server_managed ? row.provider_name : 'Hy-ASR';
  if (officialDeepSeekAddress(row.base_url)) return 'DeepSeek';
  if (purpose === 'vision' && /oxr/i.test(row.model || '')) return 'OXR';
  return row.provider_name || (URL.canParse(row.base_url || '') ? new URL(row.base_url).hostname : row.provider);
}

function providerName(model, connectionName) {
  const mode = model.generation_mode.mode, baseUrl = model.generation.base_url || '';
  if (mode === 'local') return { text: '本机', user: false };
  if (mode === 'subscription') return { text: 'ChatGPT 订阅', user: false };
  if (connectionName) return { text: connectionName, user: true };
  if (model.generation.provider_name) return { text: model.generation.provider_name, user: true };
  const preset = providerPresetFor(baseUrl);
  if (preset.id !== 'custom') return { text: preset.name, user: true };
  return { text: URL.canParse(baseUrl) ? new URL(baseUrl).host : baseUrl || '—', user: true };
}

function providerStatus(model) {
  const row = model.generation;
  const dot = row.configured ? 'done' : 'unverified';
  if (model.generation_mode.mode === 'local') return { label: localGenerationStatus(model.generation_mode.local_readiness).label, dot };
  if (row.provider_connection?.available === false) return { label: '连接不可用', dot: 'failed' };
  if (row.configured) return { label: row.server_managed ? '服务器共享' : '配置已保存', dot };
  return { label: '待接入', dot };
}

function ModelText({ value, empty }) {
  return value ? <span className="settings-home-value" data-user-content="">{value}</span> : <span className="settings-home-value">{empty}</span>;
}

// 回车或离开输入框即保存；Esc 放弃本次输入。每次写入结束后回到当前已保存的值
function ModelNameField({ label, value, placeholder, busy, onCommit }) {
  const [draft, setDraft] = useState(value);
  const submitted = useRef(null);
  useEffect(() => { if (!busy) { setDraft(value); submitted.current = null; } }, [busy, value]);
  function commit(text) {
    if (busy) return;
    const next = text.trim();
    if (next === value || !next && !placeholder) { setDraft(value); return; }
    if (submitted.current === next) return;
    submitted.current = next;
    onCommit(next);
  }
  return <input aria-label={label} placeholder={placeholder} value={draft} disabled={busy}
    onChange={event => setDraft(event.target.value)} onBlur={event => commit(event.currentTarget.value)}
    onKeyDown={event => {
      if (event.nativeEvent.isComposing) return;
      if (event.key === 'Enter') { event.preventDefault(); commit(event.currentTarget.value); }
      else if (event.key === 'Escape') { event.preventDefault(); setDraft(value); }
    }}/>;
}

function ModelSelect({ label, value, models, busy, onCommit }) {
  return <select aria-label={label} value={value} disabled={busy} onChange={event => onCommit(event.target.value)}>
    {label === '快模型' && <option value="">主模型</option>}
    {value && !models.some(model => model.id === value) && <option value={value} data-user-content="">{value}</option>}
    {models.map(model => <option key={model.id} value={model.id} data-user-content="">{model.name || model.id}</option>)}
  </select>;
}

function Layer({ caption, children }) {
  return <section className="settings-home-layer"><h2 className="settings-caption">{caption}</h2>{children}</section>;
}

function ModelLayer({ model, api, run, busy, onModels }) {
  const row = model.generation, mode = model.generation_mode.mode;
  const local = mode === 'local', direct = mode === 'api' && !row.server_managed;
  const scopeKey = userStorageKey('settings-deepseek-model');
  const gate = useRequestScope(scopeKey), scope = gate.scope;
  const [changingKey, setChangingKey] = useState(false);
  const [connections, setConnections] = useState([]), [catalog, setCatalog] = useState(null);
  const journal = useProviderOperations();
  const connectionId = row.provider_connection?.id;
  const connectionRevision = row.provider_connection?.revision;
  useEffect(() => {
    const controller = new AbortController();
    if (direct) providerConnectionsApi.list(controller.signal)
      .then(result => { if (!controller.signal.aborted && Array.isArray(result.items)) setConnections(result.items); })
      .catch(() => { if (!controller.signal.aborted) setConnections([]); });
    return () => controller.abort();
  }, [direct, connectionId, connectionRevision]);
  useEffect(() => {
    if (mode !== 'subscription' || !row.configured) return;
    const controller = new AbortController();
    api.fastModels(controller.signal).then(result => { if (!controller.signal.aborted) setCatalog(result.items); })
      .catch(() => { if (!controller.signal.aborted) setCatalog(null); });
    return () => controller.abort();
  }, [api, mode, row.configured, row.subscription_binding?.account]);
  const activeConnection = connections.find(connection => connection.id === connectionId && connection.revision === connectionRevision);
  const preset = providerPresetFor(row.base_url);
  const external = externalPurposes(model);
  const services = [...new Set(external.map(purpose => externalProvider(model[purpose], purpose, connections)).filter(Boolean))];
  const others = <Button variant="row" className="settings-home-purposes" onClick={() => onModels()}>
    <span>{OTHER_PURPOSES.map(([, label]) => label).join(' · ')}</span>
    {services.length > 0 && <span className="settings-home-state" data-user-content="">{services.join(' · ')}</span>}
  </Button>;
  if (direct && !row.configured && !connectionId) return <Layer caption="模型"><div className="settings-card settings-home-card">
    <div className="settings-home-connect"><ModelConnectionForm row={row} mode={mode} preset={preset} api={api} run={run} busy={busy} compact/></div>
    {others}
  </div></Layer>;
  const name = providerName(model, activeConnection?.name), status = providerStatus(model);
  const fastModel = row.fast_model?.configured ? row.fast_model.model : '';
  const saveGeneration = next => run(async () => {
    const saved = activeConnection && officialDeepSeekAddress(activeConnection.base_url)
      ? await connectDeepSeekGeneration({ row, generationMode: model.generation_mode, baseUrl: row.base_url,
        model: next, key: '', current: () => gate.isScopeCurrent(scope) && userStorageKey('settings-deepseek-model') === scopeKey })
      : await api.saveModel({ purpose: 'generation', baseUrl: row.base_url, model: next, apiKey: '',
        allowRemote: row.allow_remote === true, enabled: row.enabled === true, expectedRevision: row.revision });
    if (!Number.isInteger(saved?.revision) || saved.revision <= row.revision) throw Object.assign(new Error('保存结果未核对 · 重试'), { code: 'invalid_response' });
  });
  const saveFast = next => run(() => api.saveFastModel({ model: next || null, expectedRevision: row.fast_model?.revision ?? 0,
    expectedGenerationRevision: row.revision, expectedModeRevision: model.generation_mode.revision }));
  const chooseConnectedModel = next => run(() => selectConnectionPurpose(activeConnection, 'generation', next, row.revision, model.generation_mode.revision));
  const provider = <><StatusDot state={status.dot}/>
    <span className="settings-home-name" data-user-content={name.user ? '' : undefined}>{name.text}</span>
    <span className="settings-home-state">{status.label}</span></>;
  // 已采用连接的模型通过同一连接重新采用，服务器共享生成模型由管理员分配
  const generation = activeConnection && row.configured && !officialDeepSeekAddress(activeConnection.base_url)
    ? <ModelSelect label="生成模型" value={row.model} models={activeConnection.models.map(id => ({ id }))} busy={busy || !journal.ready || Boolean(journal.error) || journal.commands.length > 0} onCommit={chooseConnectedModel}/>
    : direct && (!connectionId || activeConnection && officialDeepSeekAddress(activeConnection.base_url)) ? <ModelNameField label="生成模型" value={row.model || ''} busy={busy} onCommit={saveGeneration}/>
      : mode === 'subscription' && catalog ? <ModelSelect label="生成模型" value={row.model} models={catalog} busy={busy || !row.configured}
        onCommit={next => run(() => api.saveSubscriptionModel(next, row.revision))}/>
        : <ModelText value={local ? model.generation_mode.local_model : row.model} empty="—"/>;
  const fast = row.server_managed
    ? <ModelSelect label="快模型" value={fastModel} models={(row.allowed_models || []).map(id => ({ id }))} busy={busy || !row.configured} onCommit={saveFast}/>
    : mode === 'api' ? <ModelNameField label="快模型" value={fastModel} placeholder="主模型" busy={busy} onCommit={saveFast}/>
      : mode === 'subscription' && catalog ? <ModelSelect label="快模型" value={fastModel} models={catalog} busy={busy || !row.configured} onCommit={saveFast}/>
        : <ModelText value={local ? row.model : fastModel} empty="主模型"/>;
  return <Layer caption="模型"><div className="settings-card settings-home-card">
    {direct ? <div className="settings-home-line">{provider}<Button variant="outline" aria-expanded={changingKey} disabled={busy}
      onClick={() => connectionId && !officialDeepSeekAddress(row.base_url) ? onModels('provider-connection') : setChangingKey(old => !old)}>换密钥</Button></div>
      : <Button variant="row" className="settings-home-line" onClick={() => onModels('generation')}>{provider}</Button>}
    {direct && changingKey && <div className="settings-home-connect"><ModelConnectionForm row={row} mode={mode} preset={preset} api={api} run={run} busy={busy} compact={officialDeepSeekAddress(row.base_url)} onSaved={() => setChangingKey(false)}/></div>}
    <div className="settings-home-line"><span className="settings-home-label">生成</span>{generation}
      <EgressSwitch label="生成外发" title={local ? LOCAL_GENERATION_HINT : REMOTE_PROCESSING_HINT} checked={!local && row.allow_remote === true}
        disabled={busy || local} onChange={next => run(() => saveEgress(api, model, 'generation', next))}/></div>
    <div className="settings-home-line"><span className="settings-home-label">快模型</span>{fast}</div>
    {others}
  </div></Layer>;
}

// 首屏第二、三层的现状取自各组现有的读取接口；某一项读不到时该处不写，入口照常
function useHomeFacts() {
  const gate = useRequestScope(userStorageKey('settings-home')), scope = gate.scope;
  const [facts, setFacts] = useState({});
  useEffect(() => {
    const token = gate.issue('facts', scope);
    setFacts({});
    const keep = (name, valid) => value => { if (gate.isCurrent(token) && valid(value)) setFacts(old => ({ ...old, [name]: value })); };
    const skip = () => {};
    devicesApi.list().then(keep('devices', value => Array.isArray(value?.items))).catch(skip);
    platformSessionApi.load().then(keep('platforms', value => Array.isArray(value?.items))).catch(skip);
    listMemorySnapshots().then(keep('snapshots', value => Array.isArray(value?.snapshots))).catch(skip);
    return () => gate.invalidate('facts');
  }, [scope]);
  return facts;
}

export function SettingsHome({ value, projects, groups, api, run, busy, onEnter }) {
  const facts = useHomeFacts();
  const scanPlatform = facts.platforms?.items.find(row => row.qr_available === true)?.platform;
  const latest = facts.snapshots && [...facts.snapshots.snapshots].sort((left, right) => compareDateValues(left.created_at, right.created_at)).at(-1);
  const privateProjects = value.privacy?.private_projects;
  const states = {
    privacy: Array.isArray(privateProjects) ? `私密项目 ${privateProjects.length}` : '',
    project: String(projects.length),
    data: facts.snapshots ? latest ? `备份 ${formatLocalShortDate(latest.created_at)}` : '暂无备份' : '',
    connect: facts.platforms ? `网站 ${facts.platforms.items.filter(row => row.saved === true).length}` : '',
    devices: facts.devices ? String(facts.devices.items.filter(row => !row.revoked_at).length) : '',
  };
  return <div className="settings-home">
    <ModelLayer model={value.model} api={api} run={run} busy={busy} onModels={purpose => onEnter('model', purpose)}/>
    <Layer caption="常用"><div className="settings-home-quick">
      {facts.devices && clientCapabilities().devicePairing && <Button variant="outline" onClick={() => onEnter('devices', 'pair')}><Icon name="scan"/>扫码加设备</Button>}
      {scanPlatform && <Button variant="outline" onClick={() => onEnter('connect', scanPlatform)}><Icon name="scan"/>扫码登录网站</Button>}
      {facts.snapshots && <Button variant="outline" onClick={() => onEnter('data', 'import')}><Icon name="download"/>导入备份</Button>}
    </div></Layer>
    <Layer caption="其他"><div className="settings-card settings-home-card">{OTHER_GROUPS.map(key => <Button key={key} variant="row" onClick={() => onEnter(key)}>
      <span>{groups[key]}</span>{states[key] && <span className="settings-home-state">{states[key]}</span>}</Button>)}</div></Layer>
  </div>;
}
