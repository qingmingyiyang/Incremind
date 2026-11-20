import { readFileSync } from 'node:fs';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from 'vitest';
import { AppRouter, jobPollDelay, readRoute } from '@src/AppRouter';
import { forgetDeviceCredential } from '@src/shared/api/deviceTransport';
import { delayedRequest } from './integration-settings/realSettingsServer';
import { realAppServer, saturateOwnedServer } from './integration-app/appFixture';

let fixture, project, remembered, releasePressure;
const parameters = () => new URLSearchParams(window.location.hash.slice(1));
const elapsed = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
function navigate(hash) {
 act(() => { window.history.replaceState(null, '', hash); window.dispatchEvent(new Event('hashchange')); });
}
async function pageReady(view) {
 if (view === 'workbench') await screen.findByRole('textbox', { name: '输入' });
 else if (view === 'library') await screen.findByText('生效', { exact: true });
 else if (view === 'settings') await waitFor(() => expect(document.querySelector('.settings-page')).toBeInTheDocument());
 else await screen.findByRole('navigation', { name: '伙伴模式' });
}
async function openTray() {
 const trigger = screen.getByRole('button', { name: '进度', exact: true });
 if (trigger.getAttribute('aria-expanded') !== 'true') fireEvent.click(trigger);
 return screen.getByRole('region', { name: '进度列表', exact: true });
}
async function jobRow(id) {
 const job = (await fixture.read('jobs?project_id=default')).items.find(row => row.id === id);
 expect(job).toBeDefined();
 const tray = await openTray();
 return within((await within(tray).findByRole('button', { name: job.title, exact: true })).closest('.ui-tray-row'));
}
async function createTurn(intent, text) {
 const response = await fetch('/api/v2/workbench/turns', { method: 'POST',
  headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
  body: JSON.stringify({ project_id: 'default', intent, text: '#日常 ' + text }) });
 const value = await response.json();
 const code = typeof value.detail === 'string' && /^[a-z0-9_]+$/i.test(value.detail) ? value.detail : 'details_unavailable';
 expect(response.ok, 'turn_http_' + response.status + '_' + code).toBe(true); const turn = value.turn;
 expect(turn.id).toBeTruthy(); expect(turn.thread_id).toBeTruthy(); return turn;
}
beforeAll(async () => {
 fixture = await realAppServer({ dataset: 'routing' });
 project = (await fixture.read('projects')).items.find(row => row.id === fixture.samples.private_project_id);
 remembered = await createTurn('remember', '路由验收原件，只保存隔离样例。');
}, 180000);
beforeEach(() => { localStorage.clear(); forgetDeviceCredential(); navigate('/#view=workbench&project_id=default'); fixture.requests.length = 0; });
afterEach(async () => {
 await releasePressure?.(); releasePressure = undefined;
 cleanup(); await fixture?.settle(); globalThis.jsdom.reconfigure({ url: 'http://localhost/' }); navigate('/');
});
afterAll(async () => { await fixture?.close(); }, 30000);

const routes = [
 ['workbench', 'workbench'], ['home', 'workbench'], ['workspace', 'workbench'], ['library', 'library'],
 ['settings', 'settings'], ['companion', 'companion'], ['recognition', 'library'],
 ['rebuild-library-overview', 'library'], ['rebuild-library-tag-filter', 'workbench'],
 ['rebuild-whitebox-export', 'workbench'], ['rebuild-four-layer-memory', 'workbench'],
 ['rebuild-media-workflow', 'workbench'], ['rebuild-settings', 'settings'], ['rebuild-model-selection', 'settings'],
 ['rebuild-agent-organization', 'workbench'], ['rebuild-companion', 'companion'],
 ['rebuild-developer-studio', 'workbench'], ['rebuild-video-detail', 'library'], ['rebuild-video-workflow', 'library'],
 ['rebuild-project-skill-overview', 'workbench'], ['rebuild-project-brain', 'library'],
 ['rebuild-local-vault', 'workbench'], ['rebuild-provider-checkup', 'workbench'],
 ['rebuild-self-use-alpha', 'workbench'], ['rebuild-self-use-alpha-readiness', 'workbench'],
 ['rebuild-task-center', 'workbench'], ['rebuild-world-intelligence', 'workbench'],
 ['rebuild-task-detail', 'workbench'], ['legacy-intake', 'workbench'], ['rebuild-contract', 'workbench'],
 ['rebuild-workbench-intake', 'workbench'],
];
it.each(routes)('normalizes the actual %s route to %s', (view, expected) => {
 navigate('#view=' + view + '&project_id=' + project.id); const route = readRoute();
 expect(route.view).toBe(expected); expect(route.projectId).toBe(project.id); expect(route.scopeKind).toBe('personal');
 expect(parameters().get('view')).toBe(expected); expect(parameters().get('project_id')).toBe(project.id);
 if (view === 'rebuild-model-selection') expect(parameters().get('section')).toBe('model');
});
it.each(['workbench', 'library', 'settings', 'companion'])('renders the actual %s page through exactly one shared Shell', async view => {
 navigate('#view=' + view + '&project_id=' + project.id); render(<AppRouter/>); await pageReady(view);
 expect(document.querySelectorAll('.ui-shell')).toHaveLength(1);
 expect(screen.getAllByRole('navigation', { name: '主导航' })).toHaveLength(1);
 expect(within(screen.getByRole('navigation', { name: '主导航' })).getAllByRole('button')).toHaveLength(3);
 expect(document.querySelector('.rebuild-home-shell')).toBeNull();
 expect(document.querySelector('.app-router-page')).toHaveAttribute('data-page-view', view);
});
it('retries a real failed backup through the original tray', async () => {
 render(<AppRouter/>); await pageReady('workbench');
 const row = await jobRow(fixture.samples.backup_job_id); fireEvent.click(row.getByRole('button', { name: '重试', exact: true }));
 await waitFor(() => expect(fixture.requests.find(row => row.path === '/api/v2/jobs/' + fixture.samples.backup_job_id + '/retry')?.status).toBe(200));
 expect(fixture.requests.filter(row => row.path === '/api/v2/jobs/' + fixture.samples.backup_job_id + '/retry')).toHaveLength(1);
 expect((await fixture.read('jobs?project_id=default')).items.some(row => row.id === fixture.samples.backup_job_id)).toBe(false);
});
it('defaults to workbench and restores the project before rendering the actual page', async () => {
 localStorage.setItem('chriptmas-v2-project-id', project.id); navigate('/'); render(<AppRouter/>); await pageReady('workbench');
 expect(parameters().get('project_id')).toBe(project.id);
 await waitFor(() => expect(screen.getByRole('button', { name: '切换项目' })).toHaveTextContent(project.name));
});
it('switches projects preserving page options and removing old object targets', async () => {
 navigate('#view=settings&project_id=default&task=privacy&filter=pending&item_id=old&task_ref=task:old&turn_id=old&intent=review');
 render(<AppRouter/>); await pageReady('settings'); fireEvent.click(screen.getByRole('button', { name: '切换项目' }));
 fireEvent.click(await screen.findByRole('option', { name: project.name, exact: true }));
 expect(parameters().get('project_id')).toBe(project.id); expect(parameters().get('task')).toBe('privacy');
 expect(parameters().get('filter')).toBe('pending'); expect(parameters().get('intent')).toBe('review');
 for (const key of ['item_id', 'task_ref', 'turn_id']) expect(parameters().has(key)).toBe(false);
 expect(localStorage.getItem('chriptmas-v2-project-id')).toBe(project.id);
});
it('renders the actual router with native inaccessible localStorage', async () => {
 globalThis.jsdom.reconfigure({ url: 'about:/owned#view=workbench&project_id=default' });
 expect(() => window.localStorage.getItem('owned')).toThrow();
 expect(readRoute()).toEqual({ hash: '#view=workbench&project_id=default', view: 'workbench', projectId: 'default', scopeKind: 'personal' });
 render(<AppRouter/>); await pageReady('workbench');
 expect(document.querySelectorAll('.ui-shell')).toHaveLength(1);
});
it('opens the actual pending document and remember receipt at their exact addresses', async () => {
 const jobs = (await fixture.read('jobs?project_id=default')).items;
 const document = jobs.find(row => row.target?.type === 'document' && row.target.id === fixture.samples.document_id);
 const turn = jobs.find(row => row.target?.type === 'turn' && row.target.id === remembered.id);
 expect(document).toBeDefined(); expect(turn).toBeDefined(); render(<AppRouter/>); await pageReady('workbench');
 fireEvent.click((await jobRow(document.id)).getByRole('button', { name: document.title, exact: true }));
 await waitFor(() => expect(parameters().get('document_id')).toBe(fixture.samples.document_id));
 expect(parameters().get('view')).toBe('library'); expect(parameters().get('layer')).toBe('note');
 fireEvent.click((await jobRow(turn.id)).getByRole('button', { name: turn.title, exact: true }));
 await waitFor(() => expect(parameters().get('turn_id')).toBe(remembered.id));
 expect(parameters().get('view')).toBe('workbench'); expect(parameters().get('thread_id')).toBe(remembered.thread_id);
});
it('opens a real do receipt in its exact workbench thread', async () => {
 const original = (await fixture.read('settings')).model.generation;
 expect(original.has_api_key).toBe(false); expect(original.model).toBe('');
 const configure = (allow_remote, expected_revision) => fixture.write('settings/model', { purpose: 'generation',
  base_url: original.base_url, model: '', api_key: '', enabled: false, allow_remote, expected_revision }, 'PUT');
 await configure(true, original.revision);
 try {
  const turn = await createTurn('auto', '更新热词表：\n界面验收词');
  expect(turn.intent).toBe('do');
  const job = (await fixture.read('jobs?project_id=default')).items.find(row => row.target?.id === turn.id);
  expect(job.kind).toBe('task'); render(<AppRouter/>); await pageReady('workbench');
  fireEvent.click((await jobRow(job.id)).getByRole('button', { name: job.title, exact: true }));
  await waitFor(() => expect(parameters().get('turn_id')).toBe(turn.id));
  expect(parameters().get('view')).toBe('workbench'); expect(parameters().get('thread_id')).toBe(turn.thread_id);
 } finally {
  const current = (await fixture.read('settings')).model.generation;
  expect(current.has_api_key).toBe(false); expect(current.enabled).toBe(false);
  await configure(false, current.revision);
 }
});
it('uses exact processing and settled polling intervals with native processing requests', async () => {
 expect(jobPollDelay(0, true)).toBe(1500); expect(jobPollDelay(0, false)).toBe(15000);
 const times = []; fixture.beforeRequest = entry => { if (entry.path === '/api/v2/jobs') times.push(Date.now()); };
 render(<AppRouter/>); await waitFor(() => expect(times).toHaveLength(1));
 await elapsed(1000); expect(times).toHaveLength(1);
 await waitFor(() => expect(times).toHaveLength(2), { timeout: 2500 });
 expect(times[1] - times[0]).toBeGreaterThanOrEqual(1500);
 cleanup(); const completed = times.length; await elapsed(1700); expect(times).toHaveLength(completed);
});
it('aborts old project jobs and ignores a late real HTTP response', async () => {
 const delay = delayedRequest(); let oldSignal;
 fixture.afterResponse = async entry => {
  if (entry.path === '/api/v2/jobs' && new URLSearchParams(entry.query).get('project_id') === 'default') {
   oldSignal = entry.signal; await delay.promise;
  }
 };
 render(<AppRouter/>); await pageReady('workbench'); await waitFor(() => expect(oldSignal).toBeDefined());
 await openTray(); navigate('#view=workbench&project_id=' + project.id); const tray = await openTray();
 expect(await within(tray).findByRole('button', { name: '另一项目真实原件', exact: true })).toBeInTheDocument();
 expect(oldSignal.aborted).toBe(true); await act(async () => { delay.release(); await fixture.settle(); });
 expect(within(tray).queryByRole('button', { name: '界面验收失败原件', exact: true })).not.toBeInTheDocument();
});
it.each([['failed', 'failed_item_id'], ['ready', 'ready_item_id']])('opens actual %s intake using only its supported retry action', async (status, key) => {
 const id = fixture.samples[key], job = (await fixture.read('jobs?project_id=default')).items.find(row => row.id === id);
 expect(job.kind).toBe('intake'); render(<AppRouter/>); await pageReady('workbench');
 fireEvent.click((await jobRow(id)).getByRole('button', { name: '重试', exact: true }));
 await waitFor(() => expect(parameters().get('view')).toBe('library'));
 expect(parameters().get('layer')).toBe('note'); expect(parameters().has('source_id')).toBe(false);
 const writes = fixture.requests.filter(row => row.path === '/api/workspace/v1/items/' + id + '/retry');
 expect(writes).toHaveLength(status === 'failed' ? 1 : 0);
 if (status === 'failed') { expect(writes[0].status).toBe(200); expect(writes[0].body).toEqual({ project_id: 'default' }); }
});
it('retries an actual v2 turn and opens its exact workbench thread', async () => {
 const job = (await fixture.read('jobs?project_id=default')).items.find(row => row.target?.id === remembered.id);
 expect(job.kind).toBe('intake'); expect(job.state).toBe('failed'); render(<AppRouter/>); await pageReady('workbench');
 fireEvent.click((await jobRow(job.id)).getByRole('button', { name: '重试', exact: true }));
 await waitFor(() => expect(parameters().get('turn_id')).toBe(remembered.id));
 const retry = fixture.requests.find(row => row.path === '/api/v2/workbench/turns/' + remembered.id + '/retry');
 expect(retry.status).toBe(200); expect(retry.body).toEqual({ project_id: 'default' });
 expect(parameters().get('view')).toBe('workbench'); expect(parameters().get('thread_id')).toBe(remembered.thread_id);
});
it('opens retired global review in the selected project library and permits switching', async () => {
 localStorage.setItem('chriptmas-v2-project-id', 'default'); navigate('#view=rebuild-library-overview&filter=pending_memory');
 render(<AppRouter/>); await pageReady('library'); expect(parameters().get('project_id')).toBe('default');
 fireEvent.click(screen.getByRole('button', { name: '切换项目' }));
 expect(screen.queryByRole('option', { name: '全部项目', exact: true })).not.toBeInTheDocument();
 fireEvent.click(await screen.findByRole('option', { name: project.name, exact: true })); expect(parameters().get('project_id')).toBe(project.id);
});
it('preserves the current page and failure status when a real intake retry cannot connect', async () => {
 const response = await fetch('/api/workspace/v1/items/text', { method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ project_id: 'default', text: '独立失败重试原件', title: '独立失败重试原件' }) });
 expect(response.ok).toBe(true); const item = await response.json(); expect(item.id).toBeTruthy();
 const process = await fetch('/api/workspace/v1/items/' + item.id + '/process', { method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ project_id: 'default', remote_processing_consent: false }) });
 expect(process.ok).toBe(true); render(<AppRouter/>); await pageReady('workbench');
 const row = await jobRow(item.id); fixture.beforeRequest = async entry => {
  if (entry.path === '/api/workspace/v1/items/' + item.id + '/retry') releasePressure = await saturateOwnedServer(fixture.origin);
 };
 fireEvent.click(row.getByRole('button', { name: '重试', exact: true }));
 expect(await screen.findByRole('button', { name: '重试未完成 · 刷新', exact: true })).toBeInTheDocument();
 expect(parameters().get('view')).toBe('workbench');
 const retry = fixture.requests.find(row => row.path === '/api/workspace/v1/items/' + item.id + '/retry'); expect(retry.status).toBe(503);
 await releasePressure(); releasePressure = undefined;
 const current = await fetch('/api/workspace/v1/items?project_id=default');
 expect(current.ok).toBe(true); expect((await current.json()).items.find(row => row.id === item.id).status).toBe('failed');
});
it('opens retired developer entries in the actual workbench', async () => {
 localStorage.setItem('chriptmas-os-developer-mode', 'false'); navigate('#view=rebuild-contract&project_id=default');
 render(<AppRouter/>); await pageReady('workbench'); expect(parameters().get('view')).toBe('workbench');
 expect(screen.queryByLabelText('开发者模式未开启')).not.toBeInTheDocument();
});
it('uses the configured base for avatar assets and only tokens in router styles', async () => {
 render(<AppRouter/>); await pageReady('workbench');
 expect(screen.getByRole('button', { name: '伙伴', exact: true }).querySelector('img')).toHaveAttribute('src', import.meta.env.BASE_URL + 'mascots/bear-head-ready.webp');
 const css = readFileSync('src/AppRouter.css', 'utf8'); expect(css).not.toMatch(/#[0-9a-f]{3,8}\b/i); expect(css).not.toContain('[data-theme="dark"]');
});
it('opens retired companion panels in the actual four-mode companion', async () => {
 navigate('#view=rebuild-companion&project_id=default&panel=character'); render(<AppRouter/>); await pageReady('companion');
 expect(within(screen.getByRole('navigation', { name: '伙伴模式' })).getAllByRole('button').map(row => row.textContent)).toEqual(['聊聊', '回顾', '专注', '安排']);
});
it('backs off actual unavailable jobs and resets the original interval after recovery', async () => {
 expect([1, 2, 3, 4, 5, 6, 7].map(failures => jobPollDelay(failures, true))).toEqual([1000, 2000, 4000, 8000, 16000, 30000, 30000]);
 const times = [], received = [];
 fixture.beforeRequest = entry => { if (entry.path === '/api/v2/jobs') times.push(Date.now()); };
 fixture.afterResponse = entry => { if (entry.path === '/api/v2/jobs') received.push(Date.now()); };
 releasePressure = await saturateOwnedServer(fixture.origin); render(<AppRouter/>);
 await screen.findByRole('button', { name: '进度暂不可用 · 重试', exact: true });
 await waitFor(() => expect(times).toHaveLength(2), { timeout: 2500 }); expect(times[1] - times[0]).toBeGreaterThanOrEqual(1000);
 expect(document.body.textContent).not.toMatch(/Unexpected|JSON|Bad Gateway/);
 await releasePressure(); releasePressure = undefined;
 await waitFor(() => expect(times).toHaveLength(3), { timeout: 3500 }); expect(times[2] - times[1]).toBeGreaterThanOrEqual(2000);
 await waitFor(() => expect(screen.queryByRole('button', { name: '进度暂不可用 · 重试', exact: true })).not.toBeInTheDocument());
 await waitFor(() => expect(times).toHaveLength(4), { timeout: 2500 });
 expect(times[3] - received[2]).toBeGreaterThanOrEqual(1500);
 expect(times[3] - received[2]).toBeLessThan(2000);
 await waitFor(() => expect(received).toHaveLength(4));
 releasePressure = await saturateOwnedServer(fixture.origin);
 await waitFor(() => expect(times).toHaveLength(5), { timeout: 2500 });
 await waitFor(() => expect(received).toHaveLength(5));
 await waitFor(() => expect(times).toHaveLength(6), { timeout: 1800 });
 expect(times[5] - received[4]).toBeGreaterThanOrEqual(1000);
 expect(times[5] - received[4]).toBeLessThan(2000);
 expect(jobPollDelay(0, true)).toBe(1500); expect(jobPollDelay(0, false)).toBe(15000);
});
it('marks the companion avatar and leaves settings unselected on the companion page', async () => {
 navigate('#view=companion&project_id=default'); render(<AppRouter/>); await pageReady('companion');
 expect(screen.getByRole('button', { name: '伙伴', exact: true })).toHaveAttribute('aria-current', 'page');
 expect(screen.getByRole('button', { name: '设置', exact: true })).not.toHaveAttribute('aria-current');
});
