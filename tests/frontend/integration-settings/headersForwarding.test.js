import { afterAll, beforeAll, expect, it } from 'vitest';
import { realAppServer } from '../integration-app/appFixture';

const nativeFetch = globalThis.fetch;
let fixture, administrator, ordinary, target, project;
async function nativeJson(path, { body, authorization, targetUser } = {}) {
 const response = await nativeFetch(fixture.origin + '/api/v2/' + path, {
  method: body === undefined ? 'GET' : 'POST',
  headers: { Origin: fixture.origin, 'Content-Type': 'application/json',
   ...(authorization ? { Authorization: 'Bearer ' + authorization } : {}),
   ...(targetUser ? { 'X-Chriptmas-Target-User': targetUser } : {}) },
  ...(body === undefined ? {} : { body: JSON.stringify(body) }),
 });
 expect(response.ok, 'native_preparation_http_' + response.status).toBe(true); return response.json();
}
const pairingCode = value => new URLSearchParams(new URL(value.url).hash.slice(1)).get('code');
beforeAll(async () => {
 fixture = await realAppServer({ mode: 'server' });
 target = await fixture.write('server/users', { name: '请求头归属样例' }, 'POST');
 const pair = await fixture.write('devices/pair', {}, 'POST');
 administrator = await fixture.write('devices/exchange', { code: pairingCode(pair), name: '请求头管理员设备' }, 'POST');
 const targetPair = await nativeJson('devices/pair', { authorization: administrator.key,
  targetUser: target.user_id, body: {} });
 ordinary = await nativeJson('devices/exchange', { body: { code: pairingCode(targetPair), name: '请求头普通设备' } });
 expect(ordinary.device.user_id).toBe(target.user_id);
 project = await nativeJson('projects', { authorization: ordinary.key, body: { name: '只有目标空间存在的项目' } });
}, 180000);
afterAll(async () => { await fixture?.close(); administrator = undefined; ordinary = undefined; }, 30000);

it.each(['record', 'tuples', 'native'])('preserves an actual caller credential supplied as %s headers', async type => {
 const pairs = [['Authorization', 'Bearer ' + ordinary.key], ['Origin', fixture.origin]];
 const headers = type === 'native' ? new Headers(pairs) : type === 'tuples' ? pairs : Object.fromEntries(pairs);
 const response = await fetch('/api/v2/devices', { headers });
 expect(response.status).toBe(200); const value = await response.json();
 expect(value.device_id).toBe(ordinary.device.device_id);
 expect(value.items.every(row => row.user_id === target.user_id)).toBe(true);
});
it('preserves the real administrator and selected user together', async () => {
 const headers = new Headers({ Authorization: 'Bearer ' + administrator.key, Origin: fixture.origin,
  'X-Chriptmas-Target-User': target.user_id });
 const response = await fetch('/api/v2/projects', { headers });
 expect(response.status).toBe(200);
 expect((await response.json()).items.some(row => row.id === project.id)).toBe(true);
 const devices = await fetch('/api/v2/devices', { headers });
 expect(devices.status).toBe(200); const value = await devices.json();
 expect(value.device_id).toBe(administrator.device.device_id);
 expect(value.items.some(row => row.device_id === ordinary.device.device_id)).toBe(true);
});
it('preserves an ordinary idempotency header through the real remember endpoint', async () => {
 const key = 'headers-' + crypto.randomUUID();
 const headers = new Headers({ Authorization: 'Bearer ' + ordinary.key, Origin: fixture.origin,
  'Content-Type': 'application/json', Accept: 'application/json', 'Idempotency-Key': key });
 const options = { method: 'POST', headers,
  body: JSON.stringify({ project_id: 'default', intent: 'remember', text: '#日常 真实请求头的幂等样例。' }) };
 const first = await fetch('/api/v2/workbench/turns', options);
 expect(first.status).toBe(200); const original = (await first.json()).turn;
 const second = await fetch('/api/v2/workbench/turns', options);
 expect(second.status).toBe(200); const replay = (await second.json()).turn;
 expect(replay.id).toBe(original.id); expect(replay.thread_id).toBe(original.thread_id);
 expect(headers.get('Idempotency-Key')).toBe(key);
});
it('preserves an explicit Origin and lets the actual server enforce it', async () => {
 const headers = new Headers({ Authorization: 'Bearer ' + ordinary.key,
  'Content-Type': 'application/json', Origin: fixture.origin });
 const normal = await fetch('/api/v2/devices/pair', { method: 'POST', headers, body: '{}' });
 expect(normal.status).toBe(200);
 headers.set('Origin', 'https://origin.example.invalid');
 const rejected = await fetch('/api/v2/devices/pair', { method: 'POST', headers, body: '{}' });
 expect(rejected.status).toBe(403); expect((await rejected.json()).detail).toBe('same_origin_required');
});
