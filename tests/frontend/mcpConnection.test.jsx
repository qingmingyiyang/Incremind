import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import SettingsPage from '@src/features/settings/SettingsPage';
import { settingsApi } from '@src/features/settings/settingsApi';
import { delayedRequest, realSettingsServer } from './integration-settings/realSettingsServer';
import { nativeClipboard, nativeClipboardFixture } from './integration-settings/nativeClipboard';

let service, metadata, clipboardFixture;
const exactText = { normalizer: text => text };
const connectionRequests = () => service.requests.filter(request => request.path.endsWith('/external-agent/connection'));
beforeAll(async () => {
  service = await realSettingsServer();
  clipboardFixture = await nativeClipboardFixture(service.origin);
}, 180000);
beforeEach(async () => {
  await service.reset();
  metadata = await service.read('settings/external-agent/connection?project_id=alpha');
});
afterEach(async () => {
  cleanup(); vi.unstubAllGlobals();
  await service?.settle();
});
afterAll(async () => {
  const results = await Promise.allSettled([clipboardFixture?.close(), service?.close()]);
  const failures = results.filter(result => result.status === 'rejected');
  if (failures.length) throw new AggregateError(failures.map(result => result.reason), 'MCP fixtures did not close normally');
}, 30000);

async function ready(waitGuide = true) {
  await screen.findByRole('switch', { name: 'Claude Code启用' });
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Claude Code启用' })).toBeEnabled());
  if (waitGuide) await screen.findByRole('button', { name: '复制Claude Code命令' });
}
async function page(waitGuide = true) {
  const view = render(<SettingsPage projectId="alpha" initialSection="connect"/>);
  await ready(waitGuide);
  return view;
}
async function open(client) {
  const section = screen.getByRole('article', { name: client + '接入' });
  fireEvent.click(within(section).getByRole('button', { name: '连接说明' }));
  await screen.findByRole('button', { name: '复制' + client + '命令' });
}

it('loads the actual client guide after plugin status and copies the versioned commands', async () => {
  await page();
  const plugins = service.requests.findIndex(request => request.path.endsWith('/external-executor-plugins'));
  const connection = service.requests.findIndex(request => request.path.endsWith('/external-agent/connection'));
  expect(plugins).toBeGreaterThanOrEqual(0);
  expect(connection).toBeGreaterThan(plugins);
  expect(connectionRequests()[0].query).toBe('?project_id=alpha');
  expect(connectionRequests()[0].signal).toBeInstanceOf(AbortSignal);
  expect(screen.getByText(metadata.commands.claude)).toBeVisible();
  expect(await nativeClipboard(clipboardFixture.origin, 'commands')).toMatchObject({
    nativeClipboard: true, scenario: 'commands', nativeWriteAttempts: 3, controlClipboardUnchanged: true, windowsClipboardAccessed: false,
  });
  await open('Codex');
  expect(service.requests.filter(request => request.method !== 'GET')).toEqual([]);
  expect(screen.getByRole('button', { name: '复制快照' })).toBeDisabled();
}, 90000);

it('preserves client settings through the plugin owner and its two CAS revisions', async () => {
  await page();
  const plugins = await service.read('settings/external-executor-plugins');
  const previous = (await service.read('settings')).external_agent;
  fireEvent.click(screen.getByRole('switch', { name: 'Claude Code启用' }));
  await waitFor(() => expect(service.requests.find(request => request.method === 'PUT')?.status).toBe(200));
  expect(service.requests.find(request => request.method === 'PUT').body).toEqual({
    expected_revision: plugins.revision, expected_client_settings_revision: plugins.client_settings_revision,
    plugins: Object.fromEntries(plugins.plugins.map(plugin => [plugin.id, { enabled: plugin.id === 'claude-code' ? false : plugin.enabled }])),
  });
  expect((await service.read('settings')).external_agent).toMatchObject({ ...previous,
    revision: previous.revision + 1, clients: { claude: false, codex: true } });
});

it('shows copy failure in Chinese and allows a retry', async () => {
  expect(await nativeClipboard(clipboardFixture.origin, 'retry')).toMatchObject({
    nativeClipboard: true, scenario: 'retry', nativeWriteAttempts: 2, controlClipboardUnchanged: true, windowsClipboardAccessed: false,
  });
}, 90000);

it('prevents copying pending metadata and retries an actual HTTP transport failure', async () => {
  const read = delayedRequest();
  let held = false;
  service.beforeRequest = async (request, url) => {
    if (!held && request.path.endsWith('/external-agent/connection')) {
      held = true;
      await read.promise;
      url.port = '65534';
    }
  };
  await page(false);
  await waitFor(() => expect(held).toBe(true));
  const guide = screen.getByRole('region', { name: 'Claude Code连接说明' });
  expect(within(guide).queryByRole('button', { name: /复制/ })).not.toBeInTheDocument();
  await act(async () => read.release());
  expect(await within(guide).findByRole('alert')).toHaveTextContent('指引未读取');
  fireEvent.click(within(guide).getByRole('button', { name: '重试连接说明' }));
  await screen.findByRole('button', { name: '复制Claude Code命令' });
  expect(screen.getByText(metadata.commands.claude)).toBeVisible();
  expect(await nativeClipboard(clipboardFixture.origin, 'pending')).toMatchObject({ nativeWriteAttempts: 0, controlClipboardUnchanged: true });
}, 90000);

it('hides desktop paths and commands when a real server requires HTTPS', async () => {
  const remote = await realSettingsServer({ mode: 'server' });
  try {
    const response = await remote.read('settings/external-agent/connection?project_id=alpha');
    expect(response).toMatchObject({ available: false, reason: 'mcp_connection_https_required' });
    expect(response.commands).toBeUndefined();
    await page(false);
    expect(await screen.findByText('远程接入需要 HTTPS · 使用安全地址后刷新')).toBeInTheDocument();
    const guide = screen.getByRole('region', { name: 'Claude Code连接说明' });
    expect(within(guide).queryByRole('button', { name: /复制/ })).not.toBeInTheDocument();
    expect(screen.queryByText(metadata.commands.claude)).not.toBeInTheDocument();
    expect(screen.getByRole('switch', { name: 'Claude Code启用' })).toBeVisible();
  } finally {
    cleanup();
    await remote.close();
  }
}, 180000);

it('aborts old metadata on project change and keeps the new project guide', async () => {
  const read = delayedRequest();
  let held = false;
  service.afterResponse = request => {
    if (!held && request.path.endsWith('/external-agent/connection')) { held = true; return read.promise; }
  };
  const view = await page(false);
  await waitFor(() => expect(held).toBe(true));
  const signal = connectionRequests()[0].signal;
  view.rerender(<SettingsPage projectId="beta" initialSection="connect"/>);
  await ready();
  expect(signal.aborted).toBe(true);
  await act(async () => read.release());
  const current = await service.read('settings/external-agent/connection?project_id=beta');
  expect(screen.queryByText(metadata.instructions, exactText)).not.toBeInTheDocument();
  expect(screen.getByText(current.instructions, exactText)).toBeVisible();
});

it.each(['resolve', 'reject'])('ignores late clipboard %s after project change', async outcome => {
  expect(await nativeClipboard(clipboardFixture.origin, outcome)).toMatchObject({
    nativeClipboard: true, scenario: outcome, nativeWriteAttempts: 1, controlClipboardUnchanged: true, windowsClipboardAccessed: false,
  });
}, 90000);

it('aborts pending metadata on unmount and ignores its result', async () => {
  const read = delayedRequest();
  let held = false;
  service.afterResponse = request => {
    if (!held && request.path.endsWith('/external-agent/connection')) { held = true; return read.promise; }
  };
  const view = await page(false);
  await waitFor(() => expect(held).toBe(true));
  const signal = connectionRequests()[0].signal;
  view.unmount();
  expect(signal.aborted).toBe(true);
  await act(async () => read.release());
  expect(screen.queryByRole('button', { name: /复制/ })).not.toBeInTheDocument();
  expect(await nativeClipboard(clipboardFixture.origin, 'unmount')).toMatchObject({ nativeWriteAttempts: 0, controlClipboardUnchanged: true });
}, 90000);

it('uses the actual desktop transport with the current project and abort signal', async () => {
  vi.stubGlobal('electronAPI', { backendBaseUrl: service.origin });
  const controller = new AbortController();
  const response = await settingsApi.connection('alpha~1', controller.signal);
  expect(response).toMatchObject({ available: true, project_id: 'alpha~1', version: 'mcp-connection@1' });
  expect(connectionRequests()).toHaveLength(1);
  expect(connectionRequests()[0]).toMatchObject({
    url: service.origin + '/api/v2/settings/external-agent/connection?project_id=alpha~1',
    method: 'GET', query: '?project_id=alpha~1', status: 200, signal: controller.signal,
  });
});

it('rejects a real response for a foreign project before displaying or copying its command', async () => {
  let observed;
  service.beforeRequest = (request, url) => {
    if (request.path.endsWith('/external-agent/connection')) url.searchParams.set('project_id', 'beta');
  };
  service.afterResponse = async (request, response) => {
    if (request.path.endsWith('/external-agent/connection')) observed = (await response.clone().json()).project_id;
  };
  await page(false);
  const guide = screen.getByRole('region', { name: 'Claude Code连接说明' });
  expect(await within(guide).findByRole('alert')).toHaveTextContent('指引未读取');
  expect(observed).toBe('beta');
  const foreign = await service.read('settings/external-agent/connection?project_id=beta');
  expect(screen.queryByText(foreign.commands.claude)).not.toBeInTheDocument();
  expect(within(guide).queryByRole('button', { name: /复制/ })).not.toBeInTheDocument();
  expect(service.requests.filter(request => request.method !== 'GET')).toEqual([]);
  expect(await nativeClipboard(clipboardFixture.origin, 'foreign')).toMatchObject({ nativeWriteAttempts: 0, controlClipboardUnchanged: true });
}, 90000);
