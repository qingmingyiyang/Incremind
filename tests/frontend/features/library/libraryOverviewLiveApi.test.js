import { afterAll, beforeAll, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import {
  ARCHIVED_DOCUMENTS_ENDPOINT, archivedDocumentsUrl, documentLifecycleUrl,
  documentDeliveryUrl, documentDeliveryArtifactUrl, documentRevisionsUrl,
  loadArchivedDocuments, archiveDocument, restoreDocument,
  createEditableDocumentDelivery, loadEditableDocumentDeliveryArtifact, loadEditableDocumentRevisions,
} from '@src/features/library/libraryOverviewApi';

const repo = path.resolve(process.cwd(), '../..');
const { fetch: nativeFetch } = createRequire(path.join(repo, 'src/frontend/package.json'))('undici');
const root = mkdtempSync(path.join(repo, 'work/library-api-'));
const projectId = 'library-api-project';
let processHandle, ready, diagnostic = '';
const transport = (url, options) => nativeFetch(new URL(url, ready.base), options);

beforeAll(async () => {
  ready = await new Promise((resolve, reject) => {
    processHandle = spawn(path.join(repo, '.venv/Scripts/python.exe'),
      [path.join(repo, 'tests/frontend/library_archive_http_server.py'), root], {
        cwd: repo, windowsHide: true,
        env: { ...process.env, PYTHONPATH: [repo, path.join(repo, 'src')].join(path.delimiter) },
      });
    let output = '';
    processHandle.stdout.on('data', data => {
      output += data;
      const line = output.split('\n').find(value => value.startsWith('LIBRARY_READY='));
      if (line) resolve(JSON.parse(line.slice('LIBRARY_READY='.length)));
    });
    processHandle.stderr.on('data', data => { diagnostic = (diagnostic + data).slice(-2000); });
    processHandle.once('error', reject);
    processHandle.once('exit', code => { if (!ready) reject(new Error(`library_http_start_failed:${code}:${diagnostic}`)); });
  });
}, 180000);

afterAll(async () => {
  if (!processHandle || processHandle.exitCode !== null) return;
  const stopped = new Promise(resolve => processHandle.once('exit', resolve));
  processHandle.stdin.end();
  await stopped;
}, 30000);

it('preserves scoped archive, lifecycle, delivery and revision URLs', () => {
  expect(archivedDocumentsUrl()).toBe(ARCHIVED_DOCUMENTS_ENDPOINT);
  expect(archivedDocumentsUrl('project-alpha')).toBe('/api/rebuild/documents-archived?project_id=project-alpha');
  expect(documentLifecycleUrl('document 1', 'archive')).toBe('/api/rebuild/documents/document%201/archive');
  expect(documentLifecycleUrl('document 1', 'restore', 'project-alpha')).toBe('/api/rebuild/documents/document%201/restore?project_id=project-alpha');
  expect(documentDeliveryUrl()).toBe('/api/rebuild/document-deliveries');
  expect(documentDeliveryUrl('project-alpha')).toBe('/api/rebuild/document-deliveries?project_id=project-alpha');
  expect(documentDeliveryArtifactUrl('delivery 001', 'markdown')).toBe('/api/rebuild/document-deliveries/delivery%20001/artifacts/markdown');
  expect(documentDeliveryArtifactUrl('delivery-1', 'html', 'project-alpha')).toBe('/api/rebuild/document-deliveries/delivery-1/artifacts/html?project_id=project-alpha');
  expect(documentRevisionsUrl('doc-1', 'project-alpha')).toBe('/api/rebuild/documents/doc-1/revisions?project_id=project-alpha');
});

it('archives and restores actual documents with project scope and CAS', async () => {
  const documentId = ready.documents.archive;
  const common = { documentId, projectId, fetchImpl: transport };
  const original = await loadArchivedDocuments({ projectId, fetchImpl: transport });
  expect(original.items.some(item => item.document_id === documentId)).toBe(false);
  const rejectedArchive = await transport(documentLifecycleUrl(documentId, 'archive', projectId), {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expected_revision: 99 }),
  });
  expect(rejectedArchive.status).toBe(409);
  const archiveError = await rejectedArchive.json();
  await expect(archiveDocument({ ...common, expectedRevision: 99 })).rejects.toMatchObject({
    status: 409, message: archiveError.reason || archiveError.detail, payload: archiveError,
  });
  const archived = await archiveDocument({ ...common, expectedRevision: 1 });
  expect(archived).toMatchObject({ revision: 2, document_status: 'archived' });
  const listed = await loadArchivedDocuments({ projectId, fetchImpl: transport });
  expect(listed.items).toEqual(expect.arrayContaining([expect.objectContaining({ document_id: documentId, revision: 2 })]));
  const foreign = await loadArchivedDocuments({ projectId: 'other-project', fetchImpl: transport });
  expect(foreign.items.some(item => item.document_id === documentId)).toBe(false);
  const rejectedRestore = await transport(documentLifecycleUrl(documentId, 'restore', projectId), {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expected_revision: 1 }),
  });
  expect(rejectedRestore.status).toBe(409);
  const restoreError = await rejectedRestore.json();
  await expect(restoreDocument({ ...common, expectedRevision: 1 })).rejects.toMatchObject({
    status: 409, message: restoreError.reason || restoreError.detail, payload: restoreError,
  });
  const restored = await restoreDocument({ ...common, expectedRevision: 2 });
  expect(restored.revision).toBe(3);
  expect(restored.document_status).not.toBe('archived');
  const current = await loadArchivedDocuments({ projectId, fetchImpl: transport });
  expect(current.items.some(item => item.document_id === documentId)).toBe(false);
  const history = await loadEditableDocumentRevisions(common);
  expect(history.current_revision).toBe(3);
  expect(history.revisions.map(item => item.operation)).toEqual(expect.arrayContaining(['create', 'archive', 'restore']));
  await expect(loadEditableDocumentRevisions({ ...common, projectId: 'other-project' })).rejects.toThrow('Document revisions failed with 404');
});

it('creates an exact-revision delivery and reads the actual artifact bytes', async () => {
  const common = { documentId: ready.documents.delivery, projectId, fetchImpl: transport };
  const delivery = await createEditableDocumentDelivery({ ...common, expectedRevision: 1, formats: ['markdown', 'html'] });
  expect(delivery).toMatchObject({ status: 'completed', document_revision: 1 });
  const artifact = await loadEditableDocumentDeliveryArtifact({ projectId, deliveryId: delivery.delivery_id,
    format: 'markdown', fetchImpl: transport });
  expect(await artifact.blob.text()).toBe('# 隔离整理稿\n\n真实资料库交付和归档验证。\n');
  expect(artifact.fileName.endsWith('.md')).toBe(true);
  const artifactResponse = await transport(documentDeliveryArtifactUrl(delivery.delivery_id, 'markdown', projectId));
  expect(artifactResponse.headers.get('Content-Disposition')).toContain(`filename="${artifact.fileName}"`);
  expect(await artifactResponse.text()).toBe(await artifact.blob.text());
  const rejectedDelivery = await transport(documentDeliveryUrl(projectId), {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
      document_id: common.documentId, expected_document_revision: 99, formats: ['markdown', 'html'],
    }),
  });
  expect(rejectedDelivery.status).toBe(409);
  const deliveryError = await rejectedDelivery.json();
  await expect(createEditableDocumentDelivery({ ...common, expectedRevision: 99 })).rejects.toThrow(
    `Document delivery failed: ${deliveryError.reason || deliveryError.detail}`);
  await expect(loadEditableDocumentDeliveryArtifact({ projectId, deliveryId: 'missing-delivery',
    format: 'markdown', fetchImpl: transport })).rejects.toThrow('Document delivery artifact failed with 404');
});
