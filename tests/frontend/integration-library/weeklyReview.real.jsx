import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, beforeAll, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { Library } from '@src/features/library/Library';
import { Shell, Tray } from '@src/shared/ui';
import { libraryApi } from '@src/features/library/libraryApi';
import { devicesApi } from '@src/features/settings/devicesApi';
import { forgetDeviceCredential, saveDeviceCredential, saveMobileDeviceSession } from '@src/shared/api/deviceTransport';
import { clientCapabilities } from '@src/shared/lib/clientCapabilities';
import { countRestBudget } from '@src/shared/lib/restBudget';

const repository = resolve(process.cwd(), '../..'), origin = 'http://127.0.0.1:8138';
const nativeFetch = globalThis.fetch;
let server, runtime, mobileAuthorization = null;
const projects = [{ id: 'weekly-ui', name: '回顾样例', scenes: [] }, { id: 'weekly-quiet', name: '普通样例', scenes: [] }];

beforeAll(async () => {
  const work = join(repository, 'work/r');
  await mkdir(work, { recursive: true });
  runtime = await mkdtemp(join(work, 'weekly-http-'));
  let diagnostics = '', exited = false;
  server = spawn(join(repository, '.venv/Scripts/python.exe'), [
    join(repository, 'tests/frontend/integration-library/weekly_http_server.py'), runtime, '8138',
  ], { cwd: repository, windowsHide: true, env: { ...process.env }, stdio: ['ignore', 'ignore', 'pipe'] });
  server.stderr.setEncoding('utf8');
  server.stderr.on('data', text => { diagnostics = (diagnostics + text).slice(-10000); });
  server.once('exit', () => { exited = true; });
  server.once('error', reason => { diagnostics = String(reason); exited = true; });
  const deadline = Date.now() + 150000;
  while (!diagnostics.includes('Uvicorn running on http://127.0.0.1:8138')) {
    if (exited || Date.now() >= deadline) {
      await writeFile(join(repository, 'work/stage-y/Y4/weekly-http-startup.log'), diagnostics);
      throw new Error(exited ? 'weekly_http_server_exited' : 'weekly_http_server_timeout');
    }
    await new Promise(resolveWait => setTimeout(resolveWait, 100));
  }
  // Node 测试只配置实际地址、同源标头和原生认证运输，响应全部来自生产 HTTP 路由。
  globalThis.fetch = async (input, options = {}) => {
    const url = new URL(input, origin);
    if (url.origin === 'http://127.0.0.1:8001') url.host = '127.0.0.1:8138';
    const headers = new Headers(options.headers);
    headers.set('Origin', origin);
    if (mobileAuthorization) headers.set('Authorization', mobileAuthorization);
    return nativeFetch(url, { ...options, headers });
  };
}, 160000);

afterAll(async () => {
  cleanup(); forgetDeviceCredential(); mobileAuthorization = null; globalThis.fetch = nativeFetch;
  if (server && server.exitCode === null) {
    const closed = once(server, 'close'); server.kill(); await closed;
  }
});

async function requests() {
  return (await readFile(join(runtime, 'requests.jsonl'), 'utf8')).trim().split('\n').filter(Boolean).map(JSON.parse);
}
async function writes(method, identity) {
  return (await requests()).filter(row => row.method === method && row.path.endsWith(`/${identity}/publication`));
}
async function login(mobile = false) {
  forgetDeviceCredential(); mobileAuthorization = null;
  const credential = await devicesApi.login('weekly-ui', 'Y4-ui-test-password');
  if (mobile) {
    saveMobileDeviceSession(credential.device);
    mobileAuthorization = 'Bearer ' + credential.key;
  } else saveDeviceCredential(credential);
  return credential;
}
function mount(project = 'weekly-ui', shell = true, props = {}) {
  const page = <Library projectId={project} projects={projects} {...props}/>;
  return render(shell ? <Shell active="library" project={project} projects={projects} tray={<Tray/>}>{page}</Shell> : page);
}
async function weekly() { return libraryApi.weeklySummary('weekly-ui'); }
async function waitWeekly() {
  const tab = await screen.findByRole('button', { name: /^本周 / });
  await waitFor(() => expect(tab).toHaveAttribute('aria-pressed', 'true'));
  return tab;
}

it('uses real review, update, withdrawal and Android publication actions with one CAS write per export', async () => {
  const credential = await login();
  const initial = await weekly(), source = initial.groups.published[0];
  expect(initial.counts.pending).toBe(1); expect(initial.counts.needs_update).toBe(1);
  expect(initial.counts.conflicts).toBe(1); expect(initial.counts.contradictions).toBe(1);
  expect(initial.counts.published).toBe(1); expect(initial.usage_enabled).toBe(false);
  expect(new Set(source.publications.map(row => row.published_revision)).size).toBe(2);
  const view = mount(); await waitWeekly();
  const budget = countRestBudget(view.container);
  expect(budget.actionable).toBeLessThanOrEqual(22); expect(budget.chars).toBeLessThanOrEqual(70);
  for (const name of ['待确认', '需更新', '冲突', '矛盾', '已发布']) expect(screen.getByRole('region', { name })).toBeInTheDocument();
  expect(screen.queryByRole('region', { name: '久未用' })).not.toBeInTheDocument();
  expect(screen.queryByRole('switch', { name: '发布 另一份对照认识。' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '逐条确认' }));
  await screen.findByText('待确认的复盘认识。');
  await waitFor(() => expect(screen.getByRole('button', { name: '确认', exact: true })).toBeEnabled());
  fireEvent.click(screen.getByRole('button', { name: '确认', exact: true }));
  await screen.findByText('1 确认 · 0 丢弃');
  const back = screen.getAllByRole('button', { name: '回到列表' });
  fireEvent.click(back[back.length - 1]);
  await waitFor(async () => expect((await weekly()).counts.pending).toBe(0));
  expect((await weekly()).counts.published).toBe(1);
  await screen.findByRole('region', { name: '需更新' });
  const command = source.publications[0], beforeUpdate = (await writes('PUT', command.export_id)).length;
  fireEvent.click(within(screen.getByRole('region', { name: '需更新' })).getByRole('button', { name: '更新' }));
  await waitFor(async () => expect((await weekly()).counts.needs_update).toBe(0));
  const updated = await writes('PUT', command.export_id);
  expect(updated).toHaveLength(beforeUpdate + 1);
  expect(updated.at(-1).expected_revision).toBe(command.expected_revision);
  const published = (await weekly()).groups.published[0];
  const beforeRevoke = (await writes('DELETE', command.export_id)).length;
  fireEvent.click(await screen.findByRole('switch', { name: `发布 ${published.text}` }));
  await waitFor(async () => expect((await weekly()).counts.published).toBe(0));
  expect(await writes('DELETE', command.export_id)).toHaveLength(beforeRevoke + 1);
  expect((await writes('DELETE', command.export_id)).at(-1).expected_revision).toBe(published.publications[0].expected_revision);
  cleanup();
  forgetDeviceCredential();
  saveMobileDeviceSession(credential.device);
  mobileAuthorization = 'Bearer ' + credential.key;
  expect(clientCapabilities().skillExport).toBe(false);
  mount('weekly-ui', false);
  await waitWeekly();
  fireEvent.click(screen.getByRole('button', { name: /^生效 / }));
  const unpublished = await screen.findByRole('switch', { name: `发布 ${published.text}` });
  expect(unpublished).not.toBeChecked(); expect(unpublished).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: published.text, exact: true }));
  const detail = await screen.findByRole('dialog', { name: '认识', exact: true });
  const detailSwitch = within(detail).getByRole('switch', { name: `发布 ${published.text}` });
  expect(detailSwitch).not.toBeChecked(); expect(detailSwitch).toBeEnabled();
  fireEvent.click(detailSwitch);
  await waitFor(async () => expect((await weekly()).counts.published).toBe(1));
  fireEvent.click(within(detail).getByRole('button', { name: '关闭', exact: true }));
  fireEvent.click(screen.getByRole('button', { name: '资料库更多' }));
  expect(screen.queryByRole('menuitem', { name: '导出为 skill' })).not.toBeInTheDocument();
  expect(screen.queryByRole('dialog', { name: 'skill 草稿' })).not.toBeInTheDocument();
  const latest = (await weekly()).groups.published[0];
  await libraryApi.edit('weekly-ui', latest, latest.text, []);
  cleanup(); mount('weekly-ui', false); await waitWeekly();
  const updateGroup = await screen.findByRole('region', { name: '需更新' });
  fireEvent.click(within(updateGroup).getByRole('button', { name: '更新' }));
  await waitFor(() => expect(within(screen.getByRole('region', { name: '需更新' })).getByRole('alert')).toHaveTextContent('来源不可用'));
  const removal = (await weekly()).groups.needs_update[0].publications[0];
  const beforeRemoval = (await writes('DELETE', removal.export_id)).length;
  fireEvent.click(within(screen.getByRole('region', { name: '需更新' })).getByRole('button', { name: '撤回' }));
  await waitFor(async () => expect((await weekly()).counts.published).toBe(0));
  expect(await writes('DELETE', removal.export_id)).toHaveLength(beforeRemoval + 1);
  cleanup();
}, 180000);

it('keeps the ordinary Android active view when the current project has no review groups', async () => {
  await login(true);
  const scoped = await libraryApi.weeklySummary('weekly-quiet');
  expect(Object.values(scoped.counts).every(value => value === 0)).toBe(true);
  const view = mount('weekly-quiet');
  await screen.findByRole('button', { name: '已核对的普通认识。' });
  await waitFor(() => expect(screen.getByRole('button', { name: /^生效 / })).toHaveAttribute('aria-pressed', 'true'));
  expect(screen.queryByRole('button', { name: /^本周 / })).not.toBeInTheDocument();
  expect(screen.queryByRole('switch', { name: '发布 已核对的普通认识。' })).not.toBeInTheDocument();
  const budget = countRestBudget(view.container);
  expect(budget.actionable).toBeLessThanOrEqual(22); expect(budget.chars).toBeLessThanOrEqual(70);
  cleanup();
});

it('loads publication eligibility when a method detail is reached from the note layer', async () => {
  await login(true);
  const fixture = JSON.parse(await readFile(join(runtime, 'weekly-fixture.json'), 'utf8'));
  const detail = await libraryApi.drill('weekly-ui', 'insight', fixture.method_id);
  const method = await libraryApi.edit('weekly-ui', detail.insight, detail.insight.text, ['验收之前']);
  mount('weekly-ui', false, { initialLayer: 'note', documentId: fixture.document_id });
  const note = await screen.findByRole('dialog', { name: '整理稿', exact: true });
  fireEvent.click(within(note).getByRole('button', { name: '认识', exact: true }));
  const grown = await screen.findByRole('dialog', { name: '认识', exact: true });
  fireEvent.click(within(grown).getByRole('button', { name: method.text, exact: true }));
  const panel = await screen.findByRole('dialog', { name: '认识', exact: true });
  expect(await within(panel).findByRole('switch', { name: `发布 ${method.text}` })).toBeEnabled();
  cleanup();
});
