import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from 'vitest';
import { Library } from '@src/features/library/Library';
import { realSettingsServer, delayedRequest } from './integration-settings/realSettingsServer';

let service, sample, projects;
async function control(path, body) {
  const response = await fetch(service.origin + '/test/gaps/' + path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error('historical_gap_control_failed:' + response.status);
  return response.json();
}
beforeAll(async () => {
  service = await realSettingsServer({ serverScript: 'tests/frontend/integration-library-gaps/server.py' });
}, 180000);
beforeEach(async () => {
  localStorage.clear(); window.location.hash = 'view=library&project_id=alpha';
  sample = await control('reset', { include_gap: true });
  projects = (await control('state')).projects;
  service.requests.length = 0;
});
afterEach(async () => { cleanup(); await service.settle(); window.location.hash = ''; });
afterAll(async () => { await service?.close(); });
const dismissals = () => service.requests.filter(row => row.path.endsWith('/dismiss'));
const rowLabel = () => sample.question + ' 3 次 · ' + sample.stamp.slice(5, 10).replace('-', '·');
async function openMenu() {
  await waitFor(() => expect(service.requests.some(row => row.path.endsWith('/gaps') && row.status === 200)).toBe(true));
  fireEvent.click(screen.getByRole('button', { name: '资料库更多' }));
}
async function openGaps() {
  await openMenu();
  fireEvent.click(await screen.findByRole('menuitem', { name: '待补 1' }));
  return screen.getByRole('dialog', { name: '待补' });
}

it('shows the scoped count and existing question in FocusPanel and dismisses only its ID', async () => {
  const navigation = [];
  render(<Library projectId="alpha" projects={projects} onNavigate={(...args) => { navigation.push(args); }}/>);
  const panel = await openGaps();
  expect(panel).toHaveTextContent('3 次 · ' + sample.stamp.slice(5, 10).replace('-', '·'));
  fireEvent.click(within(panel).getByRole('button', { name: rowLabel() }));
  expect(navigation).toEqual([['workbench', { project_id: 'alpha', compose: { scene: '阅读', intent: 'remember' } }]]);
  expect(service.requests.filter(row => row.path.endsWith('/turns'))).toEqual([]);
  fireEvent.click(within(panel).getByRole('button', { name: '丢弃 ' + sample.question }));
  await waitFor(() => expect(within(panel).queryByText(sample.question)).not.toBeInTheDocument());
  expect(dismissals()).toHaveLength(1);
  expect(dismissals()[0]).toMatchObject({ path: '/api/v2/library/gaps/gap-1/dismiss', body: { project_id: 'alpha' }, status: 204 });
  expect((await control('state')).dismissals).toEqual([expect.objectContaining({ gap_id: 'gap-1', project_id: 'alpha' })]);
});

it('hides the whole zero-count menu item', async () => {
  await control('reset', { include_gap: false });
  render(<Library projectId="alpha" projects={projects}/>);
  await openMenu();
  expect(screen.queryByRole('menuitem', { name: /待补/ })).not.toBeInTheDocument();
});

it('accepts the actual empty 204 dismissal without parsing a JSON body', async () => {
  let empty;
  service.afterResponse = async (request, response) => {
    if (request.path.endsWith('/dismiss')) empty = await response.clone().text();
  };
  render(<Library projectId="alpha" projects={projects}/>);
  const panel = await openGaps();
  fireEvent.click(within(panel).getByRole('button', { name: '丢弃 ' + sample.question }));
  await waitFor(() => expect(within(panel).queryByText(sample.question)).not.toBeInTheDocument());
  expect(empty).toBe(''); expect(dismissals()[0].status).toBe(204);
  expect(within(panel).queryByRole('alert')).not.toBeInTheDocument();
});

it('opens one handoff for repeated activation of the same gap row', async () => {
  const navigation = [];
  render(<Library projectId="alpha" projects={projects} onNavigate={(...args) => { navigation.push(args); }}/>);
  const panel = await openGaps(), row = within(panel).getByRole('button', { name: rowLabel() });
  fireEvent.click(row); fireEvent.click(row);
  expect(navigation).toHaveLength(1);
});

it('ignores late reads from an earlier project and aborts their real request', async () => {
  const pending = delayedRequest(); let held;
  service.afterResponse = request => {
    if (!held && request.path.endsWith('/gaps') && request.query === '?project_id=alpha') { held = request; return pending.promise; }
  };
  const view = render(<Library projectId="alpha" projects={projects}/>);
  await waitFor(() => expect(held).toBeTruthy());
  view.rerender(<Library projectId="beta" projects={projects}/>);
  await act(async () => pending.release());
  await openMenu();
  expect(held.signal.aborted).toBe(true);
  expect(screen.queryByRole('menuitem', { name: /待补/ })).not.toBeInTheDocument();
});

it('holds one dismissal while busy and offers a real read retry after safe failure', async () => {
  const pending = delayedRequest(), navigation = [];
  service.beforeRequest = request => request.path.endsWith('/dismiss') ? pending.promise : undefined;
  render(<Library projectId="alpha" projects={projects} onNavigate={(...args) => { navigation.push(args); }}/>);
  const panel = await openGaps(), close = within(panel).getByRole('button', { name: '丢弃 ' + sample.question });
  fireEvent.click(close); fireEvent.click(close);
  expect(dismissals()).toHaveLength(1); expect(close).toBeDisabled();
  expect(within(panel).queryByRole('button', { name: rowLabel() })).not.toBeInTheDocument();
  await control('remove-group', {});
  await act(async () => pending.release());
  expect(await within(panel).findByRole('alert')).toHaveTextContent('操作未完成 · 重试');
  expect(panel).not.toHaveTextContent('gap_not_found');
  expect(dismissals()[0].status).toBe(404);
  const before = service.requests.filter(row => row.path.endsWith('/gaps')).length;
  fireEvent.click(within(panel).getByRole('button', { name: '重试' }));
  await waitFor(() => expect(service.requests.filter(row => row.path.endsWith('/gaps'))).toHaveLength(before + 1));
  expect(navigation).toEqual([]);
});

it('does not reinsert a dismissed gap from an older pending GET', async () => {
  const pending = delayedRequest(); let held;
  render(<Library projectId="alpha" projects={projects}/>);
  await openMenu();
  service.afterResponse = request => {
    if (request.path.endsWith('/gaps')) { held = request; return pending.promise; }
  };
  fireEvent.click(await screen.findByRole('menuitem', { name: '待补 1' }));
  const panel = screen.getByRole('dialog', { name: '待补' });
  await waitFor(() => expect(held).toBeTruthy());
  fireEvent.click(within(panel).getByRole('button', { name: '丢弃 ' + sample.question }));
  await waitFor(() => expect(dismissals()[0]?.status).toBe(204));
  await act(async () => pending.release());
  expect(within(panel).queryByText(sample.question)).not.toBeInTheDocument();
});

it('aborts dismissal on panel close and ignores its late failure', async () => {
  const pending = delayedRequest(); let held;
  service.beforeRequest = request => {
    if (request.path.endsWith('/dismiss')) { held = request; return pending.promise; }
  };
  render(<Library projectId="alpha" projects={projects}/>);
  const panel = await openGaps();
  fireEvent.click(within(panel).getByRole('button', { name: '丢弃 ' + sample.question }));
  fireEvent.click(within(panel).getByRole('button', { name: '关闭' }));
  await act(async () => pending.release());
  expect(held.signal.aborted).toBe(true);
  expect(screen.queryByRole('dialog', { name: '待补' })).not.toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect((await control('state')).dismissals).toEqual([]);
});
