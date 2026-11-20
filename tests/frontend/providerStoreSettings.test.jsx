import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from 'vitest';
import SettingsPage from '@src/features/settings/SettingsPage';
import { settingsApi } from '@src/features/settings/settingsApi';
import { providerStoreApi } from '@src/features/settings/providerStoreApi';
import { ProviderStoreField } from '@src/features/settings/ProviderStoreField';
import { forgetDeviceCredential, readUserSpace, saveDeviceCredential, selectUserSpace } from '@src/shared/api/deviceTransport';
import { realAppServer } from './integration-app/appFixture';
import { delayedRequest } from './integration-settings/realSettingsServer';

let fixture, credential, oldUser, newUser;
const providerReads = () => fixture.requests.filter(row => row.path === '/api/v2/settings/provider-store' && row.method === 'GET');
const providerWrites = () => fixture.requests.filter(row => row.path === '/api/v2/settings/provider-store' && row.method === 'PUT');

async function configure(baseUrl = 'https://api.openai.com/v1') {
 const value = await settingsApi.load();
 await settingsApi.saveMode({ mode: 'api', localEnabled: false,
  localBaseUrl: value.model.generation_mode.local_base_url, expectedRevision: value.model.generation_mode.revision });
 const fresh = await settingsApi.load();
 await settingsApi.saveModel({ purpose: 'generation', baseUrl, model: 'configuration-only',
  apiKey: 'configuration-only', enabled: true, allowRemote: false, expectedRevision: fresh.model.generation.revision });
}
async function openModels() {
 render(<SettingsPage initialSection="model"/>);
 fireEvent.click(await screen.findByRole('button', { name: '生成', exact: true }));
 return screen.getByRole('button', { name: '生成', exact: true }).closest('.settings-item');
}
beforeAll(async () => {
 fixture = await realAppServer({ mode: 'server' });
 const pairing = await fixture.write('devices/pair', {}, 'POST');
 const code = new URLSearchParams(new URL(pairing.url).hash.slice(1)).get('code');
 credential = await fixture.write('devices/exchange', { code, name: '全局设置样例设备' }, 'POST');
 saveDeviceCredential(credential);
 oldUser = await fixture.write('server/users', { name: '设置旧空间样例' }, 'POST');
 newUser = await fixture.write('server/users', { name: '设置新空间样例' }, 'POST');
 selectUserSpace(newUser); await configure();
 await providerStoreApi.save(true, await providerStoreApi.load());
 selectUserSpace(oldUser); await configure();
 selectUserSpace(null); forgetDeviceCredential();
}, 180000);
beforeEach(async () => {
 forgetDeviceCredential(); saveDeviceCredential(credential); await configure();
 const choice = await providerStoreApi.load(); await providerStoreApi.save(false, choice);
 fixture.requests.length = 0;
});
afterEach(async () => { cleanup(); await fixture?.settle(); forgetDeviceCredential(); });
afterAll(async () => { await fixture?.close(); credential = undefined; }, 30000);

it('loads the actual optional capability and shows its default off choice', async () => {
 const row = await openModels();
 const toggle = await within(row).findByRole('switch', { name: '服务商暂存' });
 expect(toggle).toHaveAttribute('aria-checked', 'false');
 expect(toggle).toHaveAttribute('title', expect.stringContaining('请求与回答'));
 expect(providerReads()).toHaveLength(1); expect(providerReads()[0].status).toBe(200);
});
it('saves the enabled choice with all three original CAS revisions', async () => {
 const choice = await providerStoreApi.load(); fixture.requests.length = 0;
 const row = await openModels();
 fireEvent.click(await within(row).findByRole('switch', { name: '服务商暂存' }));
 await waitFor(() => expect(within(row).getByRole('switch', { name: '服务商暂存' })).toHaveAttribute('aria-checked', 'true'));
 expect(providerWrites()).toHaveLength(1);
 expect(providerWrites()[0].body).toEqual({ enabled: true, expected_revision: choice.revision,
  expected_generation_revision: choice.generation_revision, expected_mode_revision: choice.mode_revision });
 expect((await providerStoreApi.load()).enabled).toBe(true);
});
it('keeps a rejected update off and presents the established refresh action', async () => {
 const row = await openModels(), toggle = await within(row).findByRole('switch', { name: '服务商暂存' });
 const choice = await providerStoreApi.load(); await providerStoreApi.save(false, choice); fixture.requests.length = 0;
 fireEvent.click(toggle);
 const alert = await within(row).findByRole('alert');
 expect(alert).toHaveTextContent('设置已变化 · 刷新'); expect(toggle).toHaveAttribute('aria-checked', 'false');
 expect(providerWrites()).toHaveLength(1); expect(providerWrites()[0].status).toBe(409);
 fireEvent.click(within(alert).getByRole('button', { name: '刷新' }));
 await waitFor(() => expect(within(row).queryByRole('alert')).not.toBeInTheDocument());
 expect((await providerStoreApi.load()).enabled).toBe(false);
});
it('checks capability availability and hides the switch when unsupported', async () => {
 await configure('https://api.deepseek.com'); fixture.requests.length = 0;
 const row = await openModels();
 await waitFor(() => expect(providerReads()[0]?.status).toBe(200));
 expect((await providerStoreApi.load()).available).toBe(false);
 expect(within(row).queryByRole('switch', { name: '服务商暂存' })).not.toBeInTheDocument();
});
it('does not offer provider storage for the subscription mode', async () => {
 const value = await settingsApi.load();
 fixture.requests.length = 0;
 render(<ProviderStoreField projectId="default" mode="subscription"
  generationRevision={value.model.generation.revision} modeRevision={value.model.generation_mode.revision}/>);
 await act(async () => {});
 expect(screen.queryByRole('switch', { name: '服务商暂存' })).not.toBeInTheDocument();
 expect(providerReads()).toHaveLength(0);
});
it('rejects a late response from the prior user space while retaining the new user choice', async () => {
 selectUserSpace(oldUser);
 const value = await settingsApi.load();
 const delay = delayedRequest(), owners = []; fixture.requests.length = 0;
 fixture.beforeRequest = async entry => {
  if (entry.path !== '/api/v2/settings/provider-store' || entry.method !== 'GET') return;
  const owner = readUserSpace()?.user_id; owners.push(owner);
  if (owner === oldUser.user_id) await delay.promise;
 };
 const { container: row } = render(<ProviderStoreField projectId="default" mode="api"
  generationRevision={value.model.generation.revision} modeRevision={value.model.generation_mode.revision}/>);
 await waitFor(() => expect(owners).toEqual([oldUser.user_id]));
 await act(async () => { selectUserSpace(newUser); });
 await waitFor(() => expect(within(row).getByRole('switch', { name: '服务商暂存' })).toHaveAttribute('aria-checked', 'true'));
 await act(async () => { delay.release(); await fixture.settle(); });
 expect(within(row).getByRole('switch', { name: '服务商暂存' })).toHaveAttribute('aria-checked', 'true');
 expect(within(row).queryByRole('alert')).not.toBeInTheDocument();
 expect(owners).toEqual([oldUser.user_id, newUser.user_id]);
});
