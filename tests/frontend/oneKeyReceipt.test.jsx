import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { mkdirSync, mkdtempSync, readFileSync } from 'node:fs';
import { createServer } from 'node:net';
import path from 'node:path';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { Workbench } from '@src/features/workbench/Workbench';
import SettingsPage from '@src/features/settings/SettingsPage';
import { countRestBudget } from '@src/shared/lib/restBudget';
import { settingsApi } from '@src/features/settings/settingsApi';
import { deviceIdentity, forgetDeviceCredential, isDeviceIdentity, saveDeviceCredential } from '@src/shared/api/deviceTransport';

const repo = path.resolve(process.cwd(), '../..');
const electron = globalThis.electronAPI;
let root, base, server;

async function request(route, method = 'GET', body) {
  const response = await fetch(base + route, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  expect(response.status).toBeLessThan(300);
  return response.json();
}

beforeAll(async () => {
  const listener = createServer().listen(0, '127.0.0.1');
  await once(listener, 'listening');
  const { port } = listener.address();
  await new Promise((resolve, reject) => listener.close(error => error ? reject(error) : resolve()));
  const work = path.join(repo, 'work');
  mkdirSync(work, { recursive: true });
  root = mkdtempSync(path.join(work, 'DS5-'));
  base = `http://127.0.0.1:${port}`;
  const executable = path.join(repo, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  server = spawn(executable, [path.join(repo, 'tests/frontend/first_use_http_server.py'), root, String(port), 'media'], {
    cwd: repo, windowsHide: true, env: { ...process.env, CHRIPTMAS_APP_ROOT: root, PYTHONPATH: path.join(repo, 'src') },
  });
  let output = '';
  for (const stream of [server.stdout, server.stderr]) stream.on('data', value => { output += value; });
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline && server.exitCode === null) {
    try {
      if ((await fetch(`${base}/test/ready`, { signal: AbortSignal.timeout(1000) })).ok) {
        globalThis.electronAPI = { backendBaseUrl: base };
        await request('/api/v2/settings');
        return;
      }
    } catch { /* 等待隔离服务启动 */ }
    await new Promise(resolve => setTimeout(resolve, 150));
  }
  throw new Error(`回执验收服务未启动 ${output}`);
}, 100_000);

afterEach(cleanup);
afterAll(async () => {
  globalThis.electronAPI = electron;
  if (server?.exitCode === null) {
    const exited = once(server, 'exit');
    server.kill();
    await exited;
  }
});

async function openReceipt(project, purpose, isPrivate = false, failure = '') {
  const result = await request(`/test/media/${project}/${purpose}?private=${isPrivate}${failure ? '&failure=' + encodeURIComponent(failure) : ''}`, 'POST');
  render(<Workbench projectId={project} projects={[{ id: project, name: '验收' }]} threadId={result.thread_id}/>);
  return { ...result, receipt: await screen.findByRole('region', { name: '记住' }, { timeout: 15000 }) };
}

function writes() {
  return readFileSync(path.join(root, 'recovery-requests.log'), 'utf8').trim().split(/\r?\n/);
}

function budget(receipt) {
  const result = countRestBudget(receipt);
  console.log('DeepSeek 回执', result);
  expect(result.actionable).toBeLessThanOrEqual(3);
  expect(result.chars).toBeLessThanOrEqual(12);
}

it('starts without one-key actions and connects a single key from the normal settings home', async () => {
  const { receipt } = await openReceipt('no-connection', 'asr');
  expect(within(receipt).queryByRole('button', { name: '开启外发并转写' })).toBeNull();
  cleanup();
  render(<SettingsPage initialSection="home"/>);
  const field = await screen.findByLabelText('接入密钥');
  fireEvent.change(field, { target: { value: randomUUID() } });
  fireEvent.click(screen.getByRole('button', { name: '接入' }));
  await waitFor(async () => {
    const value = await request('/api/v2/settings');
    expect(value.model.generation).toMatchObject({ configured: true, allow_remote: false, provider_connection: { available: true } });
  }, { timeout: 15000 });
  const providers = await request('/api/v2/settings/provider-connections');
  expect(providers.items).toHaveLength(1);
  expect(providers.items[0]).toMatchObject({ name: 'DeepSeek', has_api_key: true, models: ['deepseek-flash'] });
}, 25000);

it('selects DeepSeek, opens only transcription egress and retries the same receipt', async () => {
  const { receipt, turn_id } = await openReceipt('asr-recovery', 'asr');
  const action = await within(receipt).findByRole('button', { name: '开启外发并转写' }, { timeout: 15000 });
  budget(receipt);
  const start = writes().length;
  fireEvent.click(action);
  await waitFor(() => expect(writes().slice(start)).toContain(`POST /api/v2/workbench/turns/${turn_id}/retry`), { timeout: 15000 });
  expect(writes().slice(start)).toEqual([
    'PUT /api/rebuild/settings/cloud-asr-provider',
    'POST /api/rebuild/settings/cloud-asr-provider/egress-consent',
    `POST /api/v2/workbench/turns/${turn_id}/retry`,
  ]);
  const { model } = await request('/api/v2/settings');
  expect(model.asr).toMatchObject({ provider_id: 'deepseek', enabled: true, egress_manifest: { consented: true } });
  expect(model.generation.allow_remote).toBe(false);
}, 25000);

it('adopts the same connection for image reading, writes vision egress, and retries in order', async () => {
  const { receipt, turn_id } = await openReceipt('image-recovery', 'vision');
  const action = await within(receipt).findByRole('button', { name: '开启外发并识图' }, { timeout: 15000 });
  budget(receipt);
  const start = writes().length;
  const connection = (await request('/api/v2/settings/provider-connections')).items[0];
  fireEvent.click(action);
  await waitFor(() => expect(writes().slice(start)).toContain(`POST /api/v2/workbench/turns/${turn_id}/retry`), { timeout: 15000 });
  expect(writes().slice(start)).toEqual([
    `POST /api/v2/settings/provider-connections/${connection.id}/selection`,
    'PATCH /api/v2/settings/vision-mode', 'PUT /api/v2/settings/model',
    `POST /api/v2/workbench/turns/${turn_id}/retry`,
  ]);
  const { model } = await request('/api/v2/settings');
  expect(model.vision).toMatchObject({ mode: 'remote', model: 'deepseek-flash', allow_remote: true });
  expect(model.generation.allow_remote).toBe(false);
}, 25000);

it('keeps the image one-key action out of a private project and never overwrites an existing service', async () => {
  await request('/api/v2/settings/model', 'PUT', { purpose: 'vision', expected_revision: (await request('/api/v2/settings')).model.vision.revision,
    allow_remote: false, enabled: true });
  const privateRun = await openReceipt('private-vision', 'vision', true);
  const policy = await request(`/api/v2/library/sources/${privateRun.item_id}/privacy?project_id=private-vision`);
  expect(policy.allowed_purposes).not.toContain('generation');
  expect(within(privateRun.receipt).queryByRole('button', { name: '开启外发并识图' })).toBeNull();
  cleanup();
  const { receipt, turn_id } = await openReceipt('retained-vision', 'vision');
  const action = await within(receipt).findByRole('button', { name: '开启外发并识图' }, { timeout: 15000 });
  const start = writes().length;
  fireEvent.click(action);
  await waitFor(() => expect(writes().slice(start)).toContain(`POST /api/v2/workbench/turns/${turn_id}/retry`), { timeout: 15000 });
  expect(writes().slice(start)).toEqual(['PUT /api/v2/settings/model', `POST /api/v2/workbench/turns/${turn_id}/retry`]);
}, 25000);

it.each(['bilibili', 'xiaohongshu'])('opens selected transcription egress and retries the same %s link receipt', async platform => {
  await request('/api/rebuild/settings/cloud-asr-provider/egress-consent', 'DELETE');
  const before = (await request('/api/v2/settings')).model.asr;
  expect(before).toMatchObject({ provider_id: 'deepseek', has_api_key: true });
  const { receipt, turn_id } = await openReceipt(platform + '-recovery', platform);
  const action = await within(receipt).findByRole('button', { name: '开启外发并转写' }, { timeout: 15000 });
  budget(receipt);
  const start = writes().length;
  fireEvent.click(action);
  await waitFor(() => expect(writes().slice(start)).toContain(`POST /api/v2/workbench/turns/${turn_id}/retry`), { timeout: 15000 });
  expect(writes().slice(start)).toEqual([
    'POST /api/rebuild/settings/cloud-asr-provider/egress-consent',
    `POST /api/v2/workbench/turns/${turn_id}/retry`,
  ]);
  expect((await request('/api/v2/settings')).model.asr).toMatchObject({
    provider_id: before.provider_id, settings_revision: before.settings_revision, egress_manifest: { consented: true },
  });
}, 25000);

it.each(['bilibili', 'xiaohongshu'])('keeps private %s link receipts out of transcription recovery', async platform => {
  const start = writes().length;
  const { receipt, item_id } = await openReceipt('private-' + platform, platform, true);
  const policy = await request(`/api/v2/library/sources/${item_id}/privacy?project_id=private-${platform}`);
  expect(policy.allowed_purposes).not.toContain('generation');
  expect(within(receipt).queryByRole('button', { name: '开启外发并转写' })).toBeNull();
  expect(writes().slice(start)).toEqual([]);
});

it.each([
  ['media_asr_credentials_rejected', '转写密钥失效 · 查看设置'],
  ['media_asr_access_denied', '转写权限不足 · 查看设置'],
  ['bilibili_video_transcription_failed', '转写失败 · 重试'],
  ['xiaohongshu_video_unavailable', '视频读取失败 · 重试'],
])('reads the exact %s failure from the original behind its generic receipt', async (failure, message) => {
  const { receipt } = await openReceipt(failure, 'bilibili', false, failure);
  await waitFor(() => expect(within(receipt).getByRole('alert')).toHaveTextContent(message));
  expect(within(receipt).queryByRole('button', { name: '开启外发并转写' })).toBeNull();
  expect(within(receipt).getByRole('button', { name: '重试' })).toBeEnabled();
  budget(receipt);
});

it.each(['provider_id', 'settings_revision', 'secret_generation', 'server_managed'])(
  'rejects a changed %s before writing transcription consent', async field => {
  await request('/api/rebuild/settings/cloud-asr-provider', 'PUT', { enabled: true, confirm_enable: true });
  const selection = (await request('/api/v2/settings')).model.asr;
  const start = writes().length;
  const changes = { provider_id: selection.provider_id === 'deepseek' ? 'tokenhub-asr' : 'deepseek',
    settings_revision: selection.settings_revision + 1, secret_generation: selection.secret_generation + 1,
    server_managed: !selection.server_managed };
  const changed = { ...selection, [field]: changes[field] };
  await expect(settingsApi.enableAsr(changed)).rejects.toMatchObject({ status: 409 });
  expect(writes().slice(start)).toEqual([]);
});

it('stops recovery when its actual device identity changes during the settings read', async () => {
  const selection = (await request('/api/v2/settings')).model.asr;
  const actor = deviceIdentity();
  const start = writes().length;
  const pending = settingsApi.enableAsr(selection, { current: () => isDeviceIdentity(actor) });
  saveDeviceCredential({ key: randomUUID().replaceAll('-', '') + '01234567890',
    device: { user_id: 'sample-other-user', device_id: 'sample-other-device' } });
  try {
    expect(isDeviceIdentity(actor)).toBe(false);
    await expect(pending).rejects.toMatchObject({ code: 'media_recovery_changed' });
    expect(writes().slice(start)).toEqual([]);
  } finally {
    forgetDeviceCredential();
  }
});

it.each([
  ['official_subtitle', '官方字幕已读取', '字幕'], ['hy_asr', 'Hy-ASR 已转写', 'Hy-ASR'],
  ['deepseek_asr', 'DeepSeek 已转写', 'DeepSeek'], ['local_asr', '本机已转写', '本机'],
])('shows the saved %s acquisition on the normal Workbench receipt', async (method, description, label) => {
  const source = await request('/test/acquired/' + method, 'POST');
  const thread = await request(`/api/v2/workbench/threads/${source.thread_id}?project_id=acquired`);
  expect(thread.turns[0].receipt.remember.acquisition_method).toBe(method);
  render(<Workbench projectId="acquired" projects={[{ id: 'acquired', name: '视频' }]} threadId={source.thread_id}/>);
  const receipt = await screen.findByRole('region', { name: '记住' }, { timeout: 15000 });
  expect(await within(receipt).findByLabelText(description)).toHaveTextContent(label);
  expect(within(receipt).getByRole('button', { name: '打开原件' })).toBeEnabled();
  budget(receipt);
});
