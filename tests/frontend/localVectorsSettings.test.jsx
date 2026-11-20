import { useCallback, useState } from 'react';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import SettingsPage, { EmbeddingRow, useEmbeddingRefresh } from '@src/features/settings/SettingsPage';
import { settingsApi } from '@src/features/settings/settingsApi';
import { realAppServer } from './integration-app/appFixture';

let fixture, initial;
beforeAll(async () => { fixture = await realAppServer(); initial = (await settingsApi.load()).model.embedding; }, 180000);
afterEach(async () => { cleanup(); await fixture?.settle(); if (fixture) fixture.requests.length = 0; });
afterAll(async () => { await fixture?.close(); }, 30000);
const vectorRow = () => screen.getByRole('button', { name: '向量', exact: true }).closest('.settings-item');
const componentRow = local => ({ ...initial, mode: 'local', local: { ...initial.local, ...local } });
const installRequests = () => fixture.requests.filter(row => row.path === '/api/v2/settings/embedding/install' && row.method === 'POST');
async function openActualModels() {
 render(<SettingsPage initialSection="model"/>);
 fireEvent.click(await screen.findByRole('button', { name: '向量', exact: true }));
 return within(vectorRow());
}
function FocusedVector({ row }) {
 const [open, setOpen] = useState(false), [error, setError] = useState('');
 return <><EmbeddingRow row={row} open={open} onOpen={() => setOpen(value => !value)}
  api={settingsApi} busy={false} run={async operation => {
   try { await operation(); } catch (reason) { setError(reason.message); }
  }}/>{error && <p role="alert">{error}</p>}</>;
}
function RefreshCounter({ embedding, events }) {
 const [count, setCount] = useState(0);
 const receive = useCallback(update => { events.push(Date.now()); setCount(update); }, [events]);
 useEmbeddingRefresh(embedding, receive);
 return <output aria-label="实际刷新次数">{count}</output>;
}
const elapsed = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

it('shows actual download size and installs with frozen mode revision', async () => {
 const row = await openActualModels();
 expect(row.getByText('≈ 1.53 GB')).toHaveAttribute('title', '安装后约 579 MB，文字权重约 542 MB');
 expect(row.queryByRole('switch', { name: '向量外发' })).not.toBeInTheDocument();
 fireEvent.click(row.getByRole('button', { name: '安装', exact: true }));
 await waitFor(() => expect(installRequests()[0]?.status).toBe(202));
 expect(installRequests()).toHaveLength(1);
 expect(installRequests()[0].body).toEqual({ expected_revision: initial.mode_revision });
 await waitFor(async () => expect((await settingsApi.load()).model.embedding.local.status).toBe('failed'));
});
it('chooses remote mode through independent revision without rewriting credentials', async () => {
 const value = await settingsApi.load(), row = await openActualModels();
 fixture.requests.length = 0;
 fireEvent.click(row.getByRole('button', { name: '外接', exact: true }));
 await waitFor(async () => expect((await settingsApi.load()).model.embedding.mode).toBe('remote'));
 const writes = fixture.requests.filter(request => ['PUT', 'PATCH', 'POST', 'DELETE'].includes(request.method));
 expect(writes).toHaveLength(1); expect(writes[0].path).toBe('/api/v2/settings/embedding-mode');
 expect(writes[0].method).toBe('PATCH');
 expect(writes[0].body).toEqual({ mode: 'remote', expected_revision: value.model.embedding.mode_revision });
 expect((await settingsApi.load()).model.embedding.has_api_key).toBe(value.model.embedding.has_api_key);
});
it('preserves remote model fields and outbound switch after choosing remote', async () => {
 const value = await settingsApi.load();
 await settingsApi.saveModel({ purpose: 'embedding', model: 'original-vector', baseUrl: 'https://vectors.example.invalid/v1',
  apiKey: 'configuration-only', enabled: true, allowRemote: true, expectedRevision: value.model.embedding.revision });
 const row = await openActualModels();
 expect(row.getByRole('switch', { name: '向量外发' })).toHaveAttribute('aria-checked', 'true');
 expect(row.getByRole('textbox', { name: '向量模型' })).toHaveValue('original-vector');
 expect(row.getByRole('textbox', { name: '向量地址' })).toHaveValue('https://vectors.example.invalid/v1');
});
it('shows ready model and dimension on the original row', () => {
 render(<FocusedVector row={componentRow({ status: 'ready', dims: 256, runtime_status: 'unloaded' })}/>);
 fireEvent.click(screen.getByRole('button', { name: '向量', exact: true }));
 const row = within(vectorRow());
 expect(row.getByText('EmbeddingGemma 2 · 256 · 未加载')).toBeInTheDocument();
 expect(row.queryByRole('button', { name: '安装' })).not.toBeInTheDocument();
});
it('shows exact download progress with accessible counts', () => {
 render(<FocusedVector row={componentRow({ status: 'installing', progress: { done: 25, total: 100 } })}/>);
 fireEvent.click(screen.getByRole('button', { name: '向量', exact: true }));
 const progress = within(vectorRow()).getByRole('progressbar', { name: '下载' });
 expect(progress).toHaveAttribute('aria-valuenow', '25'); expect(progress).toHaveAttribute('aria-valuemax', '100');
 expect(within(vectorRow()).getByText('25%')).toBeInTheDocument();
});
it('shows indexed count while preserving unfinished work', () => {
 render(<FocusedVector row={componentRow({ status: 'ready', dims: 256, runtime_status: 'unloaded', index: { done: 3, total: 7 } })}/>);
 fireEvent.click(screen.getByRole('button', { name: '向量', exact: true }));
 const row = within(vectorRow());
 expect(row.getByText('已索引').closest('.ui-row')).toHaveTextContent('3 / 7');
 expect(row.queryByRole('progressbar', { name: '已索引' })).not.toBeInTheDocument();
});
it('keeps failure code in title and retries through the original install operation', async () => {
 const current = (await settingsApi.load()).model.embedding;
 await settingsApi.saveEmbeddingMode({ mode: 'local', expectedRevision: current.mode_revision });
 const value = (await settingsApi.load()).model.embedding;
 expect(value.local.status).toBe('failed');
 render(<FocusedVector row={value}/>); fireEvent.click(screen.getByRole('button', { name: '向量', exact: true }));
 const row = within(vectorRow());
 expect(row.getByLabelText('向量安装失败')).toHaveAttribute('title', value.local.reason_code);
 fixture.requests.length = 0; fireEvent.click(row.getByRole('button', { name: '重试', exact: true }));
 await waitFor(() => expect(installRequests()[0]?.status).toBe(202));
 expect(installRequests()).toHaveLength(1);
 expect(installRequests()[0].body).toEqual({ expected_revision: value.mode_revision });
});
it('does not offer install to ordinary server users', () => {
 render(<FocusedVector row={componentRow({ status: 'missing', can_install: false })}/>);
 fireEvent.click(screen.getByRole('button', { name: '向量', exact: true }));
 expect(within(vectorRow()).queryByRole('button', { name: '安装' })).not.toBeInTheDocument();
 expect(within(vectorRow()).getByText('≈ 1.53 GB')).toBeInTheDocument();
});
it('polls pending progress and stops on unmount', async () => {
 const events = [], embedding = componentRow({ status: 'installing', progress: { done: 0, total: 100 } });
 const view = render(<RefreshCounter embedding={embedding} events={events}/>);
 expect(events).toHaveLength(0);
 await waitFor(() => expect(screen.getByLabelText('实际刷新次数')).toHaveTextContent(/^1$/), { timeout: 2200 });
 view.unmount(); const count = events.length; await elapsed(1200); expect(events).toHaveLength(count);
});
it('does not poll an old unfinished local index while remote mode is selected', async () => {
 const events = [], embedding = { ...componentRow({ status: 'ready', runtime_status: 'loaded', index: { done: 3, total: 7 } }), mode: 'remote' };
 render(<RefreshCounter embedding={embedding} events={events}/>);
 await elapsed(1200); expect(events).toHaveLength(0);
});
it('does not poll an old unfinished index when local dependencies or weights are missing', async () => {
 const events = [], embedding = componentRow({ status: 'missing', runtime_status: 'unloaded', index: { done: 3, total: 7 },
  index_reason_code: null, reason_code: 'local_vector_dependencies_missing' });
 render(<RefreshCounter embedding={embedding} events={events}/>);
 await elapsed(1200); expect(events).toHaveLength(0);
});
it('continues polling an unfinished index only while local vectors are loaded', async () => {
 const events = [], embedding = componentRow({ status: 'ready', runtime_status: 'loaded', index: { done: 3, total: 7 }, index_reason_code: null });
 const view = render(<RefreshCounter embedding={embedding} events={events}/>);
 await waitFor(() => expect(screen.getByLabelText('实际刷新次数')).toHaveTextContent(/^2$/), { timeout: 3200 });
 view.rerender(<RefreshCounter embedding={{ ...embedding, local: { ...embedding.local, runtime_status: 'unloaded' } }} events={events}/>);
 const count = events.length; await elapsed(1200); expect(events).toHaveLength(count);
 view.unmount(); await elapsed(1200); expect(events).toHaveLength(count);
});
