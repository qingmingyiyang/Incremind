import { useState } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import SettingsPage, { ModelRows, PrivateSourceRow } from '@src/features/settings/SettingsPage';
import { ReceiptDetail } from '@src/features/settings/ReceiptInspection';
import { settingsApi } from '@src/features/settings/settingsApi';
import { recognitionApi } from '@src/shared/api/recognitionApi';
import { productionCostSamples, realAppServer } from './integration-app/appFixture';
import { delayedRequest } from './integration-settings/realSettingsServer';

let fixture, project, costs;
async function configure(purpose, model, { enabled = true, allowRemote = false } = {}) {
 const current = (await settingsApi.load()).model[purpose];
 await settingsApi.saveModel({ purpose, model, baseUrl: 'https://settings.example.invalid/v1', apiKey: 'configuration-only',
  enabled, allowRemote, expectedRevision: current.revision });
}
async function renderModels() {
 render(<SettingsPage initialSection="model"/>);
 return screen.findByRole('button', { name: '生成', exact: true });
}
function ModelInput({ initialModel }) {
 const [model, setModel] = useState(initialModel), [busy, setBusy] = useState(false), [error, setError] = useState('');
 const reload = async () => setModel((await settingsApi.load()).model);
 return <><ModelRows projectId="default" model={model} api={settingsApi} busy={busy} reload={reload}
  run={async operation => { setBusy(true); setError(''); try { await operation(); await reload(); }
   catch { setError('操作未完成 · 重试'); } finally { setBusy(false); } }}/>{error && <p role="alert">{error}</p>}</>;
}
beforeAll(async () => {
 costs = await productionCostSamples(); fixture = await realAppServer({ dataset: 'library' });
 let value = await settingsApi.load();
 await settingsApi.saveMode({ mode: 'api', localEnabled: false, localBaseUrl: value.model.generation_mode.local_base_url,
  expectedRevision: value.model.generation_mode.revision });
 await configure('generation', 'settings-writer');
 value = await settingsApi.load();
 await settingsApi.saveEmbeddingMode({ mode: 'remote', expectedRevision: value.model.embedding.mode_revision });
 await configure('embedding', 'settings-vector', { enabled: false }); await configure('rerank', 'settings-rank');
 value = await settingsApi.load();
 await settingsApi.saveWebAsrKey({ api_key: 'configuration-only', command_id: 'cmd-' + crypto.randomUUID(),
  expected_settings_revision: value.model.asr.settings_revision, expected_generation: value.model.asr.secret_generation });
 await settingsApi.enableAsr();
 project = (await settingsApi.projects()).items.find(row => row.id === fixture.samples.private_project_id);
 value = await settingsApi.load(); await settingsApi.savePrivacy([project.id], value.privacy.revision);
 const source = await recognitionApi.loadSourcePolicy({ projectId: 'default', sourceType: 'experience',
  sourceId: fixture.samples.experience_id, revision: fixture.samples.experience_revision });
 const root = source.nodes.find(row => row.type === 'experience' && row.id === fixture.samples.experience_id);
 await recognitionApi.saveSourcePolicy({ projectId: 'default', sourceType: 'experience', sourceId: fixture.samples.experience_id,
  expectedSourceRevision: root.source_revision, expectedPolicyRevision: root.policy_revision, allowedPurposes: [] });
 fixture.requests.length = 0;
}, 180000);
afterEach(async () => { cleanup(); await fixture?.settle(); if (fixture) fixture.requests.length = 0; });
afterAll(async () => { await fixture?.close(); }, 30000);

it('orders model labels, values, status and egress and reports expansion', async () => {
 const trigger = await renderModels(), row = trigger.closest('.ui-row');
 expect(trigger).toHaveAttribute('aria-expanded', 'false');
 const value = within(row).getByText('API · 配置已保存 · openai · settings-writer');
 const status = row.querySelector('.ui-status-done'), toggle = within(row).getByRole('switch', { name: '生成外发' });
 expect(trigger).toContainElement(value); expect(status.closest('.settings-model-summary')).toContainElement(value);
 expect(within(row).getByRole('status')).toHaveAccessibleName('API · 配置已保存 · openai · settings-writer');
 expect(status.compareDocumentPosition(toggle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 fireEvent.click(trigger); expect(trigger).toHaveAttribute('aria-expanded', 'true');
 fireEvent.click(trigger); expect(trigger).toHaveAttribute('aria-expanded', 'false');
 fireEvent.click(screen.getByRole('button', { name: '隐私', exact: true }));
 const sources = screen.getByRole('button', { name: '私密资料' }); expect(sources).toHaveAttribute('aria-expanded', 'false');
 fireEvent.click(sources); await waitFor(() => expect(sources).toHaveAttribute('aria-expanded', 'true'));
 fireEvent.click(screen.getByRole('button', { name: '项目', exact: true }));
 const item = screen.getByRole('button', { name: project.name, exact: true });
 expect(item).toHaveAttribute('aria-expanded', 'false'); fireEvent.click(item); expect(item).toHaveAttribute('aria-expanded', 'true');
});
it('keeps every model key input empty and submits each purpose revision', async () => {
 const value = await settingsApi.load(), trigger = await renderModels(); fireEvent.click(trigger);
 expect(screen.getByLabelText('生成密钥')).toHaveValue(''); expect(screen.getByLabelText('生成密钥')).toHaveAttribute('placeholder', '已设置');
 for (const [purpose, label] of [['generation', '生成'], ['embedding', '向量'], ['rerank', '重排']]) {
  fixture.requests.length = 0; fireEvent.click(screen.getByRole('switch', { name: label + '外发' }));
  await waitFor(() => expect(fixture.requests.find(row => row.path === '/api/v2/settings/model' && row.method === 'PUT')?.status).toBe(200));
  const write = fixture.requests.find(row => row.path === '/api/v2/settings/model' && row.method === 'PUT');
  expect(write.body.purpose).toBe(purpose); expect(write.body.expected_revision).toBe(value.model[purpose].revision);
  expect(write.body.api_key).toBe(''); expect(write.body.allow_remote).toBe(true);
  await waitFor(() => expect(screen.getByRole('switch', { name: label + '外发' })).toHaveAttribute('aria-checked', 'true'));
  if (purpose !== 'generation') fireEvent.click(screen.getByRole('button', { name: label, exact: true }));
  expect(screen.getByLabelText(label + '密钥')).toHaveValue('');
  expect(screen.getByLabelText(label + '密钥')).toHaveAttribute('placeholder', '已设置');
 }
});
it('revokes transcription consent when switching it off', async () => {
 await renderModels(); const toggle = screen.getByRole('switch', { name: '转写外发' });
 expect(toggle).toHaveAttribute('aria-checked', 'true'); fireEvent.click(toggle);
 await waitFor(() => expect(screen.getByRole('switch', { name: '转写外发' })).toHaveAttribute('aria-checked', 'false'));
 expect((await settingsApi.load()).model.asr.egress_manifest.consented).toBe(false);
 expect(fixture.requests.filter(row => row.method === 'DELETE' && row.path.endsWith('/egress-consent'))).toHaveLength(1);
});
it('disables egress in local mode and displays qualified assets awaiting loading', async () => {
 const model = structuredClone((await settingsApi.load()).model);
 model.generation_mode = { ...model.generation_mode, mode: 'local', local_enabled: true,
  local_readiness: { status: 'available', assets_ready: true, eligible: true, missing_files: [], invalid_files: [], missing_dependencies: [] } };
 render(<ModelInput initialModel={model}/>);
 expect(screen.getByRole('switch', { name: '生成外发' })).toBeDisabled();
 fireEvent.click(screen.getByRole('button', { name: '生成', exact: true }));
 expect(screen.getByText('待加载', { exact: true })).toBeInTheDocument();
 expect(screen.queryByLabelText('生成密钥')).not.toBeInTheDocument();
});
it('cancels only direct private sources and refreshes the list', async () => {
 const rows = await settingsApi.privateSources();
 const direct = rows.find(row => row.source_id === fixture.samples.experience_id);
 const inherited = rows.find(row => row.source_id === fixture.samples.inherited_experience_id);
 expect(direct.inherited).toBe(false); expect(inherited.inherited).toBe(true);
 render(<SettingsPage initialSection="privacy"/>);
 fireEvent.click(await screen.findByRole('button', { name: '私密资料' }));
 const inheritedTitles = await screen.findAllByText(inherited.title, { exact: true });
 for (const title of inheritedTitles) {
  const inheritedRow = title.closest('.ui-row');
  expect(within(inheritedRow).queryByRole('button', { name: /^取消私密/ })).not.toBeInTheDocument();
  expect(inheritedRow).toHaveTextContent(project.name);
 }
 const cancel = screen.getByRole('button', { name: '取消私密 · ' + direct.title, exact: true });
 await waitFor(() => expect(cancel).toBeEnabled());
 fireEvent.click(cancel);
 await waitFor(() => expect(screen.queryByText(direct.title, { exact: true })).not.toBeInTheDocument());
 const write = fixture.requests.find(row => row.method === 'PUT' && row.path.endsWith('/' + direct.source_id));
 expect(write.body.expected_source_revision).toBe(direct.source_revision); expect(write.body.expected_policy_revision).toBe(direct.policy_revision);
});
it('renders missing egress metadata as unknown and preserves real usage', async () => {
 const current = (await settingsApi.load()).external_agent;
 await settingsApi.saveExternalAgent({ allow_remote: true, include_profile: false, daily_limit: 200,
  clients: { ...current.clients, codex: true }, expected_revision: current.revision });
 await settingsApi.snapshot({ client: 'codex', project_id: 'default', budget: 1200 });
 fixture.requests.length = 0; const view = render(<SettingsPage initialSection="privacy"/>);
 const records = await screen.findByRole('region', { name: '外发记录', exact: true });
 fireEvent.click(await within(records).findByRole('button', { name: /^外部 agent/ }));
 expect(await within(records).findByText('输入 / 输出', { exact: true })).toBeInTheDocument();
 expect(within(records).getByText('输入 / 输出').closest('.ui-row')).toHaveTextContent('—');
 expect(fixture.requests.some(row => row.path === '/api/v2/settings/usage-month')).toBe(true);
 expect(fixture.requests.some(row => row.path === '/api/v2/settings/egress-receipts')).toBe(false);
 view.unmount(); render(<ReceiptDetail value={costs.known} timezone="Asia/Shanghai"/>);
 expect(screen.getByText('输入 / 输出').closest('.ui-row')).toHaveTextContent('90 / 20');
});
it('opens the requested project and hides inbox constraints and persona fields', async () => {
 render(<SettingsPage initialSection="project" expandProject="inbox"/>);
 const inbox = await screen.findByRole('region', { name: '收件箱设置' });
 expect(within(inbox).queryByLabelText('新约束')).not.toBeInTheDocument();
 fireEvent.click(screen.getByRole('button', { name: '我', exact: true }));
 const persona = await screen.findByRole('region', { name: '我设置' });
 expect(within(persona).queryByLabelText('名称')).not.toBeInTheDocument();
 expect(within(persona).queryByRole('switch', { name: '私密' })).not.toBeInTheDocument();
});
it('retains a failed key draft in memory and clears it after confirmed save', async () => {
 fireEvent.click(await renderModels());
 fireEvent.change(screen.getByLabelText('生成密钥'), { target: { value: 'configuration-retry-draft' } });
 fireEvent.change(screen.getByLabelText('生成模型'), { target: { value: 'x'.repeat(2049) } });
 fireEvent.click(screen.getByRole('button', { name: '保存', exact: true }));
 expect(await screen.findByRole('alert')).toHaveTextContent('操作未完成 · 重试');
 await waitFor(() => expect(screen.getByRole('button', { name: '保存', exact: true })).toBeEnabled());
 expect(screen.getByLabelText('生成密钥')).toHaveValue('configuration-retry-draft');
 expect(document.body).not.toHaveTextContent('configuration-retry-draft');
 fireEvent.change(screen.getByLabelText('生成模型'), { target: { value: 'settings-writer-retried' } });
 fireEvent.click(screen.getByRole('button', { name: '保存', exact: true }));
 await screen.findByRole('button', { name: '✓ 已保存', exact: true });
 expect(screen.getByLabelText('生成密钥')).toHaveValue('');
 expect((await settingsApi.load()).model.generation.model).toBe('settings-writer-retried');
});
it('writes the privacy revision and the project revision to separate endpoints', async () => {
 const value = await settingsApi.load(); render(<SettingsPage initialSection="privacy"/>);
 fireEvent.click(await screen.findByRole('button', { name: '取消私密 · ' + project.name, exact: true }));
 await waitFor(() => expect(fixture.requests.find(row => row.path === '/api/v2/settings/privacy' && row.method === 'PATCH')?.status).toBe(200));
 const privacyWrite = fixture.requests.find(row => row.path === '/api/v2/settings/privacy' && row.method === 'PATCH');
 expect(privacyWrite.body).toEqual({ private_projects: [], expected_revision: value.privacy.revision });
 fireEvent.click(screen.getByRole('button', { name: '项目', exact: true }));
 const current = (await settingsApi.projects()).items.find(row => row.id === project.id);
 fireEvent.click(await screen.findByRole('button', { name: project.name, exact: true }));
 fireEvent.click(screen.getByRole('switch', { name: '私密' }));
 await waitFor(() => expect(fixture.requests.find(row => row.path === '/api/v2/projects/' + project.id && row.method === 'PATCH')?.status).toBe(200));
 const projectWrite = fixture.requests.find(row => row.path === '/api/v2/projects/' + project.id && row.method === 'PATCH');
 expect(projectWrite.body).toEqual({ private: true, expected_revision: current.revision });
});
it('waits for the API profile before mounting editable generation fields', async () => {
 const model = structuredClone((await settingsApi.load()).model), expectedModel = model.generation.model;
 model.generation_mode.mode = 'subscription';
 const delay = delayedRequest(); fixture.beforeRequest = async entry => {
  if (entry.path === '/api/v2/settings/generation-mode' && entry.method === 'PUT') await delay.promise;
 };
 render(<ModelInput initialModel={model}/>); fireEvent.click(screen.getByRole('button', { name: '生成', exact: true }));
 fireEvent.click(screen.getByRole('button', { name: 'API', exact: true }));
 expect(screen.queryByLabelText('生成地址')).not.toBeInTheDocument();
 await act(async () => { delay.release(); await fixture.settle(); });
 expect(await screen.findByLabelText('生成地址')).toHaveValue('https://settings.example.invalid/v1');
 expect(screen.getByLabelText('生成模型')).toHaveValue(expectedModel);
});
it('enables a newly configured retrieval purpose when authorizing its use', async () => {
 await configure('embedding', 'settings-vector', { enabled: false });
 const value = await settingsApi.load(); await renderModels(); fixture.requests.length = 0;
 fireEvent.click(screen.getByRole('switch', { name: '向量外发' }));
 await waitFor(() => expect(fixture.requests.find(row => row.path === '/api/v2/settings/model' && row.method === 'PUT')?.status).toBe(200));
 const write = fixture.requests.find(row => row.path === '/api/v2/settings/model' && row.method === 'PUT');
 expect(write.body).toMatchObject({ purpose: 'embedding', enabled: true, allow_remote: true, expected_revision: value.model.embedding.revision });
 expect((await settingsApi.load()).model.embedding.enabled).toBe(true);
});
it('shows fixed ASR values without legacy edit controls or a generic test action', async () => {
 const value = await settingsApi.load(); await renderModels();
 fireEvent.click(screen.getByRole('button', { name: '转写', exact: true }));
 expect(screen.queryByRole('textbox', { name: '转写地址' })).not.toBeInTheDocument();
 expect(screen.queryByRole('textbox', { name: '转写模型' })).not.toBeInTheDocument();
 expect(screen.getByText(value.model.asr.endpoint, { exact: true })).toBeInTheDocument();
 expect(screen.queryByRole('button', { name: '测试', exact: true })).not.toBeInTheDocument();
 expect(screen.getByLabelText('转写密钥')).toHaveValue('');
 expect(screen.getByRole('button', { name: '测试转写', exact: true })).toBeInTheDocument();
});
it.each([{ source_revision: undefined }, { policy_revision: undefined }])('hides cancel when either private source revision is unavailable: %j', missing => {
 const row = { source_id: 'revision-component-input', title: '修订待核对', type: 'experience', project_id: 'default',
  policy_revision: 2, source_revision: 8, inherited: false, ...missing };
 render(<PrivateSourceRow row={row} projectName="默认" busy={false} onCancel={settingsApi.cancelPrivate}/>);
 expect(screen.getByText('修订待核对')).toBeInTheDocument();
 expect(screen.queryByRole('button', { name: /^取消私密/ })).not.toBeInTheDocument();
});
