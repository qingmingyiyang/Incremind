import { realSettingsServer } from '../integration-settings/realSettingsServer.js';
import { execFile } from 'node:child_process';
import { mkdir, mkdtemp, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { createConnection } from 'node:net';
import { once } from 'node:events';

export function realAppServer({ dataset, ...options } = {}) {
 if (process.env.CHRIPTMAS_TEST_SETTINGS_ORIGIN) throw new Error('app_fixture_external_root_forbidden');
 if (dataset !== undefined && !['library', 'routing'].includes(dataset)) throw new Error('app_fixture_dataset_invalid');
 return realSettingsServer({ ...options, serverScript: dataset
  ? `tests/frontend/integration-app/${dataset}_app_server.py` : 'tests/frontend/integration-app/app_server.py' });
}

export async function saturateOwnedServer(origin) {
 const url = new URL(origin);
 if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || !url.port || url.pathname !== '/')
  throw new Error('routing_backpressure_requires_owned_loopback');
 const sockets = Array.from({ length: 64 }, () => createConnection({ host: url.hostname, port: Number(url.port) }));
 try { await Promise.all(sockets.map(socket => once(socket, 'connect'))); }
 catch (error) { for (const socket of sockets) socket.destroy(); throw error; }
 return async () => {
  await Promise.all(sockets.map(async socket => { const closed = once(socket, 'close'); socket.destroy(); await closed; }));
 };
}

export async function productionCostSamples() {
 const repository = resolve(process.cwd(), '../..'), work = join(repository, 'work');
 await mkdir(work, { recursive: true }); const runtime = await mkdtemp(join(work, 'prices-'));
 const result = await promisify(execFile)(join(repository, '.venv/Scripts/python.exe'),
  [join(repository, 'tests/frontend/integration-app/cost_samples.py'), runtime],
  { windowsHide: true, env: { ...process.env, CHRIPTMAS_APP_ROOT: runtime, PYTHONPATH: join(repository, 'src') } });
 const value = JSON.parse(result.stdout);
 if (value.kind !== 'production-read-model-component-inputs' || value.model_calls !== 0) throw new Error('cost_component_input_invalid');
 const logs = join(repository, 'work/stage-k/K1/app'); await mkdir(logs, { recursive: true });
 await writeFile(join(logs, 'cost-component-inputs.json'), JSON.stringify(value, null, 2));
 return value;
}
