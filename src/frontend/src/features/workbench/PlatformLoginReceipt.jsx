import { useEffect, useState } from 'react';
import { Button } from '../../shared/ui';
import { deviceIdentity, isDeviceIdentity, userStorageKey } from '../../shared/api/deviceTransport';
import { workspaceApi } from '../../shared/api/workspaceApi';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { platformSessionApi } from '../settings/platformSessionApi';
import { websiteFailure, websiteFailureEligible, websiteLoginRoute } from './websiteFailure';

export function PlatformLoginReceipt({ turn, projectId, retry, disabled, onNavigate, children }) {
  const memory = turn.receipt.remember, actor = deviceIdentity();
  const gate = useRequestScope(`${userStorageKey('website-receipt')}:${actor.revision}:${projectId}:${turn.id}:${memory.item_id}:${memory.error}`);
  const scope = gate.scope;
  const [read, setRead] = useState(null);
  const eligible = websiteFailureEligible(memory);
  useEffect(() => {
    if (!eligible) return;
    const controller = new AbortController(), token = gate.issue('website', scope);
    Promise.allSettled([workspaceApi.list(projectId), platformSessionApi.load(controller.signal)]).then(([items, sites]) => {
      const item = items.status === 'fulfilled' ? items.value.items?.find(row => row.id === memory.item_id) : null;
      const diagnosis = websiteFailure(memory, item, projectId);
      const status = diagnosis && sites.status === 'fulfilled' && sites.value.items?.find(row => row.platform === diagnosis.platform);
      if (gate.isCurrent(token) && isDeviceIdentity(actor))
        setRead({ scope, diagnosis, login: status?.saved === false });
    }).catch(() => {
      if (gate.isCurrent(token) && isDeviceIdentity(actor)) setRead({ scope, diagnosis: null });
    });
    return () => { controller.abort(); gate.invalidate('website'); };
  }, [eligible, scope]);
  if (!eligible) return children;
  if (read?.scope !== scope) return <span role="status">读取中</span>;
  if (!read.diagnosis) return children;
  const { platform, reason } = read.diagnosis;
  return <div className="workbench-original-status">
    <span role="alert">{reason}</span>
    {read.login && onNavigate && <Button variant="outline" disabled={disabled} onClick={() => {
      if (gate.isScopeCurrent(scope) && isDeviceIdentity(actor)) onNavigate('settings', websiteLoginRoute(turn, projectId, platform));
    }}>网站登录</Button>}
    <Button variant="link" disabled={disabled} onClick={() => {
      if (gate.isScopeCurrent(scope) && isDeviceIdentity(actor)) retry(turn, projectId);
    }}>重试</Button>
  </div>;
}
