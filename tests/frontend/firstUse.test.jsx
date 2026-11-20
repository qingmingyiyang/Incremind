import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { File as NativeFile } from 'node:buffer';
import { createRequire } from 'node:module';
import { mkdirSync, mkdtempSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { Workbench } from '@src/features/workbench/Workbench';
import { workbenchApi } from '@src/features/workbench/workbenchApi';
import { countRestBudget } from '@src/shared/lib/restBudget';

const repo = path.resolve(process.cwd(), '../..');
const requireFromFrontend = createRequire(path.join(repo, 'src/frontend/package.json'));
const { fetch: nativeFetch, FormData: NativeFormData } = requireFromFrontend('undici');
const http = 'http://127.0.0.1:8144';
const original = { electronAPI: globalThis.electronAPI, File: globalThis.File, FormData: globalThis.FormData, fetch: globalThis.fetch };
let server;
let output = '';

beforeEach(async () => {
  const work = path.join(repo, 'work');
  mkdirSync(work, { recursive: true });
  const root = mkdtempSync(path.join(work, 'S4-'));
  const python = path.join(repo, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  server = spawn(python, [path.join(repo, 'tests/frontend/first_use_http_server.py'), root, '8144', 'first-use'], {
    cwd: repo, env: { ...process.env, CHRIPTMAS_APP_ROOT: root, PYTHONPATH: path.join(repo, 'src') }, windowsHide: true,
  });
  server.stdout.on('data', data => { output += data; });
  server.stderr.on('data', data => { output += data; });
  const deadline = Date.now() + 90000;
  while (Date.now() < deadline && server.exitCode === null) {
    try {
      if ((await nativeFetch(http + '/test/ready')).ok) {
        Object.assign(globalThis, { electronAPI: { backendBaseUrl: http }, File: NativeFile, FormData: NativeFormData, fetch: nativeFetch });
        return;
      }
    } catch { /* 等待服务监听。 */ }
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  throw new Error(`隔离服务启动失败 ${output}`);
}, 100000);

afterEach(async () => {
  cleanup();
  Object.assign(globalThis, original);
  if (server?.exitCode === null) {
    server.stdin.end();
    await new Promise(resolve => server.once('exit', resolve));
  }
});

async function read(route, options) {
  const response = await nativeFetch(http + route, options);
  expect(response.status).toBe(200);
  return response.json();
}

function budget(phase) {
  const count = countRestBudget(screen.getByRole('main', { hidden: true }).parentElement);
  console.log(`${phase} actionable=${count.actionable} chars=${count.chars} total=${count.total}`);
  expect(count.actionable).toBeLessThanOrEqual(8);
  expect(count.chars).toBeLessThanOrEqual(40);
}

it('imports into the sidecar and restores the real four counts when the empty home is reopened', async () => {
  localStorage.clear();
  const projects = [{ id: 'default', name: '日常' }];
  const view = render(<Workbench projectId="default" projects={projects}/>);
  const open = await screen.findByRole('button', { name: '导入技能' }, { timeout: 15000 });
  fireEvent.click(open);
  await screen.findByLabelText('选择技能目录');
  fireEvent.click(screen.getByRole('button', { name: '关闭', exact: true }));
  await waitFor(() => expect(open).toHaveFocus());
  fireEvent.click(open);
  const input = await screen.findByLabelText('选择技能目录');
  budget('导入面板');
  const file = new NativeFile(['---\nname: local-method\ndescription: 核对步骤\n---\n交付前检查。\n'], 'SKILL.md', { type: 'text/markdown' });
  Object.defineProperty(file, 'webkitRelativePath', { value: 'sample/local-method/SKILL.md' });
  fireEvent.change(input, { target: { files: [file] } });
  fireEvent.click(screen.getByRole('button', { name: '关闭', exact: true }));
  expect(await screen.findByLabelText('共有 1')).toBeInTheDocument();
  expect(screen.getByLabelText('两边重复 0')).toBeInTheDocument();
  expect(screen.getByLabelText('同名不同 0')).toBeInTheDocument();
  expect(screen.getByLabelText('只在一边 1')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '同步', exact: true })).toBeEnabled();
  await waitFor(() => expect(screen.getByRole('button', { name: '同步', exact: true })).toHaveFocus());
  expect(screen.queryByRole('button', { name: '放一篇示例' })).not.toBeInTheDocument();
  budget('导入之后');
  expect((await read('/api/v2/library/sources?project_id=default')).items).toEqual([]);
  expect((await read('/api/v2/library/insights?project_id=default')).items).toEqual([]);
  view.unmount();
  render(<Workbench projectId="default" projects={projects}/>);
  expect(await screen.findByLabelText('共有 1')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '同步', exact: true })).toBeEnabled();
  expect(screen.queryByRole('button', { name: '导入技能' })).not.toBeInTheDocument();
}, 50000);

it('uploads the bundled sample through the normal remember entry and shows the connection hint once', async () => {
  localStorage.clear();
  const projects = [{ id: 'default', name: '日常' }];
  const home = render(<Workbench projectId="default" projects={projects}/>);
  const sample = await screen.findByRole('button', { name: '放一篇示例' }, { timeout: 15000 });
  expect(screen.getByRole('button', { name: '导入技能' })).toBeEnabled();
  budget('首次首页');
  fireEvent.click(sample);
  const form = await screen.findByRole('button', { name: '接入并开始整理' }, { timeout: 25000 });
  expect(form).toBeDisabled();
  expect(await screen.findByText('接上模型，它会自己读完并整理。')).toBeInTheDocument();
  budget('回执接入');
  const threads = await read('/api/v2/workbench/threads?project_id=default');
  expect(threads.items).toHaveLength(1);
  const threadId = threads.items[0].id;
  const thread = await read(`/api/v2/workbench/threads/${threadId}?project_id=default`);
  const turn = thread.turns[0];
  const originalSource = await read(`/api/workspace/v1/items/${turn.receipt.remember.item_id}/source?project_id=default`);
  expect(originalSource.text.trim()).toBe(readFileSync(path.join(repo, 'samples/agent-methods.md'), 'utf8').trim());
  const policy = await read(`/api/v2/library/sources/${turn.receipt.remember.item_id}/privacy?project_id=default`);
  expect(policy).toMatchObject({ source_id: turn.receipt.remember.item_id, source_type: 'original_item' });
  expect(policy.allowed_purposes).toContain('generation');
  home.unmount();
  const existing = render(<Workbench projectId="default" projects={projects} threadId={threadId}/>);
  expect(await screen.findByRole('button', { name: '接入并开始整理' }, { timeout: 15000 })).toBeInTheDocument();
  expect(screen.queryByText('接上模型，它会自己读完并整理。')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '放一篇示例' })).not.toBeInTheDocument();
  existing.unmount();
}, 50000);

it('keeps the first question correction available after a sample, reloads and later conversations', async () => {
  localStorage.clear();
  const projects = [{ id: 'default', name: '日常' }];
  const sampleView = render(<Workbench projectId="default" projects={projects}/>);
  fireEvent.click(await screen.findByRole('button', { name: '放一篇示例' }, { timeout: 15000 }));
  await screen.findByRole('button', { name: '接入并开始整理' }, { timeout: 25000 });
  const threads = await read('/api/v2/workbench/threads?project_id=default');
  expect(threads.items).toHaveLength(1);
  const threadId = threads.items[0].id;
  sampleView.unmount();
  const ask = async (text, id) => workbenchApi.create({ project_id: 'default', text, intent: 'ask', ...(id ? { thread_id: id } : {}) })
    .catch(error => { console.log('ask-terminal', { code: error.code, finishedTurn: error.finishedTurn }); throw error; });
  const first = await ask('火星的甲烷浓度是多少？', threadId);
  expect(first.turn.receipt.ask.no_match).toBe(true);
  const firstView = render(<Workbench projectId="default" projects={projects} threadId={threadId}/>);
  const firstArticle = () => document.getElementById(`workbench-${first.turn.id}`);
  await waitFor(() => expect(firstArticle()).not.toBeNull());
  expect(within(firstArticle()).queryByRole('button', { name: '纠正分段' })).toBeNull();
  fireEvent.click(within(firstArticle()).getByRole('button', { name: '更多' }));
  fireEvent.click(within(firstArticle()).getByRole('menuitem', { name: '纠正分段' }));
  expect(await screen.findByRole('region', { name: '纠正分段' })).toBeInTheDocument();
  firstView.unmount();
  const later = await ask('海王星的风速是多少？', threadId);
  const other = await ask('冥王星的公转周期是多少？');
  const otherView = render(<Workbench projectId="default" projects={projects} threadId={other.thread_id}/>);
  await waitFor(() => expect(document.getElementById(`workbench-${other.turn.id}`)).not.toBeNull());
  expect(within(document.getElementById(`workbench-${other.turn.id}`)).getByRole('button', { name: '纠正分段' })).toBeInTheDocument();
  otherView.unmount();
  render(<Workbench projectId="default" projects={projects} threadId={threadId}/>);
  await waitFor(() => expect(firstArticle()).not.toBeNull());
  expect(within(firstArticle()).queryByRole('button', { name: '纠正分段' })).toBeNull();
  expect(within(document.getElementById(`workbench-${later.turn.id}`)).getByRole('button', { name: '纠正分段' })).toBeInTheDocument();
}, 50000);

it('expands the first pending insight and saves an edit before human confirmation', async () => {
  const seeded = await read('/test/first-review', { method: 'POST' });
  const projects = [{ id: 'review', name: '复盘' }];
  const view = render(<Workbench projectId="review" projects={projects} threadId={seeded.thread_id}/>);
  const receipt = await screen.findByRole('region', { name: '记住' }, { timeout: 15000 });
  await waitFor(() => expect(within(receipt).getByRole('button', { name: '编辑' })).toBeEnabled(), { timeout: 15000 });
  expect(within(receipt).getByText('确认后才算记住。')).toBeInTheDocument();
  expect(receipt.querySelector('blockquote')).toHaveTextContent('复盘时保留原始数据。');
  budget('回执首条认识');
  fireEvent.click(within(receipt).getByRole('button', { name: '编辑' }));
  const text = within(receipt).getByRole('textbox', { name: '认识' });
  fireEvent.change(text, { target: { value: '每次复盘时保留原始数据' } });
  fireEvent.click(within(receipt).getByRole('button', { name: '保存' }));
  await waitFor(() => expect(within(receipt).getByRole('button', { name: '确认' })).toBeEnabled(), { timeout: 15000 });
  const pending = await read('/api/v2/library/insights?project_id=review');
  expect(pending.items.find(row => row.id === seeded.id)).toMatchObject({ state: 'pending', text: '每次复盘时保留原始数据' });
  view.unmount();
  render(<Workbench projectId="review" projects={projects} threadId={seeded.thread_id}/>);
  const confirm = await screen.findByRole('button', { name: '确认' }, { timeout: 15000 });
  expect(screen.queryByText('确认后才算记住。')).not.toBeInTheDocument();
  await waitFor(() => expect(confirm).toBeEnabled(), { timeout: 15000 });
  fireEvent.click(confirm);
  await waitFor(async () => expect(await read(`/test/first-review/${seeded.id}`)).toEqual({
    candidate_state: 'published', recognition: { state: 'active', text: '每次复盘时保留原始数据', by: 'local-user' },
  }), { timeout: 15000 });
}, 60000);
