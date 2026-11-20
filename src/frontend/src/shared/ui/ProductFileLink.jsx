import { useState } from 'react';
import { useRequestScope } from '../lib/useRequestScope';
import { clientCapabilities } from '../lib/clientCapabilities';
import { ANDROID_DOWNLOAD_LIMIT_MESSAGE } from '../lib/saveBlob';
import { downloadProductFile, isProductUrl, readDeviceCredential } from '../api/deviceTransport';

export function ProductFileLink({ href, name, scopeKey = href, children }) {
  const gate = useRequestScope(scopeKey), scope = gate.scope;
  const [error, setError] = useState('');
  async function download(event) {
    if (!readDeviceCredential() || !isProductUrl(href)) return;
    event.preventDefault(); setError('');
    const token = gate.issue('download', scope);
    try { await downloadProductFile(href, name, () => gate.isCurrent(token)); }
    catch (failure) {
      if (gate.isCurrent(token)) setError(failure.message === ANDROID_DOWNLOAD_LIMIT_MESSAGE
        ? failure.message : '原件未打开 · 重试');
    }
  }
  if (isProductUrl(href) && !clientCapabilities().download) return null;
  return <><a href={href} target="_blank" rel="noreferrer" onClick={download}>{children}</a>{error && <span role="alert">{error}</span>}</>;
}
