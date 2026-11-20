import { afterAll, beforeAll, expect, it } from 'vitest';
import { realAppServer } from './integration-app/appFixture.js';
import { listLocalAsrModels, downloadLocalAsrModel, loadCloudAsrProviderSettings,
  saveCloudAsrProviderSettings, grantCloudAsrEgressConsent, revokeCloudAsrEgressConsent,
} from '@src/features/settings/rebuildSettingsApi';
import { listMemorySnapshots, createMemorySnapshot, createRollbackPlan,
  confirmRestoreSafetyGate, releaseRestorePreview,
} from '@src/features/settings/localMemoryVaultApi';

let server, snapshot, plan;
beforeAll(async () => { server = await realAppServer(); }, 240000);
afterAll(async () => { await server?.close(); });

it('retains real local ASR model discovery and rejects an unsupported download', async () => {
  const models = await listLocalAsrModels();
  expect(models.length).toBeGreaterThan(0);
  expect(models.every(model => typeof model.id === 'string')).toBe(true);
  await expect(downloadLocalAsrModel('unsupported-k5-model')).rejects.toMatchObject({ status: 400 });
  expect(server.requests.at(-2)).toMatchObject({ path: '/api/asr/faster-whisper/models', method: 'GET' });
  expect(server.requests.at(-1)).toMatchObject({ path: '/api/asr/faster-whisper/models/unsupported-k5-model/download', method: 'POST' });
}, 15000);

it('retains cloud ASR configuration and explicit consent and revocation', async () => {
  const initial = await loadCloudAsrProviderSettings();
  await saveCloudAsrProviderSettings({ enabled: false });
  expect(await loadCloudAsrProviderSettings()).toMatchObject({ enabled: false, provider_id: initial.provider_id });
  const manifest = (await loadCloudAsrProviderSettings()).egress_manifest;
  await grantCloudAsrEgressConsent(manifest.manifest_id);
  expect((await loadCloudAsrProviderSettings()).egress_manifest.consented).toBe(true);
  await revokeCloudAsrEgressConsent();
  expect((await loadCloudAsrProviderSettings()).egress_manifest.consented).toBe(false);
  expect(server.requests.find(row => row.method === 'PUT')).toMatchObject({
    path: '/api/rebuild/settings/cloud-asr-provider', body: { enabled: false, confirm_enable: false },
  });
  expect(server.requests.find(row => row.path.endsWith('/egress-consent') && row.method === 'POST').body)
    .toEqual({ manifest_id: manifest.manifest_id, confirm: true });
}, 15000);

it('creates and lists a genuine labelled runtime snapshot', async () => {
  snapshot = await createMemorySnapshot({ label: '测试快照', notes: '备注' });
  expect(snapshot.snapshot_id).toMatch(/^snap-/);
  expect((await listMemorySnapshots()).snapshots).toContainEqual(expect.objectContaining({
    snapshot_id: snapshot.snapshot_id, label: '测试快照',
  }));
  expect(server.requests.find(row => row.path === '/api/rebuild/memory-snapshots' && row.method === 'POST').body)
    .toEqual({ label: '测试快照', notes: '备注' });
}, 30000);

it('previews the selected snapshot and prepares confirmation without executing restore', async () => {
  plan = await createRollbackPlan({ snapshotId: snapshot.snapshot_id });
  expect(plan.rollback_id).toBeTruthy();
  expect(plan.target_snapshot_id).toBe(snapshot.snapshot_id);
  const result = await confirmRestoreSafetyGate({ snapshotId: snapshot.snapshot_id, rollbackId: plan.rollback_id });
  expect(result.restore_executed).toBe(false);
  expect(server.requests.at(-1)).toMatchObject({
    path: `/api/rebuild/memory-snapshots/${snapshot.snapshot_id}/rollback`,
    body: { rollback_id: plan.rollback_id, confirm: true },
  });
  if (plan.preview_id) await releaseRestorePreview({ previewId: plan.preview_id });
}, 30000);

it('rejects empty snapshot and rollback identities before sending any request', async () => {
  const before = server.requests.length;
  await expect(createRollbackPlan({ snapshotId: '' })).rejects.toThrow('snapshotId is required');
  await expect(confirmRestoreSafetyGate({ snapshotId: 'snap-1', rollbackId: '' })).rejects.toThrow('rollbackId is required');
  expect(server.requests).toHaveLength(before);
});
