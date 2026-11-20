import { cleanup, configure, fireEvent, getConfig, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, beforeAll, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { join, resolve, sep } from 'node:path';
import SettingsPage from '@src/features/settings/SettingsPage';
import { settingsApi } from '@src/features/settings/settingsApi';
import { devicesApi } from '@src/features/settings/devicesApi';
import { Library } from '@src/features/library/Library';
import { WeeklyReview } from '@src/features/library/WeeklyReview';
import { libraryApi } from '@src/features/library/libraryApi';
import { forgetDeviceCredential, productFetch, saveDeviceCredential } from '@src/shared/api/deviceTransport';

const repository = resolve(process.cwd(), '../..'), origin = 'http://127.0.0.1:8144';
const nativeFetch = globalThis.fetch;
const elementError = getConfig().getElementError;
let server, runtime, primary;
const projects = [{ id: 'weekly-ui', name: '使用记录样例', scenes: [] }];

beforeAll(async () => {
  // 诊断保留选择器错误，配对码不写入失败快照。
  configure({ getElementError: message => new Error(message) });
  const work = process.env.CHRIPTMAS_APP_ROOT ? resolve(process.env.CHRIPTMAS_APP_ROOT) : join(repository, 'work/r');
  if (!work.startsWith(join(repository, 'work') + sep)) {
    const allocated = join(repository, 'work', 'y6-ui');
    if (work !== allocated && !work.startsWith(allocated + sep)) throw new Error('usage_fixture_root_invalid');
    const marker = JSON.parse(await readFile(join(allocated, '.y6-ui-samples.json'), 'utf8'));
    if (marker.task !== 'Y6-ui' || resolve(marker.repository) !== repository || marker.purpose !== 'isolated samples')
      throw new Error('usage_fixture_owner_invalid');
  }
  await mkdir(work, { recursive: true });
  runtime = await mkdtemp(join(work, 'u-'));
  let diagnostics = '', exited = false;
  server = spawn(join(repository, '.venv/Scripts/python.exe'), [
    join(repository, 'tests/frontend/integration-library/weekly_http_server.py'), runtime, '8144', 'usage',
  ], { cwd: repository, windowsHide: true, env: { ...process.env }, stdio: ['ignore', 'ignore', 'pipe'] });
  server.stderr.setEncoding('utf8');
  server.stderr.on('data', value => { diagnostics = (diagnostics + value).slice(-10000); });
  server.once('exit', () => { exited = true; });
  server.once('error', reason => { diagnostics = String(reason); exited = true; });
  const deadline = Date.now() + 150000;
  while (!diagnostics.includes('Uvicorn running on http://127.0.0.1:8144')) {
    if (exited || Date.now() >= deadline) {
      await writeFile(join(repository, 'work/stage-y/Y6-ui/usage-http-startup.log'), diagnostics);
      throw new Error(exited ? 'usage_http_server_exited' : 'usage_http_server_timeout');
    }
    await new Promise(done => setTimeout(done, 100));
  }
  globalThis.fetch = async (input, options = {}) => {
    const url = new URL(input, origin), headers = new Headers(options.headers);
    if (url.origin === 'http://127.0.0.1:8001') url.host = '127.0.0.1:8144';
    headers.set('Origin', origin);
    return nativeFetch(url, { ...options, headers });
  };
}, 160000);

afterAll(async () => {
  configure({ getElementError: elementError });
  cleanup(); forgetDeviceCredential(); globalThis.fetch = nativeFetch;
  if (server && server.exitCode === null) { const closed = once(server, 'close'); server.kill(); await closed; }
});

async function login(other = false) {
  forgetDeviceCredential();
  const value = await devicesApi.login(other ? 'usage-other' : 'weekly-ui', other ? 'Y6-other-ui-password' : 'Y4-ui-test-password');
  saveDeviceCredential(value);
  if (!other) primary = value;
}
async function writes() {
  const rows = (await readFile(join(runtime, 'requests.jsonl'), 'utf8')).trim().split('\n').filter(Boolean).map(JSON.parse);
  return rows.filter(row => row.method === 'PUT' && row.path === '/api/v2/skill-sync/preferences');
}
async function settings() {
  render(<SettingsPage projectId="weekly-ui" initialSection="connect"/>);
  const row = await screen.findByRole('button', { name: '同步', exact: true });
  fireEvent.click(row);
  const control = await screen.findByRole('switch', { name: '读取使用记录' });
  await waitFor(() => expect(control).toBeEnabled());
  return control;
}

it('reads the actual preference, makes one CAS write, and reads the same counts from the live weekly route', async () => {
  await login();
  const initial = await settingsApi.skillUsage();
  expect(initial.usage_enabled).toBe(false);
  render(<SettingsPage projectId="weekly-ui" initialSection="connect"/>);
  const row = await screen.findByRole('button', { name: '同步', exact: true });
  expect(row).toHaveAttribute('aria-expanded', 'false');
  expect(screen.queryByRole('switch', { name: '读取使用记录' })).not.toBeInTheDocument();
  fireEvent.click(row);
  const control = await screen.findByRole('switch', { name: '读取使用记录' });
  await waitFor(() => expect(control).toBeEnabled()); expect(control).not.toBeChecked();
  const before = (await writes()).length;
  fireEvent.click(control); fireEvent.click(control);
  await waitFor(() => { expect(control).toBeChecked(); expect(control).toBeEnabled(); });
  const saved = await settingsApi.skillUsage(), commands = await writes();
  expect(commands).toHaveLength(before + 1);
  expect(commands.at(-1)).toMatchObject({ expected_revision: initial.revision, usage_enabled: true });
  expect(saved.usage_enabled).toBe(true); expect(saved.revision).toBeGreaterThan(initial.revision);
  const manifest = await productFetch('/api/v2/skill-sync/manifest').then(value => value.json());
  const weekly = await libraryApi.weeklySummary('weekly-ui');
  expect(manifest.usage_enabled).toBe(true); expect(weekly.usage_enabled).toBe(true);
  expect(weekly.groups.unused).toEqual([]);
  expect(weekly.groups.published[0].usage_counts).toEqual({ codex: 1, claude: 0 });
  cleanup(); render(<Library projectId="weekly-ui" projects={projects}/>);
  const published = await screen.findByRole('region', { name: '已发布', exact: true });
  expect(within(published).getByTitle('Codex')).toHaveTextContent('1');
  expect(within(published).getByTitle('Claude Code')).toHaveTextContent('0');
  expect(screen.queryByRole('region', { name: '久未用' })).not.toBeInTheDocument();
  const fixture = JSON.parse(await readFile(join(runtime, 'usage-fixture.json'), 'utf8'));
  expect(fixture.stored_fields).toEqual([['name', 'target', 'time']]);
  const duplicate = await productFetch('/api/v2/skill-sync/reports', { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items: [], uses: [fixture.use] }) }).then(value => value.json());
  expect(duplicate.uses_duplicates).toBe(1);
  expect((await libraryApi.weeklySummary('weekly-ui')).groups.published[0].usage_counts.codex).toBe(1);
  cleanup(); const enabled = await settings(); expect(enabled).toBeChecked();
  fireEvent.click(enabled);
  await waitFor(() => { expect(enabled).not.toBeChecked(); expect(enabled).toBeEnabled(); });
  const disabled = await libraryApi.weeklySummary('weekly-ui');
  expect(disabled.usage_enabled).toBe(false); expect(disabled.groups.unused).toEqual([]);
  expect(disabled.groups.published[0].usage_counts).toEqual({ codex: null, claude: null });
  cleanup();
});

it('refreshes an actual revision conflict without retrying a stale write', async () => {
  await login(); const control = await settings(); expect(control).not.toBeChecked();
  const initial = await settingsApi.skillUsage();
  await settingsApi.saveSkillUsage(true, initial.revision);
  const before = (await writes()).length;
  fireEvent.click(control);
  const error = await screen.findByRole('alert', { name: '' });
  expect(error).toHaveTextContent('设置已变化'); expect(control).toBeDisabled();
  expect(await writes()).toHaveLength(before + 1);
  fireEvent.click(within(error).getByRole('button', { name: '刷新', exact: true }));
  await waitFor(() => { expect(control).toBeChecked(); expect(control).toBeEnabled(); });
  expect(await writes()).toHaveLength(before + 1);
  cleanup();
});

it('settles an accepted write after closing and keeps the next authenticated account independent', async () => {
  await login(); const control = await settings(); expect(control).toBeChecked();
  fireEvent.click(control); cleanup();
  const owner = primary;
  await login(true); const other = await settings();
  expect(other).not.toBeChecked();
  await waitFor(async () => {
    const result = await nativeFetch(origin + '/api/v2/skill-sync/preferences', {
      headers: { Origin: origin, Authorization: 'Bearer ' + owner.key } }).then(value => value.json());
    expect(result.usage_enabled).toBe(false);
  });
  expect((await settingsApi.skillUsage())).toEqual({ revision: 0, usage_enabled: false });
  expect(other).not.toBeChecked(); cleanup();
});

it('renders six groups from the production read model at an explicit reference day as component evidence', async () => {
  const fixture = JSON.parse(await readFile(join(runtime, 'weekly-reference.json'), 'utf8'));
  expect(new Date(fixture.reference).getTime()).toBeGreaterThan(Date.now());
  expect(Object.values(fixture.value.counts).every(value => value > 0)).toBe(true);
  render(<WeeklyReview value={fixture.value} methods={fixture.methods}/>);
  for (const name of ['待确认', '需更新', '冲突', '矛盾', '久未用', '已发布'])
    expect(screen.getByRole('region', { name, exact: true })).toBeInTheDocument();
  expect(within(screen.getByRole('region', { name: '久未用' })).getByTitle('Codex')).toHaveTextContent('1');
  for (const value of Object.values(fixture.value.metrics)) expect(value).toBeNull();
  cleanup();
});
