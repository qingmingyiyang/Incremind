import path from 'node:path';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { appendFileSync, copyFileSync, mkdirSync, mkdtempSync } from 'node:fs';
import { createServer } from 'node:net';
import { randomUUID } from 'node:crypto';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import SettingsPage from '@src/features/settings/SettingsPage';
import { settingsApi } from '@src/features/settings/settingsApi';
import { countRestBudget } from '@src/shared/lib/restBudget';

const repo = path.resolve(process.cwd(), '../..');
const originalElectron = globalThis.electronAPI;
let server;

beforeAll(async () => {
  const listener = createServer();
  listener.listen(0, '127.0.0.1');
  await once(listener, 'listening');
  const { port } = listener.address();
  await new Promise((resolve, reject) => listener.close(error => error ? reject(error) : resolve()));
  const parent = path.join(repo, 'work', 'S6-real-http');
  mkdirSync(parent, { recursive: true });
  const root = mkdtempSync(path.join(parent, 'root-'));
  mkdirSync(path.join(root, 'config'));
  copyFileSync(path.join(repo, 'config', 'settings.toml.example'), path.join(root, 'config', 'settings.toml'));
  const executable = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python';
  server = spawn(path.join(repo, executable), ['-m', 'uvicorn', 'backend.memory_app.app:app', '--host', '127.0.0.1', '--port', String(port)], {
    cwd: repo, windowsHide: true,
    env: { ...process.env, PYTHONPATH: path.join(repo, 'src'), CHRIPTMAS_APP_ROOT: root,
      CHRIPTMAS_REPLAY_AGENT_LANCEDB_URI: path.join(root, 'data', 'agent_graph', 'lancedb') },
  });
  const output = path.join(root, 'server.log');
  for (const stream of [server.stdout, server.stderr]) stream.on('data', data => appendFileSync(output, data));
  const base = `http://127.0.0.1:${port}`;
  const deadline = Date.now() + 160_000;
  while (Date.now() < deadline && server.exitCode === null) {
    try {
      if ((await fetch(`${base}/api/health`, { signal: AbortSignal.timeout(1000) })).ok) {
        globalThis.electronAPI = { backendBaseUrl: base };
        await settingsApi.load();
        return;
      }
    } catch { /* 等待隔离服务完成启动 */ }
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  throw new Error(`设置验收服务未启动，见 ${output}`);
}, 170_000);

afterEach(cleanup);
afterAll(async () => {
  globalThis.electronAPI = originalElectron;
  if (!server || server.exitCode !== null) return;
  const exited = once(server, 'exit');
  server.kill();
  await exited;
});

const modelLayer = () => screen.getByRole('heading', { name: '模型' }).closest('section');
const ready = () => screen.findByRole('button', { name: '扫码加设备' });
const back = async () => { fireEvent.click(screen.getByRole('button', { name: '返回' })); await ready(); };
const budget = () => {
  const count = countRestBudget(document.querySelector('.settings-page'));
  process.stdout.write(`[S6] actionable=${count.actionable} userItems=${count.userItems} total=${count.total} chars=${count.chars}\n`);
  expect(count.actionable).toBeLessThanOrEqual(24);
  expect(count.chars).toBeLessThanOrEqual(100);
};

it('opens settings on the three layers and saves generation and fast model through the existing API', async () => {
  render(<SettingsPage initialSection="home"/>);
  await ready();
  await screen.findByRole('button', { name: '扫码登录网站' });
  await screen.findByText('暂无备份');
  expect(screen.queryByRole('navigation', { name: '设置分组' })).toBeNull();
  expect(screen.getAllByRole('heading').map(heading => heading.textContent)).toEqual(['模型', '常用', '其他']);
  const first = within(modelLayer()), form = modelLayer().querySelector('form');
  expect(countRestBudget(form).actionable).toBe(2);
  expect(first.getByLabelText('接入密钥')).toHaveAttribute('type', 'password');
  expect(first.queryByRole('switch')).toBeNull();
  budget();

  fireEvent.change(first.getByLabelText('接入密钥'), { target: { value: randomUUID() } });
  fireEvent.click(first.getByRole('button', { name: '接入' }));
  const generation = await screen.findByRole('textbox', { name: '生成模型' });
  await waitFor(() => expect(generation).toBeEnabled());
  expect(generation).toHaveValue('deepseek-flash');
  expect(screen.getByRole('switch', { name: '生成外发' })).toHaveAttribute('aria-checked', 'false');
  budget();

  generation.focus();
  fireEvent.change(generation, { target: { value: 'deepseek-pro' } });
  fireEvent.keyDown(generation, { key: 'Enter' });
  await waitFor(() => expect(screen.getByRole('textbox', { name: '生成模型' })).toHaveValue('deepseek-pro'));
  await waitFor(() => expect(screen.getByRole('textbox', { name: '快模型' })).toBeEnabled());
  expect((await settingsApi.load()).model.generation.model).toBe('deepseek-pro');
  const fast = screen.getByRole('textbox', { name: '快模型' });
  fast.focus();
  fireEvent.change(fast, { target: { value: 'deepseek-flash' } });
  fireEvent.keyDown(fast, { key: 'Enter' });
  await waitFor(async () => expect((await settingsApi.load()).model.generation.fast_model).toMatchObject({ configured: true, model: 'deepseek-flash' }));
  const toggle = screen.getByRole('switch', { name: '生成外发' });
  await waitFor(() => expect(toggle).toBeEnabled());
  fireEvent.click(toggle);
  await waitFor(() => expect(toggle).toHaveAttribute('aria-checked', 'true'));
  expect((await settingsApi.load()).model.generation.allow_remote).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: '换密钥' }));
  expect(screen.getByLabelText('接入密钥')).toHaveValue('');
}, 25_000);

it('opens each common entry on its existing group and reaches all six groups', async () => {
  render(<SettingsPage initialSection="home"/>);
  await ready();
  fireEvent.click(screen.getByRole('button', { name: '扫码加设备' }));
  expect(await screen.findByRole('img', { name: '设备配对二维码' })).toBeInTheDocument();
  await back();

  fireEvent.click(await screen.findByRole('button', { name: '扫码登录网站' }));
  const scan = await screen.findByRole('button', { name: '扫码登录' });
  expect(screen.getByRole('button', { name: 'B站' })).toHaveAttribute('aria-expanded', 'true');
  await waitFor(() => expect(scan).toHaveFocus());
  await back();

  fireEvent.click(await screen.findByRole('button', { name: '导入备份' }));
  expect(await screen.findByRole('button', { name: '备份' })).toHaveAttribute('aria-expanded', 'true');
  await waitFor(() => expect(screen.getByRole('button', { name: '导入' })).toHaveFocus());
  await back();

  const entries = [['模型', /识图 · 转写/], ['隐私', /^隐私/], ['项目', /^项目/], ['数据', /^数据/], ['连接', /^连接/], ['设备', /^设备/]];
  for (const [group, name] of entries) {
    fireEvent.click(screen.getByRole('button', { name }));
    const navigation = screen.getByRole('navigation', { name: '设置分组' });
    expect(within(navigation).getByRole('button', { name: group })).toHaveAttribute('aria-pressed', 'true');
    await back();
  }
}, 35_000);

it.each([['model', '模型'], ['connect', '连接'], ['websites', '连接'], ['privacy', '隐私'], ['project', '项目'], ['data', '数据'], ['devices', '设备']])(
  'opens section=%s on its original group and returns to the home', async (section, group) => {
    render(<SettingsPage initialSection={section}/>);
    const navigation = screen.getByRole('navigation', { name: '设置分组' });
    expect(within(navigation).getByRole('button', { name: group })).toHaveAttribute('aria-pressed', 'true');
    await back();
  },
);
