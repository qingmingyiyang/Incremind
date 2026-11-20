import { useEffect, useRef, useState } from 'react';
import { Button } from '../../shared/ui/Button';
import { deviceIdentity, isDeviceIdentity, userStorageKey } from '../../shared/api/deviceTransport';
import { readStoredJson, writeStoredJson } from '../../shared/lib/browserStorage';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { libraryApi } from '../library/libraryApi';
import { validateReviewInsight, writableReviewInsightProject } from '../library/reviewInsightAccess';
import { ModelConnectionForm } from '../settings/ProviderConnections';
import { settingsApi } from '../settings/settingsApi';

export function generationSourceAllowed(policy, itemId) {
  return typeof itemId === 'string' && policy?.source_id === itemId && policy.source_type === 'original_item'
    && Array.isArray(policy.allowed_purposes) && policy.allowed_purposes.includes('generation');
}

export function useFirstUseHint(kind, identity) {
  const key = userStorageKey(`first-use:${kind}`);
  const [hint, setHint] = useState(null);
  const last = useRef(null);
  useEffect(() => {
    if (!identity || last.current?.key === key && last.current.identity === identity) return;
    last.current = { key, identity };
    const unseen = readStoredJson(key).value !== true;
    if (unseen) writeStoredJson(key, true);
    setHint(unseen ? { key, identity } : null);
  }, [key, identity]);
  return Boolean(identity && hint?.key === key && hint.identity === identity);
}

export function FirstModelConnection({ settings, turn, projectId, retry, disabled, hint }) {
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [connected, setConnected] = useState(null);
  const pending = useRef(false);
  const actor = deviceIdentity();
  const gate = useRequestScope(`${actor.key}:${actor.revision}:${projectId}:${turn.id}`);
  const { scope } = gate;
  const row = settings.model.generation;
  const privateProjects = settings.privacy?.private_projects;
  if (!Array.isArray(privateProjects) || privateProjects.includes(projectId) || row.server_managed
      || settings.model.generation_mode?.mode !== 'api' || row.configured || !Number.isInteger(row.revision)) return null;

  async function run(operation) {
    if (pending.current) return;
    const request = gate.issue('save', scope);
    if (!request) return;
    pending.current = true; setBusy(true); setError('');
    try { await operation(); }
    catch (failure) { if (gate.isCurrent(request) && isDeviceIdentity(actor)) setError(failure.message); }
    finally { pending.current = false; if (gate.isCurrent(request) && isDeviceIdentity(actor)) setBusy(false); }
  }

  async function proceed(saved) {
    const request = gate.issue('allow', scope);
    const current = () => gate.isCurrent(request) && isDeviceIdentity(actor);
    if (!current()) return;
    const itemId = turn.receipt.remember.item_id;
    const [fresh, policy] = await Promise.all([settingsApi.load(), libraryApi.sourcePrivacy(projectId, itemId)]);
    if (!current()) return;
    const generation = fresh.model?.generation;
    if (!saved?.configured || generation?.revision !== saved.revision || generation.server_managed
        || fresh.model.generation_mode?.mode !== 'api' || !Array.isArray(fresh.privacy?.private_projects)
        || fresh.privacy.private_projects.includes(projectId) || !generationSourceAllowed(policy, itemId)) {
      throw new Error('设置已变化 · 重试');
    }
    if (!generation.allow_remote || !generation.enabled) {
      const enabled = await settingsApi.saveModel({ purpose: 'generation', baseUrl: generation.base_url, model: generation.model,
        apiKey: '', expectedRevision: generation.revision, allowRemote: true, enabled: true });
      if (current()) setConnected(enabled);
    }
    if (current()) await retry(turn, projectId);
  }

  return <div className="workbench-first-receipt">
    {hint && <p className="workbench-first-hint">接上模型，它会自己读完并整理。</p>}
    {connected ? <Button variant="primary" disabled={disabled || busy} onClick={() => run(() => proceed(connected))}>接入并开始整理</Button>
      : <ModelConnectionForm row={row} compact submitLabel="接入并开始整理" run={run} busy={disabled || busy} onSaved={async saved => {
        setConnected(saved);
        await proceed(saved);
      }}/>}
    {error && <p role="alert">{error}</p>}
  </div>;
}

export function FirstInsightReview({ insight, projectId, review, disabled, hint }) {
  const [loaded, setLoaded] = useState(null), [editing, setEditing] = useState(false), [text, setText] = useState('');
  const actor = deviceIdentity();
  const gate = useRequestScope(`${actor.key}:${actor.revision}:${projectId}:${insight.id}:${insight.revision}`);
  const { scope } = gate;
  useEffect(() => {
    const request = gate.issue('insight', scope);
    libraryApi.drill(projectId, 'insight', insight.id).then(data => {
      const detail = validateReviewInsight(data, { id: insight.id, project: projectId, fallbackProject: projectId });
      if (gate.isCurrent(request) && isDeviceIdentity(actor)) setLoaded({ scope, detail });
    }).catch(() => { if (gate.isCurrent(request)) setLoaded({ scope, error: true }); });
    return () => gate.invalidate('insight');
  }, [gate, scope]);
  const detail = loaded?.scope === scope ? loaded.detail : null;
  const owns = detail?.insight?.state === 'pending' && detail.insight.revision === insight.revision
    && writableReviewInsightProject(detail, projectId);
  const quote = detail?.evidence?.find(row => row.window?.quote)?.window.quote;
  const current = detail?.insight || insight;
  return <div className="workbench-first-receipt">
    {hint && <p className="workbench-first-hint">确认后才算记住。</p>}
    {loaded?.scope === scope && loaded.error && <p role="alert">依据未读取 · 打开逐条确认</p>}
    {editing ? <form onSubmit={async event => {
      event.preventDefault();
      if (owns && text.trim() && await review(current, 'edit', projectId, text.trim())) setEditing(false);
    }}>
      <textarea autoFocus aria-label="认识" value={text} onChange={event => setText(event.target.value)} disabled={disabled}/>
      <Button variant="primary" type="submit" disabled={disabled || !owns || !text.trim()}>保存</Button>
      <Button variant="link" disabled={disabled} onClick={() => setEditing(false)}>取消</Button>
    </form> : <>
      <p className="workbench-first-insight" data-user-content="">{current.text}</p>
      {quote && <blockquote data-user-content="">{quote}</blockquote>}
      <div className="workbench-first-actions">
        <Button variant="primary" disabled={disabled || !owns} onClick={() => review(current, 'confirm', projectId)}>确认</Button>
        <Button variant="outline" disabled={disabled || !owns} onClick={() => { setText(current.text); setEditing(true); }}>编辑</Button>
        <Button variant="outline" disabled={disabled || !owns} onClick={() => review(current, 'drop', projectId)}>丢弃</Button>
      </div>
    </>}
  </div>;
}
