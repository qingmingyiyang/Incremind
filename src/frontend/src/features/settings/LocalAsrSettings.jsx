import { useEffect, useState } from 'react';
import { Button, Row } from '../../shared/ui';

export function LocalAsrSettings({ api, busy, run }) {
  const [models, setModels] = useState(null);
  const [error, setError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    api.listLocalAsrModels().then(value => {
      if (!Array.isArray(value)) throw new Error('invalid_local_asr_models');
      if (active) { setModels(value); setError(false); }
    }).catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [api, refresh]);
  useEffect(() => {
    if (models?.some(row => row.status === 'downloading')) {
      const timer = setTimeout(() => setRefresh(value => value + 1), 1500);
      return () => clearTimeout(timer);
    }
  }, [models, error]);
  return <section aria-label="本机 faster-whisper">
    <Row title="faster-whisper" readOnly sub={models?.find(row => row.current)?.label}/>
    {error && <Button variant="link" disabled={busy} onClick={() => setRefresh(value => value + 1)}>重试</Button>}
    {models?.map(row => <Row key={row.id} title={row.label || row.id} readOnly
      meta={row.downloaded ? '已下载' : row.status === 'downloading' ? '下载中' : undefined}
      trailing={!row.downloaded && <Button variant="outline" disabled={busy || row.status === 'downloading'} onClick={() => run(async () => {
        const result = await api.downloadLocalAsrModel(row.id);
        setModels(values => values?.map(value => value.id === row.id ? result : value));
        setRefresh(value => value + 1);
      })}>下载</Button>}/>)}
  </section>;
}
