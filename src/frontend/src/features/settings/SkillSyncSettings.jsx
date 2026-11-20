import { useEffect, useRef, useState } from 'react';
import { Row, Icon, Button, Switch } from '../../shared/ui';
import { deviceIdentity, isDeviceIdentity, readUserSpace } from '../../shared/api/deviceTransport';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { formatLocalShortDate } from '../../shared/lib/time';
import { devicesApi } from './devicesApi';
import { settingsApi } from './settingsApi';
import './SkillSyncSettings.css';

function preference(value) {
  if (!value || Object.keys(value).length !== 2 || !Number.isSafeInteger(value.revision)
    || value.revision < 0 || typeof value.usage_enabled !== 'boolean') throw new Error('skill_preferences_invalid');
  return value;
}

export function SkillUsageSwitch({ value, pending = false, saving = false, error, onChange, onReload }) {
  return <div aria-busy={pending || saving}>
    <Row readOnly title="读取使用记录" trailing={<Switch label="读取使用记录"
      checked={value?.usage_enabled === true} disabled={!value || pending || saving} onChange={onChange}/>}/>
    {(pending || saving) && <span role="status">{saving ? '保存中' : '读取中'}</span>}
    {error && <p role="alert">{error} · <Button variant="link" onClick={onReload}>
      {error === '设置已变化 · 刷新' ? '刷新' : '重试'}</Button></p>}
  </div>;
}

export function pairingCommand(value) {
  const url = new URL(value);
  const code = new URLSearchParams(url.hash.slice(1)).get('code');
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || !/^[A-Za-z0-9_-]+$/.test(code || '')) {
    throw new Error('pairing_link_invalid');
  }
  return { code, command: `apps\\sync\\incremind-sync.cmd pair --server ${url.origin} --code ${code}` };
}

export function SkillSyncSettings({ projectId, value, focus = false }) {
  const identity = deviceIdentity(), target = readUserSpace()?.user_id || '';
  const gate = useRequestScope(`${projectId}\0${identity.key}\0${identity.revision}\0${target}`), scope = gate.scope;
  const [open, setOpen] = useState(false), [response, setResponse] = useState(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState(null), [copied, setCopied] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [usage, setUsage] = useState(null), [usageRead, setUsageRead] = useState(0);
  const usageLocks = useRef(new Set());
  const syncButton = useRef(null);
  useEffect(() => {
    if (!focus) return;
    syncButton.current?.scrollIntoView({ block: 'nearest' });
    syncButton.current?.focus({ preventScroll: true });
  }, [focus, scope]);
  const currentUsage = usage?.scope === scope ? usage : null;
  const pairing = response?.scope === scope ? response.value : null;
  const expired = pairing && Date.parse(pairing.expires_at) <= now;

  useEffect(() => {
    setOpen(false); setResponse(null); setBusy(false); setError(null); setCopied(false); setUsage(null);
  }, [scope]);
  useEffect(() => {
    if (!open || usageLocks.current.has(scope)) return;
    const controller = new AbortController(), token = gate.issue('usage-read', scope);
    setUsage({ scope, pending: true });
    settingsApi.skillUsage(controller.signal).then(preference).then(value => {
      if (gate.isCurrent(token) && isDeviceIdentity(identity)) setUsage({ scope, value });
    }).catch(() => {
      if (!controller.signal.aborted && gate.isCurrent(token) && isDeviceIdentity(identity))
        setUsage({ scope, error: '读取未完成 · 重试' });
    });
    return () => { controller.abort(); gate.invalidate('usage-read'); };
  }, [open, scope, usageRead]);
  useEffect(() => {
    if (!pairing) return;
    const expires = Date.parse(pairing.expires_at);
    const timer = setInterval(() => {
      const time = Date.now();
      setNow(time);
      if (time >= expires) clearInterval(timer);
    }, 1000);
    return () => clearInterval(timer);
  }, [pairing]);

  async function pair() {
    if (busy || !isDeviceIdentity(identity)) return;
    const token = gate.issue('pair', scope);
    if (!token) return;
    gate.invalidate('copy');
    setBusy(true); setError(null); setResponse(null); setCopied(false);
    try {
      const result = await devicesApi.pair();
      const details = pairingCommand(result.url);
      if (!Number.isFinite(Date.parse(result.expires_at))) throw new Error('pairing_expiry_invalid');
      if (gate.isCurrent(token) && isDeviceIdentity(identity)) {
        setNow(Date.now());
        setResponse({ scope, value: { ...details, expires_at: result.expires_at } });
      }
    } catch {
      if (gate.isCurrent(token)) setError({ operation: 'pair', message: '配对未完成' });
    } finally {
      if (gate.isCurrent(token)) setBusy(false);
    }
  }

  function toggle() {
    setOpen(!open);
    if (!open && (!pairing || expired)) pair();
  }

  async function saveUsage(enabled) {
    if (!currentUsage?.value || currentUsage.pending || usageLocks.current.has(scope)
      || !isDeviceIdentity(identity)) return;
    const token = gate.issue('usage-write', scope);
    if (!token) return;
    usageLocks.current.add(scope); gate.invalidate('usage-read');
    setUsage({ scope, value: currentUsage.value, saving: true });
    try {
      const value = preference(await settingsApi.saveSkillUsage(enabled, currentUsage.value.revision));
      if (value.usage_enabled !== enabled || value.revision <= currentUsage.value.revision)
        throw new Error('skill_preferences_outdated');
      if (gate.isCurrent(token) && isDeviceIdentity(identity)) {
        gate.invalidate('usage-read'); setUsage({ scope, value });
      }
    } catch (reason) {
      if (gate.isCurrent(token) && isDeviceIdentity(identity)) {
        gate.invalidate('usage-read');
        setUsage({ scope, error: reason.status === 409 ? '设置已变化 · 刷新' : '操作未完成 · 重试' });
      }
    } finally { usageLocks.current.delete(scope); }
  }

  async function copy() {
    if (!pairing || expired || !isDeviceIdentity(identity)) return;
    const token = gate.issue('copy', scope);
    if (!token) return;
    setError(null);
    try {
      await navigator.clipboard.writeText(pairing.command);
      if (gate.isCurrent(token) && isDeviceIdentity(identity)) setCopied(true);
    } catch {
      if (gate.isCurrent(token)) setError({ operation: 'copy', message: '复制未完成' });
    }
  }

  const summary = value.devices.length ? value.devices.map(device => <span className="settings-sync-device" key={device.device_id}>
    <span data-user-content="">{device.name}</span>
    {device.last_sync_at ? <time dateTime={device.last_sync_at} title={device.last_sync_at}>{formatLocalShortDate(device.last_sync_at)}</time> : <span>尚未同步</span>}
    {device.result === 'conflict' && <span>冲突</span>}
  </span>) : '未配对';

  return <section className="settings-card" aria-label="同步设置">
    <Row dot={<span className="settings-glyph"><Icon name="download" size={18}/></span>} title="同步" label="同步" sub={summary}
      expanded={open} onOpen={toggle} trailing={<button ref={syncButton} type="button" className="settings-chevron" aria-label="同步配对" aria-expanded={open} onClick={toggle}><Icon name="chevron-down" size={16}/></button>}/>
    {open && <div className="settings-expand settings-sync-pairing" role="region" aria-label="同步配对" aria-busy={busy}>
      <SkillUsageSwitch value={currentUsage?.value} pending={currentUsage?.pending}
        saving={currentUsage?.saving || usageLocks.current.has(scope)} error={currentUsage?.error}
        onChange={saveUsage} onReload={() => setUsageRead(value => value + 1)}/>
      {busy && <span role="status">配对中</span>}
      {error && <p role="alert">{error.message} · <Button variant="link" disabled={busy || expired} onClick={error.operation === 'copy' ? copy : pair}>重试</Button></p>}
      {pairing && !expired && <>
        <div className="settings-facts"><Row readOnly title="配对码" meta={pairing.code}/></div>
        <label>命令<input className="settings-sync-command" aria-label="同步配对命令" readOnly value={pairing.command}
          onFocus={event => event.currentTarget.select()} onClick={event => event.currentTarget.select()}/></label>
        <div className="settings-sync-actions">
          <Button variant="outline" aria-label={copied ? '已复制' : '复制命令'} title={copied ? '已复制' : '复制命令'} onClick={copy}><Icon name={copied ? 'check' : 'copy'} size={16}/></Button>
          <Button variant="link" disabled={busy} onClick={pair}>重新生成</Button>
        </div>
      </>}
      {expired && <p role="status">已过期 · <Button variant="link" disabled={busy} onClick={pair}>重新生成</Button></p>}
    </div>}
  </section>;
}
