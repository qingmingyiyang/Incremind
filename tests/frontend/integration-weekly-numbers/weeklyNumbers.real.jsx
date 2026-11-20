import { cleanup, configure, fireEvent, getConfig, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, beforeAll, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { join, resolve, sep } from 'node:path';
import SettingsPage from '@src/features/settings/SettingsPage';
import { Library } from '@src/features/library/Library';
import { WeeklyNumbersHistory } from '@src/shared/ui/WeeklyNumbers';
import { libraryApi } from '@src/features/library/libraryApi';
import { settingsApi } from '@src/features/settings/settingsApi';
import { devicesApi } from '@src/features/settings/devicesApi';
import { forgetDeviceCredential, saveDeviceCredential } from '@src/shared/api/deviceTransport';

const repository = resolve(process.cwd(), '../..'), origin = 'http://127.0.0.1:8158';
const nativeFetch = globalThis.fetch, elementError = getConfig().getElementError;
let server, runtime, fixture;

beforeAll(async () => {
  configure({ getElementError: message => new Error(message) });
  const local = join(repository, 'work/r'), work = resolve(process.env.CHRIPTMAS_APP_ROOT || local);
  if (work !== local && !work.startsWith(local + sep)) {
    const allocated = join(repository, 'work', 'y9-ui'), marker = JSON.parse(await readFile(join(allocated, '.y9-ui-samples.json'), 'utf8'));
    if (work !== allocated && !work.startsWith(allocated + sep) || marker.task !== 'Y9-ui'
        || resolve(marker.repository) !== repository || marker.purpose !== 'isolated samples') throw new Error('numbers_fixture_owner_invalid');
  }
  await mkdir(work, { recursive: true }); runtime = await mkdtemp(join(work, 't-'));
  let diagnostics = '', exited = false;
  server = spawn(join(repository, '.venv/Scripts/python.exe'), [
    join(repository, 'tests/frontend/integration-weekly-numbers/numbers_http_server.py'), runtime, '8158',
  ], { cwd: repository, windowsHide: true, env: { ...process.env }, stdio: ['ignore', 'ignore', 'pipe'] });
  server.stderr.setEncoding('utf8');
  server.stderr.on('data', value => { diagnostics = (diagnostics + value).slice(-10000); });
  server.once('exit', () => { exited = true; });
  server.once('error', error => { diagnostics = String(error); exited = true; });
  const deadline = Date.now() + 180000;
  while (!diagnostics.includes('Y9 fixture ready at 8158')) {
    if (exited || Date.now() >= deadline) {
      await writeFile(join(repository, 'work/stage-y/Y9-ui/numbers-http-startup.log'), diagnostics);
      throw new Error(exited ? 'numbers_http_server_exited' : 'numbers_http_server_timeout');
    }
    await new Promise(done => setTimeout(done, 100));
  }
  fixture = JSON.parse(await readFile(join(runtime, 'numbers-fixture.json'), 'utf8'));
  // 保留真实响应，只配置样例服务地址和同源标头。
  globalThis.fetch = (input, options = {}) => {
    const url = new URL(input, origin), headers = new Headers(options.headers);
    if (['http://127.0.0.1:8001', 'http://127.0.0.1:8159'].includes(url.origin)) url.host = '127.0.0.1:8158';
    headers.set('Origin', origin);
    return nativeFetch(url, { ...options, headers });
  };
}, 190000);

afterAll(async () => {
  cleanup(); forgetDeviceCredential(); globalThis.fetch = nativeFetch; configure({ getElementError: elementError });
  if (server && server.exitCode === null) {
    const closed = once(server, 'close'); await writeFile(join(runtime, 'stop-requested'), 'Y9-ui'); await closed;
  }
});

async function login(other = false) {
  forgetDeviceCredential();
  saveDeviceCredential(await devicesApi.login(other ? 'numbers-other' : 'numbers-ui', other ? 'Y9-other-test-password' : 'Y9-ui-test-password'));
}
const values = root => [...root.querySelectorAll('[data-metric]')].map(node => ({ key: node.dataset.metric, value: node.title, text: node.textContent }));

it('reads global real facts in both pages, then expands exactly the same five calendar weeks', async () => {
  await login();
  const selected = await libraryApi.weeklySummary(fixture.project_id), global = await libraryApi.weeklySummary(null);
  expect(selected.metrics).toEqual(global.metrics); expect(selected.weeks).toHaveLength(5);
  expect(global.metrics).toMatchObject({ inputs: fixture.inputs, confirmed: fixture.confirmed, used_methods: fixture.used_methods });
  expect(global.metrics.median_days_to_first_use).toBeGreaterThan(0);
  render(<Library projectId={fixture.project_id} projects={[{ id: fixture.project_id, name: '周数字样例', scenes: [] }]}/>);
  const library = await screen.findByRole('group', { name: '本周数字', exact: true });
  const actual = values(library); cleanup();
  render(<SettingsPage projectId={fixture.project_id} initialSection="data"/>);
  const settings = await screen.findByRole('region', { name: '每周数字', exact: true });
  const disclose = await within(settings).findByRole('button', { name: /^本周数字/ });
  expect(disclose).toHaveAttribute('aria-expanded', 'false'); expect(within(settings).queryByRole('region', { name: '最近五周' })).not.toBeInTheDocument();
  expect(values(within(settings).getByRole('group', { name: '本周数字', exact: true }))).toEqual(actual);
  fireEvent.click(disclose);
  const history = within(settings).getByRole('region', { name: '最近五周' });
  expect([...history.querySelectorAll('time')].map(node => node.dateTime)).toEqual(global.weeks.map(week => week.week_start));
  expect(values(history).slice(0, 4)).toEqual(actual);
  cleanup();
});

it('retains global numbers while project, scene and query only filter the groups', async () => {
  const global = await libraryApi.weeklySummary(null);
  for (const [project, scene, q] of [[fixture.other_project_id, null, ''], [fixture.project_id, '不存在的场景', ''], [fixture.project_id, null, '无匹配资料']]) {
    const filtered = await libraryApi.weeklySummary(project, { scene, q });
    expect(filtered.metrics).toEqual(global.metrics); expect(filtered.weeks).toEqual(global.weeks);
    expect(Object.values(filtered.counts).every(value => value === 0)).toBe(true);
  }
});

it('keeps the weekly inbox shortcut and restores the ordinary filters after returning to all scenes', async () => {
  render(<Library projectId={fixture.project_id} projects={[{ id: fixture.project_id, name: '周数字样例', scenes: [] }]}/>);
  const sidebar = screen.getByRole('complementary', { name: '场景' });
  const inbox = await within(sidebar).findByRole('button', { name: '打开收件箱 · 0', exact: true });
  expect(inbox).toHaveAttribute('title', '打开收件箱 · 0');
  expect(inbox.querySelector('svg.lucide-inbox')).not.toBeNull();
  fireEvent.click(inbox.querySelector('svg'));
  await waitFor(() => expect(within(sidebar).getByRole('button', { name: /^收件箱 / })).toHaveAttribute('aria-pressed', 'true'));
  fireEvent.click(within(sidebar).getByRole('button', { name: '全部', exact: true }));
  await waitFor(() => expect(screen.getByRole('button', { name: /^生效 / })).toHaveAttribute('aria-pressed', 'true'));
  expect(within(sidebar).getByRole('button', { name: '全部', exact: true })).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(screen.getByRole('button', { name: /^生效 / }));
  await waitFor(() => expect(screen.queryByRole('group', { name: '本周数字', exact: true })).not.toBeInTheDocument());
  expect(within(sidebar).getByRole('button', { name: /^收件箱 / }).querySelector('svg')).toBeNull();
  fireEvent.click(await screen.findByRole('button', { name: /^本周 / }));
  await within(sidebar).findByRole('button', { name: '打开收件箱 · 0', exact: true });
  const requests = (await readFile(join(runtime, 'requests.jsonl'), 'utf8')).trim().split('\n').filter(Boolean).map(JSON.parse);
  expect(requests.some(row => row.path.endsWith('/download'))).toBe(false);
  cleanup();
});

it('uses actual preference writes for unknown uses, and keeps empty-account zeros distinct', async () => {
  const current = await settingsApi.skillUsage();
  const disabled = await settingsApi.saveSkillUsage(false, current.revision);
  const unknown = await libraryApi.weeklySummary(null);
  expect(unknown.metrics.used_methods).toBeNull(); expect(unknown.metrics.median_days_to_first_use).toBeNull();
  render(<SettingsPage projectId={fixture.project_id} initialSection="data"/>);
  const region = await screen.findByRole('region', { name: '每周数字', exact: true });
  await within(region).findByRole('button', { name: /^本周数字/ });
  expect(within(region).getByLabelText('被用到的方法条数')).toHaveTextContent('—');
  await settingsApi.saveSkillUsage(true, disabled.revision);
  const credential = await devicesApi.login('numbers-other', 'Y9-other-test-password');
  const empty = await nativeFetch(origin + '/api/v2/weekly/summary', { headers: {
    Origin: origin, Authorization: 'Bearer ' + credential.key,
  } }).then(response => response.json());
  expect(empty.metrics).toEqual({ inputs: 0, confirmed: 0, used_methods: null, median_days_to_first_use: null });
  saveDeviceCredential(credential); window.dispatchEvent(new Event('chriptmas-user-space'));
  await waitFor(() => expect(within(screen.getByRole('region', { name: '每周数字', exact: true }))
    .getByLabelText('投入条数')).toHaveTextContent('0'));
  expect(within(screen.getByRole('region', { name: '每周数字', exact: true }))
    .getByLabelText('被用到的方法条数')).toHaveTextContent('—'); cleanup();
});

it('renders cross-year weeks from the production read model with an explicit reference, separately from live HTTP', async () => {
  const reference = JSON.parse(await readFile(join(runtime, 'numbers-cross-year.json'), 'utf8'));
  expect(reference.kind).toBe('production-read-model-reference'); expect(reference.value.weeks).toHaveLength(5);
  render(<WeeklyNumbersHistory weeks={reference.value.weeks}/>);
  const dates = [...screen.getByRole('region', { name: '最近五周' }).querySelectorAll('time')];
  expect(dates[0].dateTime).toBe('2027-01-04T00:00:00+08:00'); expect(dates[1].dateTime).toBe('2026-12-28T00:00:00+08:00');
  cleanup();
});
