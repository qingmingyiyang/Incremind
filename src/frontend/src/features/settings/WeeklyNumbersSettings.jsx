import { useEffect, useState } from 'react';
import { Button, Icon, Row, WeeklyNumbers, WeeklyNumbersHistory } from '../../shared/ui';
import { deviceIdentity, isDeviceIdentity } from '../../shared/api/deviceTransport';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { validateWeeklyNumbers, weeklyNumbersDescription } from '../../shared/lib/weeklyNumbers';
import { libraryApi } from '../library/libraryApi';

const unknown = { inputs: null, confirmed: null, used_methods: null, median_days_to_first_use: null };

export function WeeklyNumbersSettings({ scopeKey }) {
  const gate = useRequestScope(scopeKey), scope = gate.scope;
  const [loaded, setLoaded] = useState(null), [retry, setRetry] = useState(0), [open, setOpen] = useState(false);
  useEffect(() => {
    const token = gate.issue('read', scope), actor = deviceIdentity(), controller = new AbortController();
    setLoaded(null); setOpen(false);
    libraryApi.weeklySummary(null, { signal: controller.signal }).then(value => {
      validateWeeklyNumbers(value);
      if (gate.isCurrent(token) && isDeviceIdentity(actor)) setLoaded({ scope, value });
    }).catch(() => {
      if (!controller.signal.aborted && gate.isCurrent(token) && isDeviceIdentity(actor)) setLoaded({ scope, error: true });
    });
    return () => controller.abort();
  }, [scope, retry]);
  const current = loaded?.scope === scope ? loaded : null, value = current?.value;
  return <section className="settings-card settings-weekly-numbers" aria-label="每周数字" aria-busy={!current}>
    <Row readOnly={!value} expanded={value ? open : undefined} onOpen={() => setOpen(old => !old)}
      label={`本周数字 · ${weeklyNumbersDescription(value?.metrics ?? unknown)}`}
      title={<span className="settings-weekly-title"><WeeklyNumbers metrics={value?.metrics ?? unknown}/>
        {value && <Icon name={open ? 'chevron-down' : 'chevron-right'} size={16}/>}</span>}/>
    {current?.error && <p className="library-error" role="alert">读取未完成 · <Button variant="link" onClick={() => setRetry(old => old + 1)}>重新读取</Button></p>}
    {open && value && <WeeklyNumbersHistory weeks={value.weeks}/>}
  </section>;
}
