import path from 'node:path';
import { MessageChannel } from 'node:worker_threads';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { appendFileSync, copyFileSync, mkdirSync, mkdtempSync } from 'node:fs';
import { createServer } from 'node:net';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, beforeAll, expect, it } from 'vitest';
import { Library } from '@src/features/library/Library';
import SettingsPage from '@src/features/settings/SettingsPage';
import { SettingsDevices } from '@src/features/settings/SettingsDevices';
import { settingsApi } from '@src/features/settings/settingsApi';
import { Workbench } from '@src/features/workbench/Workbench';
import { saveMobileDeviceSession } from '@src/shared/api/deviceTransport';
import { clientCapabilities } from '@src/shared/lib/clientCapabilities';
import { countRestBudget } from '@src/shared/lib/restBudget';
import { ProductFileLink } from '@src/shared/ui/ProductFileLink';

const repo = path.resolve(process.cwd(), '../..');
const originalFetch = globalThis.fetch;
let project;
let backend;

beforeAll(async () => {
  const listener = createServer().listen(0, '127.0.0.1');
  await once(listener, 'listening');
  const { port } = listener.address();
  await new Promise((resolve, reject) => listener.close(error => error ? reject(error) : resolve()));
  const parent = path.join(repo, 'work', 'stage-p-evidence', 'P2');
  mkdirSync(parent, { recursive: true });
  const root = mkdtempSync(path.join(parent, 'settings-root-'));
  mkdirSync(path.join(root, 'config'));
  copyFileSync(path.join(repo, 'config', 'settings.toml.example'), path.join(root, 'config', 'settings.toml'));
  const python = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python';
  backend = spawn(path.join(repo, python), ['-m', 'uvicorn', 'backend.memory_app.app:app', '--host', '127.0.0.1', '--port', String(port)], {
    cwd: repo, windowsHide: true,
    env: {
      ...process.env, PYTHONPATH: path.join(repo, 'src'), CHRIPTMAS_APP_ROOT: root,
      CHRIPTMAS_REPLAY_AGENT_LANCEDB_URI: path.join(root, 'data', 'agent_graph', 'lancedb'),
    },
  });
  const log = path.join(root, 'server.log');
  for (const stream of [backend.stdout, backend.stderr]) stream.on('data', data => appendFileSync(log, data));
  const base = `http://127.0.0.1:${port}`;
  const deadline = Date.now() + 150_000;
  while (Date.now() < deadline && backend.exitCode === null) {
    let ready;
    try {
      ready = (await originalFetch(`${base}/api/health`, { signal: AbortSignal.timeout(1000) })).ok;
    } catch { /* 等待隔离服务启动 */ }
    if (ready) {
      // jsdom 使用 Node fetch，将相对地址解析到同一个隔离服务，响应由实际路由生成。
      globalThis.fetch = (url, init) => originalFetch(new URL(String(url), base), init);
      project = await settingsApi.createProject('手机会话验收');
      return;
    }
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  throw new Error(`设置验收服务未启动，见 ${log}`);
}, 160_000);

afterAll(async () => {
  cleanup();
  globalThis.fetch = originalFetch;
  if (!backend || backend.exitCode !== null) return;
  const exited = once(backend, 'exit');
  backend.kill();
  await exited;
});

function expectBudget(container, actionable, chars) {
  const budget = countRestBudget(container);
  expect(budget.actionable).toBeLessThanOrEqual(actionable);
  expect(budget.chars).toBeLessThanOrEqual(chars);
}

async function actionsInBrowser(mobile) {
  const homeProjects = [{ id: 'default', name: '日常' }, project];
  const home = render(<Workbench projectId="default" projects={homeProjects}/>);
  const input = await screen.findByRole('textbox', { name: '输入' });
  await screen.findByRole('button', { name: '放一篇示例' });
  expect(Boolean(screen.queryByRole('button', { name: '录音' }))).toBe(!mobile);
  expect(screen.getByRole('button', { name: '发送' })).toBeInTheDocument();
  if (mobile) expectBudget(home.container, 12, 33);
  fireEvent.change(input, { target: { value: '/' } });
  const menu = screen.getByRole('menu', { name: '动作' });
  expect(Boolean(within(menu).queryByRole('menuitem', { name: /^执行者/ }))).toBe(!mobile);
  home.unmount();

  const settings = render(<SettingsPage projectId={project.id} initialSection="home"/>);
  await screen.findByRole('heading', { name: '模型' });
  await screen.findByText('暂无备份');
  await screen.findByRole('button', { name: '扫码登录网站' });
  if (!mobile) await screen.findByRole('button', { name: '扫码加设备' });
  expect(Boolean(screen.queryByRole('button', { name: '扫码加设备' }))).toBe(!mobile);
  expect(screen.getByRole('button', { name: '扫码登录网站' })).toBeInTheDocument();
  if (mobile) expectBudget(settings.container, 17, 81);
  const go = name => fireEvent.click(within(screen.getByRole('navigation', { name: '设置分组' })).getByRole('button', { name }));
  fireEvent.click(screen.getByRole('button', { name: /^连接/ }));
  await screen.findByRole('button', { name: 'B站' });
  expect(Boolean(screen.queryByRole('heading', { name: '外部 agent' }))).toBe(!mobile);
  go('隐私');
  await screen.findByText('私密项目', { exact: true });
  expect(Boolean(screen.queryByRole('switch', { name: '外部 agent地图外发' }))).toBe(!mobile);
  go('项目');
  await screen.findByRole('button', { name: '新建项目' });
  expect(Boolean(screen.queryByRole('button', { name: /导出为 skill/ }))).toBe(!mobile);
  go('数据');
  expect(await screen.findByRole('button', { name: '备份' })).toBeInTheDocument();
  go('设备');
  expect(await screen.findByRole('region', { name: '当前空间设备' })).toBeInTheDocument();
  expect(Boolean(screen.queryByRole('button', { name: '添加设备' }))).toBe(!mobile);
  if (!mobile) expect(screen.queryByRole('button', { name: '应用可更新' })).toBeNull();
  settings.rerender(<SettingsPage projectId={project.id} initialSection="model" initialPurpose="generation"/>);
  const choices = await screen.findByRole('group', { name: '方式' });
  expect(within(choices).getByRole('button', { name: 'API' })).toBeInTheDocument();
  expect(Boolean(within(choices).queryByRole('button', { name: '订阅' }))).toBe(!mobile);
  settings.unmount();

  const library = render(<Library projectId={project.id} projects={[project]}/>);
  const more = await screen.findByRole('button', { name: '资料库更多' });
  await waitFor(() => expect(screen.queryByRole('status', { name: '读取中' })).toBeNull());
  if (mobile) expectBudget(library.container.querySelector('.library-main'), 19, 49);
  fireEvent.click(more);
  const libraryMenu = screen.getByRole('menu', { name: '资料库更多' });
  expect(Boolean(within(libraryMenu).queryByRole('menuitem', { name: '导出为 skill' }))).toBe(!mobile);
  expect(within(libraryMenu).getByRole('menuitem', { name: '备忘' })).toBeInTheDocument();
  library.unmount();

  const links = render(<><ProductFileLink href="/api/v2/library/download">文件</ProductFileLink>
    <ProductFileLink href="https://example.invalid/article">网页</ProductFileLink></>);
  expect(Boolean(screen.queryByRole('link', { name: '文件' }))).toBe(!mobile);
  expect(screen.getByRole('link', { name: '网页' })).toBeInTheDocument();
  links.unmount();
}

it('keeps the browser controls and restricts the authenticated Android session', async () => {
  expect(clientCapabilities()).toEqual({ externalAgent: true, skillExport: true, devicePairing: true, userAdmin: true,
    recording: true, download: true, popupLogin: true, shell: null });
  await actionsInBrowser(false);
  // 通过生产传输模块设置已鉴权手机会话，页面请求仍由隔离应用实际处理。
  saveMobileDeviceSession({ user_id: 'mobile-owner', device_id: 'p2-device' });
  expect(clientCapabilities()).toEqual({ externalAgent: false, skillExport: false, devicePairing: false, userAdmin: false,
    recording: false, download: false, popupLogin: false, shell: 5 });
  await actionsInBrowser(true);
}, 50_000);

it('expands update instructions for the old shell and opens share history on the new shell', async () => {
  Object.defineProperty(navigator, 'userAgent', { configurable: true, value: 'IncremindAndroid/1' });
  const testView = render(<SettingsDevices projectId={project.id}/>);
  const history = new MessageChannel();
  try {
    fireEvent.click(await screen.findByRole('button', { name: '应用可更新' }));
    expect(screen.getByText('向管理员领取新版安装包。')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '分享记录' })).toBeNull();
    Object.defineProperty(navigator, 'userAgent', { configurable: true, value: 'IncremindAndroid/1 IncremindShell/6' });
    testView.rerender(<SettingsDevices projectId={project.id}/>);
    expect(screen.queryByRole('button', { name: '应用可更新' })).toBeNull();
    expect(screen.queryByText('向管理员领取新版安装包。')).toBeNull();
    globalThis.IncremindNative = history.port1;
    const message = new Promise(resolve => history.port2.once('message', resolve));
    fireEvent.click(screen.getByRole('button', { name: '分享记录' }));
    expect(JSON.parse(await message)).toEqual({ type: 'shareHistory' });
  } finally {
    delete globalThis.IncremindNative;
    history.port1.close();
    history.port2.close();
    delete navigator.userAgent;
    testView.unmount();
  }
});
