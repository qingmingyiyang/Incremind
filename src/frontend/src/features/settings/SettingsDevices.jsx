import { useEffect, useRef, useState } from 'react';
import { Row, Icon, Button } from '../../shared/ui';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { formatLocalShortDate } from '../../shared/lib/time';
import { forgetDeviceCredential, readUserSpace, userStorageKey } from '../../shared/api/deviceTransport';
import { ANDROID_SHARE_HISTORY_SHELL, clientCapabilities, LATEST_ANDROID_SHELL } from '../../shared/lib/clientCapabilities';
import { postAndroidMessage } from './themeBootstrap';
import { devicesApi } from './devicesApi';
import { SettingsUsers } from './SettingsUsers';
import { DevicePairing } from './DevicePairing';
import { DeleteConfirmation } from './DeleteConfirmation';
import './SettingsSupport.css';
import { ExternalMemoryAccess } from './ExternalMemoryAccess';

export function SettingsDevices({ projectId, pairOnOpen = false }) {
  const { devicePairing, userAdmin, externalAgent, shell } = clientCapabilities();
  const canUpdate = shell !== null && shell < LATEST_ANDROID_SHELL;
  const [updateOpen, setUpdateOpen] = useState(false);
  const [value, setValue] = useState(null), [qr, setQr] = useState(null);
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [refresh, setRefresh] = useState(0);
  const gate = useRequestScope(userStorageKey(projectId)), scope = gate.scope;
  useEffect(() => {
    const token = gate.issue('load', scope);
    setValue(null); setQr(null); setBusy(false); setError(''); setUpdateOpen(false);
    devicesApi.list().then(result => { if (gate.isCurrent(token)) setValue(result); })
      .catch(() => { if (gate.isCurrent(token)) setError('读取未完成 · 重试'); });
    return () => { gate.invalidate('load'); gate.invalidate('write'); };
  }, [scope, refresh]);
  async function run(operation) {
    if (busy) return;
    const token = gate.issue('write', scope); if (!token) return;
    setBusy(true); setError('');
    try { await operation(token); }
    catch (reason) { if (gate.isCurrent(token)) setError(reason.code === 'device_delete_requires_revoked' ? '设备仍有效 · 先作废' : reason.status === 409 ? '设备已变化 · 刷新' : '操作未完成 · 重试'); }
    finally { if (gate.isCurrent(token)) setBusy(false); }
  }
  const pair = () => run(async token => {
    setQr(null); const result = await devicesApi.pair();
    if (gate.isCurrent(token)) setQr(result);
  });
  // 从设置首屏的扫码加设备进入时，设备列表读到后直接生成配对码
  const autoPair = useRef(pairOnOpen), pairArea = useRef(null);
  useEffect(() => {
    if (!value || !autoPair.current) return;
    autoPair.current = false;
    if (!devicePairing) return;
    pairArea.current?.scrollIntoView?.({ block: 'nearest' });
    pair();
  }, [value, devicePairing]);
  return <section className="settings-devices-layout">
    <section className="settings-current-devices" aria-label="当前空间设备"><h2>{readUserSpace() ? `${readUserSpace().name}的设备` : '设备'}<span className="settings-support-count">{value?.items.length ?? '—'}</span></h2>
    {error && <p role="alert">{error} <Button variant="link" onClick={() => setRefresh(value => value + 1)}>刷新</Button></p>}
    <div className="settings-card">{!value ? <span role="status">读取中</span> : value.items.map(device => <div className="settings-item" key={device.device_id}><Row dot={<span className="settings-glyph"><Icon name="person" size={18}/></span>} className="settings-device-row" readOnly title={<span className="settings-device-title">{device.name}{device.device_id === value.device_id && <span className="settings-support-tag">当前</span>}</span>}
      sub={device.revoked_at ? '已作废' : device.device_id === 'desktop' ? '本机' : formatLocalShortDate(device.last_seen_at)}
      trailing={<>{canUpdate && device.device_id === value.device_id && !device.revoked_at &&
        <Button variant="link" aria-expanded={updateOpen} onClick={() => setUpdateOpen(open => !open)}>应用可更新</Button>}
        {shell !== null && shell >= ANDROID_SHARE_HISTORY_SHELL && device.device_id === value.device_id && !device.revoked_at &&
          <Button variant="link" onClick={() => postAndroidMessage({ type: 'shareHistory' })}>分享记录</Button>}
        {!device.revoked_at && device.device_id !== 'desktop' && <button type="button" className="settings-device-revoke" disabled={busy} aria-label={`作废${device.name}`} onClick={() => run(async token => {
        const result = await devicesApi.revoke(device);
        if (!gate.isCurrent(token)) return;
        setValue(old => ({ ...old, items: old.items.map(row => row.device_id === device.device_id ? result : row) }));
        if (value.device_id === device.device_id) forgetDeviceCredential();
      })}>作废</button>}</>}/>
      {canUpdate && updateOpen && device.device_id === value.device_id && !device.revoked_at &&
        <p className="settings-expand">向管理员领取新版安装包。</p>}
      {device.revoked_at && device.device_id !== 'desktop' && <div className="settings-expand"><DeleteConfirmation key={`${device.device_id}:${device.revision}`} name={device.name}
        label={`删除${device.name}的设备记录`} consequence={`将永久删除 ${device.name} 的设备记录和配对记录，保留空间资料和访问记录。`} disabled={busy}
        onConfirm={() => run(async token => {
          const result = await devicesApi.remove(device);
          if (result?.deleted !== true || result.device_id !== device.device_id) throw new Error('device_delete_unconfirmed');
          if (gate.isCurrent(token)) setValue(old => ({ ...old, items: old.items.filter(row => row.device_id !== device.device_id) }));
        })}/></div>}
    </div>)}
    {devicePairing && <div className="settings-device-pair" ref={pairArea}><button type="button" disabled={busy || !value} onClick={pair}>{qr ? '重新生成' : '添加设备'}</button>
      <DevicePairing value={qr}/>
    </div>}</div>
    </section>
    {value?.mode === 'server' && userAdmin && <SettingsUsers projectId={projectId} androidInvites={value.mobile_available === true}/>}
    {value?.mode === 'server' && externalAgent && <ExternalMemoryAccess projectId={projectId}/>}
  </section>;
}
