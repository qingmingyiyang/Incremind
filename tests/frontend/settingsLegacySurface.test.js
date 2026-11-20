import fs from 'node:fs';
import { createRequire } from 'node:module';
import { URL as NodeURL, fileURLToPath, pathToFileURL } from 'node:url';
import { expect, it } from 'vitest';

const require = createRequire(new NodeURL('../../src/frontend/package.json', import.meta.url));
const { parseAst } = await import(pathToFileURL(require.resolve('rolldown/parseAst')).href);

function exportedNames(module) {
  const filename = fileURLToPath(new NodeURL(`../../src/frontend/src/features/settings/${module}.js`, import.meta.url));
  const tree = parseAst(fs.readFileSync(filename, 'utf8'), { lang: 'js' }, filename);
  return tree.body.filter(node => node.type === 'ExportNamedDeclaration').flatMap(node => {
    const declaration = node.declaration;
    if (declaration?.type === 'VariableDeclaration') return declaration.declarations.map(item => item.id.name);
    if (declaration?.id) return [declaration.id.name];
    return node.specifiers.map(item => item.exported.name);
  }).sort();
}

it('retains only the settings requests reachable from current product pages', () => {
  expect(exportedNames('rebuildSettingsApi')).toEqual([
    'CLOUD_ASR_PROVIDER_SETTINGS_ENDPOINT', 'LOCAL_ASR_MODELS_ENDPOINT',
    'downloadLocalAsrModel', 'grantCloudAsrEgressConsent', 'listLocalAsrModels',
    'loadCloudAsrProviderSettings', 'revokeCloudAsrEgressConsent', 'saveCloudAsrProviderSettings',
  ].sort());
});

it('retains the complete backup and restore requests used by current settings', () => {
  expect(exportedNames('localMemoryVaultApi')).toEqual([
    'BACKUPS_ENDPOINT', 'MEMORY_SNAPSHOTS_ENDPOINT', 'cancelUnreceivedBackupImport',
    'confirmRestoreSafetyGate', 'createMemorySnapshot', 'createRollbackPlan',
    'downloadMemorySnapshot', 'importMemorySnapshot', 'listMemorySnapshots',
    'loadBackupImport', 'loadBackupSchedule', 'loadBackupScheduleCommand',
    'loadMemoryRestore', 'newBackupCommand', 'releaseRestorePreview',
    'restoreMemorySnapshot', 'resumeMemoryRestore', 'saveBackupSchedule',
  ].sort());
});
