import { postAndroidMessage } from '../../features/settings/themeBootstrap';

export const ANDROID_DOWNLOAD_LIMIT = 64 * 1024 * 1024;
export const ANDROID_DOWNLOAD_LIMIT_MESSAGE = '文件过大 · 在网页版下载';
const ANDROID_CHUNK_SIZE = (512 * 1024 / 4) * 3;

function toBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(',') + 1));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

function saveInBrowser(blob, name, existingUrl) {
  const href = existingUrl || URL.createObjectURL(blob);
  const link = document.createElement('a');
  try {
    link.href = href;
    link.download = name;
    link.rel = 'noreferrer';
    document.body.appendChild(link);
    link.click();
  } finally {
    link.remove();
    if (!existingUrl) setTimeout(() => URL.revokeObjectURL(href), 1000);
  }
}

export async function saveBlob(blob, filename, { android = false, isCurrent = () => true, browserUrl, signal } = {}) {
  const active = () => !signal?.aborted && isCurrent();
  if (!active()) return;
  const name = filename || '原件';
  if (!android) {
    saveInBrowser(blob, name, browserUrl);
  } else {
    if (blob.size > ANDROID_DOWNLOAD_LIMIT) throw new RangeError(ANDROID_DOWNLOAD_LIMIT_MESSAGE);
    const id = crypto.randomUUID();
    const send = (phase, fields) => postAndroidMessage({ type: 'download', id, phase, ...fields });
    if (!send('begin', { name, mime: blob.type || 'application/octet-stream', size: blob.size })) return;
    let finished = false;
    try {
      for (let offset = 0, index = 0; offset < blob.size; offset += ANDROID_CHUNK_SIZE, index += 1) {
        if (!active()) return;
        const data = await toBase64(blob.slice(offset, offset + ANDROID_CHUNK_SIZE));
        if (!active() || !send('chunk', { index, data })) return;
      }
      finished = send('finish');
      if (!finished) return;
    } finally {
      if (!finished) send('abort');
    }
  }
  return { size_bytes: blob.size, filename: name };
}
