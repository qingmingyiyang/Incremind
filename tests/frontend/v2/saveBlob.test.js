import { MessageChannel } from 'node:worker_threads';
import { expect, it } from 'vitest';
import { clientCapabilities } from '@src/shared/lib/clientCapabilities';
import { ANDROID_DOWNLOAD_LIMIT, ANDROID_DOWNLOAD_LIMIT_MESSAGE, saveBlob } from '@src/shared/lib/saveBlob';

function connectMessagePorts() {
  const { port1, port2 } = new MessageChannel();
  const messages = [];
  const terminal = new Promise(resolve => {
    port2.on('message', value => {
      const message = JSON.parse(value);
      messages.push(message);
      if (['finish', 'abort'].includes(message.phase)) resolve(messages);
    });
  });
  globalThis.IncremindNative = port1;
  return {
    terminal,
    close() {
      delete globalThis.IncremindNative;
      port1.close();
      port2.close();
    },
  };
}

it('keeps the browser download attributes and return value', async () => {
  const seen = [];
  const observe = event => {
    event.preventDefault();
    seen.push([event.target.download, event.target.rel, event.target.href]);
  };
  document.addEventListener('click', observe);
  try {
    const href = 'data:text/plain,notes';
    const result = await saveBlob(new Blob(['notes']), '记录.txt', { browserUrl: href });
    expect(result).toEqual({ size_bytes: 5, filename: '记录.txt' });
    expect(seen).toEqual([['记录.txt', 'noreferrer', href]]);
    expect(document.querySelector('a[download]')).toBeNull();
  } finally {
    document.removeEventListener('click', observe);
  }
});

it('sends ordered Base64 chunks bounded by 512 KiB through the real message channel', async () => {
  const bridge = connectMessagePorts();
  try {
    const bytes = new Uint8Array(384 * 1024 + 3).map((_, index) => index % 253);
    const blob = new Blob([bytes], { type: 'application/octet-stream' });
    expect(await saveBlob(blob, '文件.bin', { android: true })).toEqual({ size_bytes: bytes.length, filename: '文件.bin' });
    const messages = await bridge.terminal;
    expect(messages.map(message => message.phase)).toEqual(['begin', 'chunk', 'chunk', 'finish']);
    expect(messages[0]).toMatchObject({ type: 'download', name: '文件.bin', mime: 'application/octet-stream', size: bytes.length });
    expect(new Set(messages.map(message => message.id)).size).toBe(1);
    const chunks = messages.slice(1, -1);
    expect(chunks.map(chunk => [chunk.index, chunk.data.length])).toEqual([[0, 512 * 1024], [1, 4]]);
    expect(Buffer.concat(chunks.map(chunk => Buffer.from(chunk.data, 'base64')))).toEqual(Buffer.from(bytes));
  } finally { bridge.close(); }
});

it('aborts a transfer if the call site stops accepting the file while reading it', async () => {
  const bridge = connectMessagePorts();
  try {
    let current = true;
    const saving = saveBlob(new Blob(['notes']), '记录', { android: true, isCurrent: () => current });
    current = false;
    expect(await saving).toBeUndefined();
    expect((await bridge.terminal).map(message => message.phase)).toEqual(['begin', 'abort']);
  } finally { bridge.close(); }
});

it('reports oversized Android files and keeps a missing shell bridge silent', async () => {
  const oversized = new Blob([new Uint8Array(ANDROID_DOWNLOAD_LIMIT + 1)]);
  await expect(saveBlob(oversized, '文件', { android: true })).rejects.toThrow(ANDROID_DOWNLOAD_LIMIT_MESSAGE);
  await expect(saveBlob(new Blob(['notes']), '文件', { android: true })).resolves.toBeUndefined();
});

it('enables file actions starting at the Android shell that implements them', () => {
  try {
    Object.defineProperty(navigator, 'userAgent', { configurable: true, value: 'IncremindAndroid/1' });
    expect(clientCapabilities()).toMatchObject({ recording: false, download: false, shell: 5 });
    Object.defineProperty(navigator, 'userAgent', { configurable: true, value: 'IncremindAndroid/1 IncremindShell/6' });
    expect(clientCapabilities()).toMatchObject({ recording: true, download: true, shell: 6 });
  } finally { delete navigator.userAgent; }
});
