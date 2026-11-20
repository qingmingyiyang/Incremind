import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import { saveDeviceCredential, forgetDeviceCredential } from '../../src/frontend/src/shared/api/deviceTransport';
import { workbenchApi } from '../../src/frontend/src/features/workbench/workbenchApi';
import { libraryApi } from '../../src/frontend/src/features/library/libraryApi';
import { settingsApi } from '../../src/frontend/src/features/settings/settingsApi';
import { recognitionApi } from '../../src/frontend/src/shared/api/recognitionApi';
import { subscriptionRequest } from '../../src/frontend/src/shared/ui/subscriptionApi';
import { File as NativeFile } from 'node:buffer';
import { createRequire } from 'node:module';
import { realAppServer } from './integration-app/appFixture';

const { FormData: NativeFormData } = createRequire(import.meta.url)('../../src/frontend/node_modules/undici');
const uploadCase = 'actual multi-image upload and asking preserve multipart, stream signal and request identity';

let wire, fixture;
const credential = 'k'.repeat(43);
beforeAll(async () => { fixture = await realAppServer({ mode: 'server' }); }, 180000);
afterAll(async () => { await fixture?.close(); }, 30000);
beforeEach(({ task }) => {
  forgetDeviceCredential();
  if (task.name === uploadCase) return;
  saveDeviceCredential({ key: credential, device: { device_id: 'device-a', user_id: 'local-user' } });
  wire = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ items: [], text: 'source', images: [],
    turn: { id: 'turn-a', scope_kind: 'personal' } }), headers: new Headers() });
  vi.stubGlobal('fetch', wire);
});
afterEach(() => { vi.unstubAllGlobals(); forgetDeviceCredential(); });

it('actual product consumers add a device key through their preserved default transports', async () => {
  await settingsApi.load();
  await libraryApi.sourceText('project-a', 'source-a');
  await recognitionApi.loadDocument({ projectId: 'project-a', documentId: 'document-a' });
  await subscriptionRequest();
  expect(wire).toHaveBeenCalledTimes(4);
  for (const [, options] of wire.mock.calls) {
    expect(new Headers(options.headers).get('Authorization')).toBe('Bearer ' + credential);
    expect(options.redirect).toBe('error');
  }
});

it(uploadCase, async () => {
  const originalFormData = globalThis.FormData;
  try {
    globalThis.FormData = NativeFormData;
    const pairing = await fixture.write('devices/pair', {}, 'POST');
    const code = new URLSearchParams(new URL(pairing.url).hash.slice(1)).get('code');
    const session = await fixture.write('devices/exchange', { code, name: '多图片传输验收设备' }, 'POST');
    saveDeviceCredential(session);
    const generation = (await fixture.read('settings')).model.generation;
    expect(generation.configured).toBe(false);
    expect(generation.has_api_key).toBe(false);
    const project = await fixture.write('projects', { name: '设备传输样例项目' }, 'POST');
    const requests = [];
    fixture.beforeRequest = (entry, _url, options) => {
      const headers = new Headers(options.headers);
      requests.push({ entry, body: options.body, signal: options.signal,
        credentialMatches: headers.get('Authorization') === 'Bearer ' + session.key,
        contentType: headers.get('Content-Type'), accept: headers.get('Accept'),
        requestId: headers.get('Idempotency-Key') });
    };
    const bytes = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP48eUtAAXBAtqG4XLmAAAAAElFTkSuQmCC', 'base64');
    const files = [new NativeFile([bytes], 'one.png', { type: 'image/png' }), new NativeFile([bytes], 'two.png', { type: 'image/png' })];
    const item = await workbenchApi.file(project.id, files[0], files.slice(1));
    const upload = requests[0];
    expect(upload.body.get('file')).toEqual(files[0]);
    expect(upload.body.getAll('files')).toEqual([files[1]]);
    expect(upload.contentType).toBeNull();
    expect(upload.credentialMatches).toBe(true);
    expect(upload.entry.status).toBe(200);
    const images = await workbenchApi.images(project.id, item.id);
    expect(images.images.map(image => image.name)).toEqual(['one.png', 'two.png']);
    const controller = new AbortController();
    let result, failure;
    try {
      result = await workbenchApi.create({ project_id: project.id, intent: 'ask', text: 'read' }, { signal: controller.signal });
    } catch (error) { failure = error; }
    const stream = requests.find(request => request.entry.path === '/api/v2/workbench/turns');
    expect(stream.signal).toBe(controller.signal);
    expect(stream.credentialMatches).toBe(true);
    expect(stream.accept).toContain('text/event-stream');
    expect(stream.requestId).toBeTruthy();
    expect(failure).toBeUndefined();
    expect(result.turn.scope_kind).toBe('personal');
    expect(result.turn.id).toBeTruthy();
  } finally {
    globalThis.FormData = originalFormData;
    forgetDeviceCredential();
  }
});
