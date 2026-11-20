import { cleanup, configure, fireEvent, getConfig, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, beforeAll, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { join, resolve, sep } from 'node:path';
import { SkillImportPanel } from '@src/features/library/SkillImportPanel';
import { Library } from '@src/features/library/Library';
import { SkillExports } from '@src/features/settings/SkillExports';
import { libraryApi } from '@src/features/library/libraryApi';
import { settingsApi } from '@src/features/settings/settingsApi';
import { devicesApi } from '@src/features/settings/devicesApi';
import { forgetDeviceCredential, productFetch, saveDeviceCredential } from '@src/shared/api/deviceTransport';

const repository = resolve(process.cwd(), '../..'), origin = 'http://127.0.0.1:8154';
const nativeFetch = globalThis.fetch, elementError = getConfig().getElementError;
let server, runtime;

beforeAll(async () => {
  configure({ getElementError: message => new Error(message) });
  const local = join(repository, 'work/r'), work = resolve(process.env.CHRIPTMAS_APP_ROOT || local);
  if (work !== local && !work.startsWith(local + sep)) {
    const allocated = join(repository, 'work', 'y7-ui'), marker = JSON.parse(await readFile(join(allocated, '.y7-ui-samples.json'), 'utf8'));
    if (work !== allocated && !work.startsWith(allocated + sep) || marker.task !== 'Y7-ui'
        || resolve(marker.repository) !== repository || marker.purpose !== 'isolated samples') throw new Error('imports_fixture_owner_invalid');
  }
  await mkdir(work, { recursive: true }); runtime = await mkdtemp(join(work, 't-'));
  let diagnostics = '', exited = false;
  server = spawn(join(repository, '.venv/Scripts/python.exe'), [
    join(repository, 'tests/frontend/integration-imports/import_http_server.py'), runtime, '8154', 'seed',
  ], { cwd: repository, windowsHide: true, env: { ...process.env }, stdio: ['ignore', 'ignore', 'pipe'] });
  server.stderr.setEncoding('utf8');
  server.stderr.on('data', value => { diagnostics = (diagnostics + value).slice(-10000); });
  server.once('exit', () => { exited = true; });
  server.once('error', error => { diagnostics = String(error); exited = true; });
  const deadline = Date.now() + 180000;
  while (!diagnostics.includes('Y7 fixture ready at 8154')) {
    if (exited || Date.now() >= deadline) {
      await writeFile(join(repository, 'work/stage-y/Y7-ui/imports-http-startup.log'), diagnostics);
      throw new Error(exited ? 'imports_http_server_exited' : 'imports_http_server_timeout');
    }
    await new Promise(done => setTimeout(done, 100));
  }
  // 仅配置真实服务地址和同源标头，响应保持生产接口原样。
  globalThis.fetch = (input, options = {}) => {
    const url = new URL(input, origin), headers = new Headers(options.headers);
    if (url.origin === 'http://127.0.0.1:8001' || url.origin === 'http://127.0.0.1:8155') url.host = '127.0.0.1:8154';
    headers.set('Origin', origin);
    return nativeFetch(url, { ...options, headers });
  };
}, 190000);

afterAll(async () => {
  cleanup(); forgetDeviceCredential(); globalThis.fetch = nativeFetch; configure({ getElementError: elementError });
  if (server && server.exitCode === null) {
    const closed = once(server, 'close'); await writeFile(join(runtime, 'stop-requested'), 'Y7-ui'); await closed;
  }
});

async function login(other = false) {
  forgetDeviceCredential();
  saveDeviceCredential(await devicesApi.login(other ? 'imports-other' : 'imports-ui', other ? 'Y7-other-test-password' : 'Y7-ui-test-password'));
}
async function external(allow) {
  const current = (await settingsApi.load()).external_agent;
  await settingsApi.saveExternalAgent({ ...current, allow_remote: allow, expected_revision: current.revision, revision: undefined });
}
async function commands() {
  return (await readFile(join(runtime, 'requests.jsonl'), 'utf8')).trim().split('\n').filter(Boolean).map(JSON.parse)
    .filter(row => row.method === 'POST' && row.path.endsWith('/adoption'));
}
async function panel() {
  render(<SkillImportPanel/>);
  const value = await screen.findByLabelText('导入结果');
  await waitFor(() => expect(within(value).getByLabelText('共有 4')).toBeInTheDocument());
  return screen.getByRole('dialog', { name: '导入技能' });
}

it('uses the real four group counts and hides first adoption while the current target has no permission', async () => {
  await login(); await external(false);
  const value = await libraryApi.skillImports();
  expect(value.counts).toEqual({ total: 4, duplicates: 1, conflicts: 1, single_side: 2 });
  expect(value.items).toHaveLength(6); expect(value.items.every(row => row.can_adopt === false)).toBe(true);
  const view = await panel();
  expect([...view.querySelectorAll('button')].filter(node => node.textContent === '接管')).toHaveLength(0);
  expect(await commands()).toHaveLength(0);
  cleanup();
});

it('uses explicit CAS actions for initial adoption, cross publication, weekly conflict binding and withdrawal', async () => {
  await external(true);
  const view = await panel(), value = await libraryApi.skillImports();
  const source = value.items.find(row => row.name === 'common-method' && row.target === 'codex');
  let detail = [...view.querySelectorAll('details')].find(node => node.querySelector('summary').textContent.includes('common-method · Codex'));
  fireEvent.click(detail.querySelector('summary'));
  const adopt = await within(detail).findByRole('button', { name: '接管', exact: true });
  fireEvent.click(adopt); fireEvent.click(adopt);
  await within(detail).findByRole('button', { name: '发布到 Claude Code', exact: true });
  const writes = await commands();
  expect(writes).toHaveLength(1); expect(writes[0].body).toEqual({ expected_revision: source.revision });
  const initial = await productFetch('/api/v2/skill-sync/manifest').then(response => response.json());
  expect(initial.items.map(row => row.target)).toEqual(['codex']); expect(initial.adoptions).toHaveLength(1);
  fireEvent.click(within(detail).getByRole('button', { name: '发布到 Claude Code', exact: true }));
  await waitFor(() => expect(within(detail).queryByRole('button', { name: '发布到 Claude Code', exact: true })).not.toBeInTheDocument());
  const both = await productFetch('/api/v2/skill-sync/manifest').then(response => response.json());
  expect(both.items.map(row => row.target).sort()).toEqual(['claude', 'codex']);
  expect(new Set(both.items.map(row => row.export_id)).size).toBe(1);
  const target = both.items.find(row => row.target === 'claude');
  const report = await productFetch('/api/v2/skill-sync/reports', { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items: [{
      name: target.name, target: target.target, revision: target.revision, result: 'conflict', directory_names: [target.name],
    }] }) });
  expect(report.status).toBe(200); expect((await report.json()).accepted).toBe(1);
  const weekly = await libraryApi.weeklySummary(source.project_id);
  expect(weekly.groups.conflicts).toHaveLength(1); expect(weekly.groups.conflicts[0].recognitions).toEqual([]);
  cleanup();
  render(<Library projectId={source.project_id} projects={[{ id: source.project_id, name: '工作方法', scenes: [] }]}/>);
  const conflict = await screen.findByRole('region', { name: '冲突', exact: true });
  fireEvent.click(within(conflict).getByRole('button', { name: '接管', exact: true }));
  const takeover = await screen.findByRole('dialog', { name: '接管', exact: true });
  await waitFor(() => expect(takeover.querySelectorAll('details')).toHaveLength(1));
  detail = takeover.querySelector('details');
  expect(detail.querySelector('summary')).toHaveTextContent('common-method · Claude Code');
  fireEvent.click(await within(detail).findByRole('button', { name: '接管', exact: true }));
  await within(detail).findByRole('button', { name: '撤回', exact: true });
  const linked = await productFetch('/api/v2/skill-sync/manifest').then(response => response.json());
  expect(linked.adoptions).toHaveLength(2); expect(new Set(linked.items.map(row => row.export_id)).size).toBe(1);
  expect(await commands()).toHaveLength(2);
  fireEvent.click(within(detail).getByRole('button', { name: '撤回', exact: true }));
  await waitFor(async () => expect((await productFetch('/api/v2/skill-sync/manifest').then(response => response.json())).items).toEqual([]));
  const withdrawn = (await libraryApi.skillImports()).items.find(row => row.id === source.id);
  expect(withdrawn.publications[0].publish_targets.sort()).toEqual(['claude', 'codex']);
  await within(detail).findByRole('button', { name: '发布到 Codex', exact: true });
  await within(detail).findByRole('button', { name: '发布到 Claude Code', exact: true });
  cleanup();
});

it('opens an imported draft from the existing project export list as its exact original document', async () => {
  const current = await libraryApi.skillImports(), source = current.items.find(row => row.name === 'common-method' && row.target === 'codex');
  const catalog = await libraryApi.skillExports(source.project_id), draft = catalog.items.find(row => row.source_import_id === source.id);
  expect(draft.document_origin).toBe('import'); expect(draft.document.content).toBe(source.content);
  render(<SkillExports projectId={source.project_id}/>);
  fireEvent.click(screen.getByRole('button', { name: '导出为 skill', exact: true }));
  fireEvent.click(await screen.findByRole('button', { name: 'common-method', exact: true }));
  const original = await screen.findByLabelText('技能原文');
  expect(original.textContent).toBe(source.content);
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '保存草稿', exact: true })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: '重新生成', exact: true })).not.toBeInTheDocument();
  expect(screen.queryByRole('region', { name: '来源认识', exact: true })).not.toBeInTheDocument();
  cleanup();
});

it('reads an independent empty import collection in another real account', async () => {
  await login(true);
  const value = await libraryApi.skillImports();
  expect(value.project_id).toBeNull(); expect(value.items).toEqual([]);
  render(<SkillImportPanel/>);
  await screen.findByLabelText('共有 0');
  expect(screen.queryByText(/codex-only/)).not.toBeInTheDocument();
  cleanup();
});
