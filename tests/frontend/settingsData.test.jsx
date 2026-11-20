import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { SettingsData } from '@src/features/settings/SettingsData';
import { createMemorySnapshot } from '@src/features/settings/localMemoryVaultApi';
afterEach(cleanup);
it('passes only safe snapshot failure codes through the API adapter', async () => {
  for (const [detail, code] of [['backup_source_changed', 'backup_source_changed'], ['private path /secret', 'backup_failed']]) {
    await expect(createMemorySnapshot({ fetchImpl: async () => ({ ok: false, status: 400, json: async () => ({ detail }) }) })).rejects.toMatchObject({ code, message: code });
  }
  await expect(createMemorySnapshot({ fetchImpl: async () => ({ ok: false, status: 503 }) })).rejects.toMatchObject({ code: 'server_unavailable' });
  await expect(createMemorySnapshot({ fetchImpl: async () => ({ ok: false, status: 400, json: async () => { throw new Error('private HTML'); } }) })).rejects.toMatchObject({ code: 'invalid_response' });
});
it('shows the safe backup failure code in the backup row', async () => {
  const failure = Object.assign(new Error('private file path must stay hidden'), { code: 'backup_source_changed' });
  render(<SettingsData projectId="alpha" loadSnapshots={async () => ({ snapshots: [] })} createSnapshot={async () => { throw failure; }}/>);
  await waitFor(() => expect(screen.getByRole('button', { name: '立即备份' })).toBeEnabled());
  fireEvent.click(screen.getByRole('button', { name: '立即备份' })); await act(async () => {});
  const backup = screen.getByRole('button', { name: '备份' }).closest('.settings-backup-card');
  const error = within(backup).getByTitle('backup_source_changed');
  expect(error).toHaveAttribute('role', 'alert');
  expect(error).toHaveTextContent('✕');
  expect(error).toHaveAttribute('title', 'backup_source_changed');
  expect(error.closest('.ui-row')).not.toBeNull();
  expect(screen.queryByText(/private file path/)).not.toBeInTheDocument();
});
it('opens the backup timeline and marks the selected snapshot', async () => {
  render(<SettingsData projectId="alpha" loadSnapshots={async () => ({ snapshots: [
    { snapshot_id: 'a', created_at: '2026-10-01T00:00:00Z' },
    { snapshot_id: 'b', created_at: '2026-10-02T00:00:00Z' },
  ] })}/>);
  const trigger = screen.getByRole('button', { name: '备份' });
  expect(trigger).toHaveAttribute('aria-expanded', 'true');
  const timeline = await screen.findByRole('group', { name: '备份时间线' });
  const first = await within(timeline).findByRole('button', { name: '2026-10-01T00:00:00Z' });
  const last = within(timeline).getByRole('button', { name: '2026-10-02T00:00:00Z' });
  expect(first).toHaveAttribute('aria-pressed', 'false');
  expect(last).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(first);
  expect(first).toHaveAttribute('aria-pressed', 'true');
  expect(last).toHaveAttribute('aria-pressed', 'false');
});
it('reads real snapshot dates and rereads after creating a backup, keeping size unknown', async () => {
  const load = vi.fn().mockResolvedValueOnce({ snapshots: [{ snapshot_id: 'a', created_at: '2026-10-01' }] }).mockResolvedValue({ snapshots: [{ snapshot_id: 'b', created_at: '2026-10-02' }] });
  const create = vi.fn().mockResolvedValue({});
  render(<SettingsData projectId="alpha" loadSnapshots={load} createSnapshot={create}/>);
  expect(await screen.findByRole('button', { name: '2026-10-01' })).toBeInTheDocument();
  expect(screen.getByText('大小').nextElementSibling).toHaveTextContent('—');
  fireEvent.click(screen.getByRole('button', { name: '立即备份' })); await act(async () => {});
  expect(create).toHaveBeenCalledOnce(); expect(load).toHaveBeenCalledTimes(2);
  expect(screen.getByRole('button', { name: '2026-10-02' })).toBeInTheDocument();
});

it('shows measured backup bytes beside the selected backup and the import action', async () => {
  render(<SettingsData projectId="alpha" loadSnapshots={async () => ({ snapshots: [{snapshot_id: 'a', created_at: 'today', size_bytes: 1234}] })}/>);
  expect(await screen.findByText('1.21 KB')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '导入', exact: true })).toBeEnabled();
  expect(screen.getByRole('button', { name: '立即备份' })).toBeEnabled();
});

it('shows verification beside each date with a safe reason only in the title', async () => {
  render(<SettingsData projectId="alpha" loadSnapshots={async () => ({ snapshots: [
    { snapshot_id: 'good', created_at: '2026-10-01T00:00:00Z', verified: true, size_bytes: 12 },
    { snapshot_id: 'bad', created_at: '2026-10-02T00:00:00Z', verified: false, verification_reason: 'backup_verification_failed' },
  ] })}/>);
  const timeline = await screen.findByRole('group', { name: '备份时间线' });
  const bad = within(timeline).getByRole('button', { name: '2026-10-02T00:00:00Z' });
  expect(bad).toHaveAttribute('aria-pressed', 'true');
  expect(bad).toHaveClass('is-failed');
  expect(screen.getByTitle('backup_verification_failed')).toHaveTextContent('✕');
  fireEvent.click(within(timeline).getByRole('button', { name: '2026-10-01T00:00:00Z' }));
  expect(screen.getByText('校验').nextElementSibling).toHaveTextContent('✓');
  expect(screen.queryByText('backup_verification_failed')).not.toBeInTheDocument();
});
