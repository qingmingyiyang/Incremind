import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import SettingsPage from '@src/features/settings/SettingsPage';
import { realSettingsServer, delayedRequest } from './integration-settings/realSettingsServer';

let service, value;
const fields = row => Object.fromEntries(Object.entries(row).filter(([key]) => key !== 'revision'));
const writes = path => service.requests.filter(request => request.path.endsWith(path) && request.method !== 'GET');
beforeAll(async () => { service = await realSettingsServer(); }, 180000);
beforeEach(async () => { value = await service.reset(); });
afterEach(async () => { cleanup(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); await service?.settle(); });
afterAll(async () => { await service?.close(); });

async function ready() {
  await screen.findByRole('switch', { name: '外部 agent外发' });
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Claude Code启用' })).toBeEnabled());
}
async function page(projectId = 'alpha') {
  const view = render(<SettingsPage key={projectId} projectId={projectId} initialSection="connect"/>);
  await ready();
  return view;
}
async function saved(path) {
  await waitFor(() => expect(writes(path).at(-1)?.status).toBe(200));
  await waitFor(() => expect(screen.getByRole('switch', { name: '外部 agent外发' })).toBeEnabled());
}
async function replaceProject(view) {
  view.rerender(<SettingsPage key="beta" projectId="beta" initialSection="connect"/>);
  await ready();
}

it('describes possible external retention without adding visible copy or changing the saved settings', async () => {
  await page();
  const section = screen.getByRole('region', { name: '外部 agent', exact: true });
  const explanation = '外部 agent 可能保留交出的内容';
  const descriptionId = section.getAttribute('aria-describedby');
  const description = document.getElementById(descriptionId);
  expect(section).toHaveAccessibleDescription(explanation);
  expect(description).toHaveTextContent(explanation);
  expect(description).toHaveAttribute('hidden');
  expect(description).not.toBeVisible();
  expect(writes('/external-agent')).toEqual([]);
  fireEvent.click(screen.getByRole('switch', { name: '外部 agent外发' }));
  await saved('/external-agent');
  expect(writes('/external-agent').map(request => request.body)).toEqual([
    { ...fields(value.external_agent), allow_remote: true, expected_revision: value.external_agent.revision },
  ]);
  expect(screen.getByRole('switch', { name: '外部 agent外发' })).toHaveAttribute('aria-checked', 'true');
  expect(section).toHaveAccessibleDescription(explanation);
  expect(section).toHaveAttribute('aria-describedby', descriptionId);
  expect(description).not.toBeVisible();
});

it('renders independent preferences in the connection group and reads actual client status', async () => {
  await page();
  expect(screen.getByRole('button', { name: '接入选项' })).toHaveAttribute('aria-expanded', 'true');
  expect(screen.getByRole('switch', { name: '外部 agent外发' })).toHaveAttribute('aria-checked', 'false');
  expect(screen.getByRole('switch', { name: '带上画像' })).toHaveAttribute('aria-checked', 'true');
  expect(screen.getByRole('spinbutton', { name: '每日上限' })).toHaveValue(200);
  const status = await service.read('settings/external-executor-plugins');
  for (const client of ['Claude Code', 'Codex']) {
    const plugin = status.plugins.find(row => row.display_name === client);
    expect(screen.getByRole('switch', { name: client + '启用' })).toHaveAttribute('aria-checked', String(plugin.enabled));
    const clientRow = screen.getByRole('article', { name: client + '接入' });
    expect(clientRow).toBeInTheDocument();
    expect(within(clientRow).queryByText(/已安装|未安装|已登录/)).not.toBeInTheDocument();
  }
  expect(writes('/external-agent')).toEqual([]);
});

it.each([
  ['外发', '外部 agent外发', { allow_remote: true }],
  ['画像', '带上画像', { include_profile: false }],
  ['Claude Code', 'Claude Code启用', { clients: { claude: false, codex: true } }],
  ['Codex', 'Codex启用', { clients: { claude: true, codex: false } }],
])('saves %s through its owner with the complete CAS payload', async (client, label, changes) => {
  await page();
  const plugins = await service.read('settings/external-executor-plugins');
  fireEvent.click(screen.getByRole('switch', { name: label }));
  const endpoint = changes.clients ? '/external-executor-plugins' : '/external-agent';
  await saved(endpoint);
  const expected = changes.clients ? {
    expected_revision: plugins.revision, expected_client_settings_revision: plugins.client_settings_revision,
    plugins: Object.fromEntries(plugins.plugins.map(plugin => [plugin.id, { enabled: plugin.display_name === client ? false : plugin.enabled }])),
  } : { ...fields(value.external_agent), ...changes, expected_revision: value.external_agent.revision };
  expect(writes(endpoint).map(request => request.body)).toEqual([expected]);
  const current = await service.read('settings');
  expect(current.model.generation.revision).toBe(value.model.generation.revision);
  expect(current.privacy.revision).toBe(value.privacy.revision);
  expect(current.external_agent).toMatchObject({ ...fields(value.external_agent), ...changes });
  expect(screen.getByRole('switch', { name: label })).toHaveAttribute('aria-checked', String(label === '外部 agent外发'));
});

it('saves a numeric daily limit while preserving both clients and authorization', async () => {
  await page();
  fireEvent.change(screen.getByRole('spinbutton', { name: '每日上限' }), { target: { value: '321' } });
  fireEvent.click(screen.getByRole('button', { name: '保存', exact: true }));
  await saved('/external-agent');
  expect(writes('/external-agent').map(request => request.body)).toEqual([
    { ...fields(value.external_agent), daily_limit: 321, expected_revision: value.external_agent.revision },
  ]);
  expect(screen.getByRole('spinbutton', { name: '每日上限' })).toHaveValue(321);
});

it('disables invalid daily limits without sending a replacement', async () => {
  await page();
  for (const invalid of ['', '0', '-1', '1.5']) {
    fireEvent.change(screen.getByRole('spinbutton', { name: '每日上限' }), { target: { value: invalid } });
    expect(screen.getByRole('button', { name: '保存', exact: true })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: '保存', exact: true }));
  }
  expect(writes('/external-agent')).toEqual([]);
});

it('shares the busy lock across controls until the real request resolves', async () => {
  const pending = delayedRequest();
  service.beforeRequest = request => request.path.endsWith('/external-agent') && request.method === 'PATCH' ? pending.promise : undefined;
  await page();
  fireEvent.click(screen.getByRole('switch', { name: '带上画像' }));
  for (const label of ['外部 agent外发', '带上画像', 'Claude Code启用', 'Codex启用']) expect(screen.getByRole('switch', { name: label })).toBeDisabled();
  expect(screen.getByRole('spinbutton', { name: '每日上限' })).toBeDisabled();
  fireEvent.click(screen.getByRole('switch', { name: 'Codex启用' }));
  await waitFor(() => expect(writes('/external-agent')).toHaveLength(1));
  fireEvent.click(screen.getByRole('button', { name: '模型', exact: true }));
  expect(screen.getByRole('switch', { name: '生成外发' })).toBeDisabled();
  await act(async () => pending.release());
  await waitFor(() => expect(writes('/external-agent')[0].status).toBe(200));
  await waitFor(() => expect(screen.getByRole('switch', { name: '生成外发' })).toBeEnabled());
  fireEvent.click(screen.getByRole('button', { name: '连接', exact: true }));
  await ready();
  expect(screen.getByRole('switch', { name: '带上画像' })).toHaveAttribute('aria-checked', 'false');
});

it('reloads actual preferences after a 409 before the next write', async () => {
  await page();
  const changed = await service.write('settings/external-agent', { ...fields(value.external_agent), daily_limit: 432,
    clients: { claude: false, codex: true }, expected_revision: value.external_agent.revision });
  fireEvent.click(screen.getByRole('switch', { name: '带上画像' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('设置已变化 · 刷新');
  await waitFor(() => expect(screen.getByRole('spinbutton', { name: '每日上限' })).toHaveValue(432));
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Codex启用' })).toBeEnabled());
  expect(screen.getByRole('switch', { name: 'Claude Code启用' })).toHaveAttribute('aria-checked', 'false');
  fireEvent.click(screen.getByRole('switch', { name: 'Codex启用' }));
  await saved('/external-executor-plugins');
  expect(writes('/external-executor-plugins')[0].body.expected_client_settings_revision).toBe(changed.revision);
  expect((await service.read('settings')).external_agent).toMatchObject({ daily_limit: 432, clients: { claude: false, codex: false } });
});

it('ignores a late settings read after the routed project is replaced', async () => {
  const pending = delayedRequest();
  let held = false;
  service.afterResponse = request => {
    if (!held && request.path === '/api/v2/settings') { held = true; return pending.promise; }
  };
  const view = render(<SettingsPage key="alpha" projectId="alpha" initialSection="connect"/>);
  await waitFor(() => expect(held).toBe(true));
  await service.write('settings/external-agent', { ...fields(value.external_agent), daily_limit: 987, expected_revision: value.external_agent.revision });
  await replaceProject(view);
  expect(screen.getByRole('spinbutton', { name: '每日上限' })).toHaveValue(987);
  await act(async () => pending.release());
  expect(screen.getByRole('spinbutton', { name: '每日上限' })).toHaveValue(987);
  expect(writes('/external-agent')).toEqual([]);
});

it('does not refresh or report a late failed write into the next project', async () => {
  const pending = delayedRequest();
  service.beforeRequest = request => request.path.endsWith('/external-agent') && request.method === 'PATCH' ? pending.promise : undefined;
  const view = await page();
  fireEvent.click(screen.getByRole('switch', { name: '带上画像' }));
  await waitFor(() => expect(writes('/external-agent')).toHaveLength(1));
  await service.write('settings/external-agent', { ...fields(value.external_agent), daily_limit: 987, expected_revision: value.external_agent.revision });
  await replaceProject(view);
  const reads = service.requests.filter(request => request.path === '/api/v2/settings').length;
  await act(async () => pending.release());
  await waitFor(() => expect(writes('/external-agent')[0].status).toBe(409));
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(screen.getByRole('spinbutton', { name: '每日上限' })).toHaveValue(987);
  expect(screen.getByRole('switch', { name: '带上画像' })).toBeEnabled();
  expect(service.requests.filter(request => request.path === '/api/v2/settings')).toHaveLength(reads);
});

it('opens client-specific proxy addresses with two default-off recording switches', async () => {
  await page();
  const trigger = screen.getByRole('button', { name: /代理接入/ });
  const section = trigger.closest('section');
  expect(trigger).toHaveAttribute('aria-expanded', 'true');
  for (const client of ['Claude Code', 'Codex']) expect(within(section).getByRole('switch', { name: client + '记录对话' })).toHaveAttribute('aria-checked', 'false');
  await screen.findByRole('button', { name: '复制Claude Code代理地址' });
  expect(section).toHaveTextContent(service.origin + '/api/v2/external-agent/proxy/claude');
  expect(section).toHaveTextContent(service.origin + '/api/v2/external-agent/proxy/codex/v1');
  expect(writes('/external-proxy')).toEqual([]);
});

it.each([
  ['production', false, 'https://memory.example.test:8443'],
  ['development', true, 'http://localhost:4173'],
  ['electron', true, 'null'],
])('uses the actual connection response for proxy addresses in %s', async (_, dev, origin) => {
  vi.stubEnv('DEV', dev);
  vi.stubGlobal('location', { origin, href: origin === 'null' ? 'file:///app/index.html' : origin + '/' });
  await page();
  await screen.findByRole('button', { name: '复制Claude Code代理地址' });
  expect(screen.getByText(service.origin + '/api/v2/external-agent/proxy/claude').parentElement).toHaveClass('external-agent-proxy-base');
  expect(writes('/external-proxy')).toEqual([]);
  expect(writes('/external-agent')).toEqual([]);
});

it.each(['Claude Code', 'Codex'])('saves %s recording with its separate revision and authorization', async client => {
  await page();
  fireEvent.click(screen.getByRole('switch', { name: client + '记录对话' }));
  await saved('/external-proxy');
  expect(writes('/external-proxy').map(request => request.body)).toEqual([{ expected_revision: value.external_proxy.revision,
    record_conversations: { claude: client === 'Claude Code', codex: client === 'Codex' } }]);
  expect(writes('/external-agent')).toEqual([]);
  expect((await service.read('settings')).external_agent).toEqual(value.external_agent);
  expect(screen.getByRole('switch', { name: client + '记录对话' })).toHaveAttribute('aria-checked', 'true');
});

it('reloads recording CAS conflicts and uses the current proxy revision', async () => {
  await page();
  const changed = await service.write('settings/external-proxy', { record_conversations: { claude: true, codex: false }, expected_revision: value.external_proxy.revision });
  fireEvent.click(screen.getByRole('switch', { name: 'Codex记录对话' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('设置已变化 · 刷新');
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Claude Code记录对话' })).toHaveAttribute('aria-checked', 'true'));
  fireEvent.click(screen.getByRole('switch', { name: 'Codex记录对话' }));
  await saved('/external-proxy');
  expect(writes('/external-proxy')[1].body).toEqual({ expected_revision: changed.revision, record_conversations: { claude: true, codex: true } });
});

it('shares the busy lock and rejects a late proxy error after project replacement', async () => {
  const pending = delayedRequest();
  service.beforeRequest = request => request.path.endsWith('/external-proxy') && request.method === 'PATCH' ? pending.promise : undefined;
  const view = await page();
  fireEvent.click(screen.getByRole('switch', { name: 'Codex记录对话' }));
  expect(screen.getByRole('switch', { name: 'Claude Code记录对话' })).toBeDisabled();
  expect(screen.getByRole('switch', { name: '外部 agent外发' })).toBeDisabled();
  await service.write('settings/external-proxy', { record_conversations: { claude: true, codex: false }, expected_revision: value.external_proxy.revision });
  await replaceProject(view);
  await act(async () => pending.release());
  await waitFor(() => expect(writes('/external-proxy')[0].status).toBe(409));
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(screen.getByRole('switch', { name: 'Claude Code记录对话' })).toHaveAttribute('aria-checked', 'true');
  expect(screen.getByRole('switch', { name: 'Codex记录对话' })).toBeEnabled();
});
