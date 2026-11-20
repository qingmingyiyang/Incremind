import { afterAll, expect, it } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import SettingsPage from '@src/features/settings/SettingsPage';
import { devicesApi } from '@src/features/settings/devicesApi';
import { settingsApi } from '@src/features/settings/settingsApi';
import { forgetDeviceCredential, saveDeviceCredential } from '@src/shared/api/deviceTransport';

const nativeFetch = globalThis.fetch;
const origin = 'http://127.0.0.1:8001';
let server;

afterAll(async () => {
  cleanup(); forgetDeviceCredential(); globalThis.fetch = nativeFetch;
  if (server && server.exitCode === null) {
    const closed = once(server, 'close');
    server.kill();
    await closed;
  }
});

it('pairs through the actual settings row and reads the real sync projection after a report', async () => {
  const repository = resolve(process.cwd(), '../..');
  const work = join(repository, 'work/r');
  await mkdir(work, { recursive: true });
  const runtime = await mkdtemp(join(work, 'sync-settings-'));
  let diagnostics = '', exited = false;
  server = spawn(join(repository, '.venv/Scripts/python.exe'), [
    join(repository, 'tests/frontend/integration-settings/sync_http_server.py'), runtime,
  ], { cwd: repository, windowsHide: true, env: { ...process.env }, stdio: ['ignore', 'ignore', 'pipe'] });
  server.stderr.setEncoding('utf8');
  server.stderr.on('data', text => { diagnostics = (diagnostics + text).slice(-6000); });
  server.once('exit', () => { exited = true; });
  server.once('error', reason => { diagnostics = String(reason); exited = true; });
  const deadline = Date.now() + 90000;
  while (!diagnostics.includes('Uvicorn running on http://127.0.0.1:8001')) {
    if (exited) throw new Error(`isolated_sync_server_exited: ${diagnostics}`);
    if (Date.now() >= deadline) throw new Error(`isolated_sync_server_timeout: ${diagnostics}`);
    await new Promise(resolveWait => setTimeout(resolveWait, 100));
  }
  // 仅补齐 Node 的同源地址和标头，所有响应来自真实生产 HTTP 接口。
  const requests = [];
  globalThis.fetch = async (input, options = {}) => {
    const response = await nativeFetch(new URL(input, origin), {
      ...options, headers: { ...Object.fromEntries(new Headers(options.headers)), Origin: origin },
    });
    requests.push([new URL(input, origin).pathname, response.status]);
    return response;
  };
  const login = await devicesApi.login('sync-ui', 'Y3-ui-test-password');
  saveDeviceCredential(login);
  const initial = await settingsApi.load();
  expect(initial.skill_sync.devices).toEqual([]);
  render(<SettingsPage projectId="inbox" initialSection="connect"/>);
  const syncRow = await screen.findByRole('button', { name: '同步', exact: true });
  await act(async () => { fireEvent.click(syncRow); });
  let command;
  try {
    command = await screen.findByRole('textbox', { name: '同步配对命令' });
  } catch {
    const expanded = screen.getByRole('button', { name: '同步', exact: true }).getAttribute('aria-expanded');
    const detail = screen.queryByRole('region', { name: '同步配对' })?.textContent
      .replace(/[A-Za-z0-9_-]{43}/g, '[redacted]');
    throw new Error(`sync_pairing_command_missing: ${JSON.stringify({ requests, expanded, detail })}`);
  }
  expect(screen.getByRole('button', { name: '重新生成' })).toBeEnabled();
  const match = command.value.match(/^apps\\sync\\incremind-sync\.cmd pair --server http:\/\/127\.0\.0\.1:8001 --code ([A-Za-z0-9_-]+)$/);
  if (!match) throw new Error('sync_pairing_command_invalid');
  let projected;
  await act(async () => {
    const paired = await devicesApi.exchange(match[1], '同步测试电脑');
    if (typeof paired.key !== 'string' || !paired.device?.device_id) throw new Error('sync_pairing_exchange_invalid');
    const headers = { Authorization: `Bearer ${paired.key}`, Origin: origin, 'Content-Type': 'application/json' };
    const manifest = await nativeFetch(`${origin}/api/v2/skill-sync/manifest`, { headers });
    expect(manifest.status).toBe(200);
    projected = (await settingsApi.load()).skill_sync.devices;
    expect(projected.map(device => [device.name, device.last_sync_at, device.result]))
      .toEqual([['同步测试电脑', null, null]]);
    const reported = await nativeFetch(`${origin}/api/v2/skill-sync/reports`, {
      method: 'POST', headers, body: JSON.stringify({ items: [] }),
    });
    expect(reported.status).toBe(200);
    projected = (await settingsApi.load()).skill_sync.devices;
    expect(projected[0].result).toBe('synced');
    expect(Number.isFinite(Date.parse(projected[0].last_sync_at))).toBe(true);
  });
  cleanup();
  render(<SettingsPage projectId="inbox" initialSection="connect"/>);
  expect(await screen.findByText('同步测试电脑')).toBeInTheDocument();
  expect(screen.getByTitle(projected[0].last_sync_at)).toHaveAttribute('dateTime', projected[0].last_sync_at);
  expect(screen.queryByRole('textbox', { name: '同步配对命令' })).toBeNull();
});
