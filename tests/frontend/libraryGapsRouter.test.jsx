import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from 'vitest';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { File as NativeFile } from 'node:buffer';
import { AppRouter } from '@src/AppRouter';
import { realSettingsServer, delayedRequest } from './integration-settings/realSettingsServer';

const { FormData: NativeFormData, fetch: directFetch } = createRequire(resolve(process.cwd(), 'package.json'))('undici');
const originalFormData = globalThis.FormData;

let service, sample;
beforeAll(async () => {
  service = await realSettingsServer({ serverScript: 'tests/frontend/integration-library-gaps/server.py' });
  globalThis.FormData = NativeFormData;
}, 180000);
beforeEach(async () => {
  localStorage.clear(); sessionStorage.clear(); window.location.hash = 'view=workbench&project_id=alpha';
  const response = await fetch(service.origin + '/test/gaps/reset', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ include_gap: true }),
  });
  expect(response.status).toBe(200); sample = await response.json();
  service.requests.length = 0;
  service.afterResponse = observeUpload;
});
afterEach(async () => { cleanup(); await service.settle(); window.location.hash = ''; });
afterAll(async () => { await service?.close(); globalThis.FormData = originalFormData; });
const input = () => screen.getByRole('textbox', { name: '输入' });
const route = () => screen.getByLabelText('发送范围和动作');
const uploads = () => service.requests.filter(row => row.path === '/api/v2/workbench/files' && row.method === 'POST');
const turns = () => service.requests.filter(row => row.path === '/api/v2/workbench/turns' && row.method === 'POST');
async function observeUpload(request, response) {
  if (request.path === '/api/v2/workbench/files') {
    expect(response.status).toBe(200);
    request.uploadId = (await response.clone().json()).id;
    expect(request.uploadId).toBeTypeOf('string');
  }
}
async function readyInput() {
  const field = await screen.findByRole('textbox', { name: '输入' });
  await waitFor(() => expect(field).toBeEnabled()); return field;
}
function chooseAction(label) {
  const previous = input().value;
  fireEvent.change(input(), { target: { value: previous + ' /' } });
  fireEvent.click(within(screen.getByRole('menu', { name: '动作' })).getByRole('menuitem', { name: new RegExp('^' + label) }));
  expect(input()).toHaveValue(previous + ' ');
  fireEvent.change(input(), { target: { value: input().value.slice(0, -1) } });
}
async function chooseProject(name) {
  fireEvent.click(screen.getByRole('button', { name: '切换项目' }));
  fireEvent.click(await screen.findByRole('option', { name, exact: true }));
  await readyInput();
}
async function openGaps() {
  fireEvent.click(screen.getByRole('button', { name: '资料库' }));
  fireEvent.click(await screen.findByRole('button', { name: '资料库更多' }));
  fireEvent.click(await screen.findByRole('menuitem', { name: '待补 1' }));
  return screen.getByRole('dialog', { name: '待补' });
}

it('real Router navigation preserves per-project draft without prefilling the gap question', async () => {
  render(<AppRouter/>); const field = await readyInput();
  fireEvent.change(field, { target: { value: '现有输入草稿' } });
  const file = new File(['Synthetic'], 'kept.txt', { type: 'text/plain' });
  fireEvent.change(screen.getByLabelText('文件'), { target: { files: [file] } });
  const panel = await openGaps();
  fireEvent.click(within(panel).getByRole('button', { name: sample.question + ' 3 次 · ' + sample.stamp.slice(5, 10).replace('-', '·') }));
  const resumed = await readyInput();
  expect(resumed).toHaveValue('现有输入草稿'); expect(resumed).toHaveFocus();
  expect(screen.getByText('kept.txt')).toBeInTheDocument();
  expect(route()).toHaveTextContent('范围 · #甲/阅读'); expect(route()).toHaveTextContent('记住');
  expect(resumed.value).not.toContain(sample.question);
  expect(service.requests.filter(row => row.path.endsWith('/turns') && row.method === 'POST')).toEqual([]);
});

it('ordinary navigation and project switching keep each existing draft isolated without refocusing', async () => {
  render(<AppRouter/>); await readyInput();
  fireEvent.change(input(), { target: { value: '甲的原输入？' } });
  fireEvent.change(screen.getByLabelText('文件'), { target: { files: [new File(['Synthetic'], 'alpha.txt')] } });
  chooseAction('问');
  fireEvent.click(screen.getByRole('button', { name: '资料库' }));
  await screen.findByRole('button', { name: '资料库更多' });
  fireEvent.click(screen.getByRole('button', { name: '工作台' }));
  expect(await readyInput()).toHaveValue('甲的原输入？'); expect(route()).toHaveTextContent('问');
  await chooseProject('乙');
  expect(input()).toHaveValue(''); expect(screen.queryByText('alpha.txt')).not.toBeInTheDocument();
  fireEvent.change(input(), { target: { value: '乙的草稿' } });
  await chooseProject('甲');
  expect(input()).toHaveValue('甲的原输入？'); expect(screen.getByText('alpha.txt')).toBeInTheDocument();
  expect(input()).not.toHaveFocus();
});

it('real Router sends the handoff project ID when project labels contain spaces and repeat', async () => {
  const reset = await fetch(service.origin + '/test/gaps/reset', { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ include_gap: true, project: 'beta' }) });
  expect(reset.status).toBe(200); sample = await reset.json();
  for (const project of (await service.read('projects')).items.filter(row => ['alpha', 'beta'].includes(row.id))) {
    await service.write('projects/' + project.id, { name: '同名 项目', expected_revision: project.revision });
  }
  window.location.hash = 'view=workbench&project_id=beta'; render(<AppRouter/>); await readyInput();
  fireEvent.change(input(), { target: { value: '补充合成资料' } });
  const panel = await openGaps();
  fireEvent.click(within(panel).getByRole('button', { name: sample.question + ' 3 次 · ' + sample.stamp.slice(5, 10).replace('-', '·') }));
  const resumed = await readyInput();
  expect(resumed).toHaveValue('补充合成资料'); expect(resumed).toHaveFocus();
  expect(route()).toHaveTextContent('范围 · #同名 项目/阅读');
  fireEvent.click(screen.getByRole('button', { name: '发送' }));
  await waitFor(() => expect(turns()[0]?.status).toBe(200), { timeout: 10000 });
  expect(turns()).toHaveLength(1);
  expect(turns()[0].body).toEqual({ project_id: 'beta', intent: 'remember', text: '#beta/阅读\n补充合成资料' });
});

it.each([true, false])('cross-project sending accepted=%s clears only the sent source draft and retains the target draft', async accepted => {
  const pending = delayedRequest(); let held;
  if (!accepted) service.beforeRequest = (request, url, options) => {
    if (request.path === '/api/v2/workbench/turns') { held = { request, options }; return pending.promise; }
  };
  window.location.hash = 'view=workbench&project_id=beta'; render(<AppRouter/>); await readyInput();
  fireEvent.change(input(), { target: { value: '乙的未发送草稿' } });
  fireEvent.change(screen.getByLabelText('文件'), { target: { files: [new NativeFile(['Synthetic target'], 'target.txt', { type: 'text/plain' })] } });
  await chooseProject('甲');
  fireEvent.change(input(), { target: { value: '#乙/工作 合成原件' } });
  fireEvent.change(screen.getByLabelText('文件'), { target: { files: [new NativeFile(['Synthetic source'], 'source.txt', { type: 'text/plain' })] } });
  chooseAction('记住');
  fireEvent.click(screen.getByRole('button', { name: '发送' }));
  if (!accepted) {
    await waitFor(() => expect(held).toBeTruthy(), { timeout: 10000 });
    const headers = new Headers(held.options.headers);
    expect(headers.get('Idempotency-Key')).toBeTruthy();
    if (!headers.has('Origin')) headers.set('Origin', service.origin);
    headers.set('Accept', 'application/json');
    const concurrent = await directFetch(service.origin + '/api/v2/workbench/turns', {
      method: 'POST', headers, body: JSON.stringify({ ...held.request.body, text: '先提交的不同文字' }),
    });
    expect(concurrent.status).toBe(200); expect((await concurrent.json()).turn.id).toBeTypeOf('string');
    await act(async () => pending.release());
  }
  await waitFor(() => expect(turns()[0]?.status).toBe(accepted ? 200 : 409), { timeout: 10000 });
  const state = await (await fetch(service.origin + '/test/gaps/state')).json();
  expect(state.requests.filter(row => row.path === '/api/v2/workbench/turns' && row.method === 'POST')
    .map(row => row.status)).toEqual(accepted ? [200] : [200, 409]);
  expect(uploads()).toHaveLength(1);
  expect(uploads()[0].body).toMatchObject({ project_id: 'beta', file: { name: 'source.txt' } });
  expect(turns()).toHaveLength(1);
  expect(turns()[0].body).toMatchObject({ project_id: 'beta', text: '#乙/工作 合成原件', intent: 'remember', item_ids: [uploads()[0].uploadId] });
  if (accepted) {
    await waitFor(() => expect(window.location.hash).toContain('project_id=beta'));
    expect(await readyInput()).toHaveValue('乙的未发送草稿'); expect(screen.getByText('target.txt')).toBeInTheDocument();
    await chooseProject('甲'); expect(input()).toHaveValue(''); expect(screen.queryByText('source.txt')).not.toBeInTheDocument();
    await chooseProject('乙'); expect(input()).toHaveValue('乙的未发送草稿'); expect(screen.getByText('target.txt')).toBeInTheDocument();
  } else {
    expect(window.location.hash).toContain('project_id=alpha'); expect(input()).toHaveValue('#乙/工作 合成原件');
    expect(screen.getByText('source.txt')).toBeInTheDocument();
    await chooseProject('乙'); expect(input()).toHaveValue('乙的未发送草稿'); expect(screen.getByText('target.txt')).toBeInTheDocument();
    await chooseProject('甲'); expect(input()).toHaveValue('#乙/工作 合成原件'); expect(screen.getByText('source.txt')).toBeInTheDocument();
  }
});

it('keeps the source draft when project navigation invalidates an unfinished real upload', async () => {
  const pending = delayedRequest(); let held;
  service.afterResponse = async (request, response) => {
    await observeUpload(request, response);
    if (request.path === '/api/v2/workbench/files') { held = request; return pending.promise; }
  };
  window.location.hash = 'view=workbench&project_id=beta'; render(<AppRouter/>); await readyInput();
  fireEvent.change(input(), { target: { value: '目标项目原草稿' } });
  await chooseProject('甲'); fireEvent.change(input(), { target: { value: '#乙/工作 尚未发送原件' } });
  fireEvent.change(screen.getByLabelText('文件'), { target: { files: [new NativeFile(['Synthetic unfinished'], 'unfinished.txt', { type: 'text/plain' })] } });
  chooseAction('记住'); fireEvent.click(screen.getByRole('button', { name: '发送' }));
  await waitFor(() => expect(held).toBeTruthy(), { timeout: 10000 }); expect(uploads()).toHaveLength(1);
  await chooseProject('乙'); expect(input()).toHaveValue('目标项目原草稿');
  await act(async () => { pending.release(); await service.settle(); });
  expect(turns()).toEqual([]);
  await chooseProject('甲'); expect(input()).toHaveValue('#乙/工作 尚未发送原件');
  expect(screen.getByText('unfinished.txt')).toBeInTheDocument();
});
