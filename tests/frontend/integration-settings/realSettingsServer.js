import { execFile, spawn } from 'node:child_process';
import { once } from 'node:events';
import { createServer } from 'node:net';
import { copyFile, mkdir, mkdtemp } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { createRequire } from 'node:module';
import { URL as NodeURL } from 'node:url';

const { fetch: nativeFetch } = createRequire(new NodeURL('../../../src/frontend/package.json', import.meta.url))('undici');
const delayed = new Set();
const executeFile = promisify(execFile);

export async function realSettingsServer({ mode = 'desktop', serverScript = 'tests/frontend/integration-settings/settings_server.py' } = {}) {
  if (!['desktop', 'server'].includes(mode)) throw new Error('isolated_settings_mode_invalid');
  const previousFetch = globalThis.fetch;
  const root = resolve(process.cwd(), '../..');
  let origin = mode === 'desktop' ? process.env.CHRIPTMAS_TEST_SETTINGS_ORIGIN : null;
  let server, credential, samples;
  async function stopServer() {
    if (!server?.pid || server.exitCode !== null) return;
    const closed = once(server, 'close');
    server.stdin.end();
    let timer;
    const graceful = await Promise.race([closed.then(() => true),
      new Promise(resolveTimeout => { timer = setTimeout(() => resolveTimeout(false), 20000); })]);
    clearTimeout(timer);
    if (graceful) return;
    if (process.platform === 'win32') {
      const result = await executeFile('powershell.exe', ['-NoProfile', '-Command',
        'Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId | ConvertTo-Json -Compress'], { windowsHide: true });
      const processes = JSON.parse(result.stdout);
      const owned = [server.pid];
      for (let index = 0; index < owned.length; index += 1) {
        for (const child of processes) if (child.ParentProcessId === owned[index]) owned.push(child.ProcessId);
      }
      for (const pid of owned.reverse()) {
        try { process.kill(pid); }
        catch (error) { if (error.code !== 'ESRCH') throw error; }
      }
    } else server.kill();
    await closed;
    throw new Error('isolated_settings_graceful_shutdown_timed_out');
  }
  if (origin && !/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)) throw new Error('isolated_settings_origin_invalid');
  if (!origin) {
    const work = join(root, 'work');
    await mkdir(work, { recursive: true });
    const runtime = await mkdtemp(join(work, 'K1-settings-'));
    await mkdir(join(runtime, 'config'));
    await copyFile(join(root, 'config/settings.toml.example'), join(runtime, 'config/settings.toml'));
    const listener = createServer().listen(0, '127.0.0.1');
    await once(listener, 'listening');
    const port = listener.address().port;
    await new Promise(resolveClose => listener.close(resolveClose));
    origin = `http://127.0.0.1:${port}`;
    const args = [join(root, serverScript), runtime, String(port), mode];
    server = spawn(join(root, '.venv/Scripts/python.exe'), args, {
      cwd: root, windowsHide: true, env: { ...process.env, PYTHONPATH: join(root, 'src'), CHRIPTMAS_APP_ROOT: runtime },
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    let diagnostics = '', output = '', pairingCode, exited = false;
    server.stdout.setEncoding('utf8');
    server.stdout.on('data', text => {
      output += text;
      const lines = output.split('\n'); output = lines.pop();
      for (const line of lines) {
        if (line.startsWith('PAIRING:')) pairingCode = JSON.parse(line.slice(8));
        if (line.startsWith('SAMPLES:')) samples = JSON.parse(line.slice(8));
      }
    });
    server.stderr.setEncoding('utf8');
    server.stderr.on('data', text => { diagnostics = (diagnostics + text).slice(-6000); });
    server.once('exit', () => { exited = true; });
    server.once('error', error => { diagnostics = error.message; exited = true; });
    const deadline = Date.now() + 180000;
    try {
      while (true) {
        if (exited) throw new Error(`isolated_settings_server_exited: ${diagnostics}`);
        let ready = false;
        try { ready = (await nativeFetch(`${origin}/api/health`, { signal: AbortSignal.timeout(5000) })).ok; }
        catch (error) { if (Date.now() >= deadline) throw error; }
        if (ready) break;
        if (Date.now() >= deadline) throw new Error(`isolated_settings_server_timeout: ${diagnostics}`);
        await new Promise(resolveWait => setTimeout(resolveWait, 250));
      }
      if (mode === 'server') {
        if (typeof pairingCode !== 'string') throw new Error('isolated_settings_pairing_missing');
        const exchange = await nativeFetch(`${origin}/api/v2/devices/exchange`, { method: 'POST',
          headers: { 'Content-Type': 'application/json', Origin: origin }, body: JSON.stringify({ code: pairingCode, name: '设置验收设备' }) });
        if (exchange.status !== 201) throw new Error('isolated_settings_pairing_failed');
        credential = (await exchange.json()).key;
        pairingCode = undefined;
      }
      const initialized = await nativeFetch(`${origin}/api/v2/settings`, {
        headers: credential ? { Authorization: 'Bearer ' + credential } : {}, signal: AbortSignal.timeout(120000),
      });
      if (!initialized.ok) throw new Error('isolated_settings_initialization_failed');
    } catch (error) {
      await stopServer();
      throw error;
    }
  }
  const fixture = { origin, samples, requests: [], beforeRequest: null, afterResponse: null };
  const active = new Set();
  function observedBody(body) {
    if (body === undefined) return undefined;
    if (typeof body === 'string') return JSON.parse(body);
    if (typeof body.entries === 'function') return Object.fromEntries([...body.entries()].map(([name, value]) =>
      [name, typeof value === 'string' ? value : { name: value.name, size: value.size, type: value.type }]));
    throw new Error('isolated_request_body_requires_json_or_form_data');
  }
  async function dispatch(input, options = {}) {
    const requested = new URL(input, origin);
    const url = new URL(requested.pathname + requested.search, origin);
    const entry = { url: String(input), path: url.pathname, query: url.search, method: options.method || 'GET',
      body: observedBody(options.body), signal: options.signal };
    fixture.requests.push(entry);
    await fixture.beforeRequest?.(entry, url, options);
    const headers = new Headers(options.headers);
    if (!headers.has('Origin')) headers.set('Origin', origin);
    if (credential && !headers.has('Authorization')) headers.set('Authorization', 'Bearer ' + credential);
    const response = await nativeFetch(url, {
      ...options, headers,
    });
    entry.status = response.status;
    await fixture.afterResponse?.(entry, response);
    return response;
  }
  globalThis.fetch = (input, options) => {
    const operation = dispatch(input, options);
    active.add(operation);
    operation.then(() => active.delete(operation), () => active.delete(operation));
    return operation;
  };
  fixture.settle = async () => {
    fixture.beforeRequest = null; fixture.afterResponse = null;
    for (const release of [...delayed]) release();
    await Promise.allSettled([...active]);
  };
  fixture.read = async path => {
    const response = await nativeFetch(`${origin}/api/v2/${path}`, { headers: credential ? { Authorization: 'Bearer ' + credential } : {} });
    if (!response.ok) throw new Error(`isolated_settings_read_failed:${response.status}`);
    return response.json();
  };
  fixture.write = async (path, body, method = 'PATCH') => {
    const response = await nativeFetch(`${origin}/api/v2/${path}`, {
      method, headers: { 'Content-Type': 'application/json', Origin: origin, ...(credential ? { Authorization: 'Bearer ' + credential } : {}) }, body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`isolated_settings_write_failed:${response.status}`);
    return response.json();
  };
  fixture.reset = async () => {
    await fixture.settle();
    const current = await fixture.read('settings');
    await fixture.write('settings/external-agent', { allow_remote: false, include_profile: true, daily_limit: 200,
      clients: { claude: true, codex: true }, expected_revision: current.external_agent.revision });
    const plugins = await fixture.read('settings/external-executor-plugins');
    await fixture.write('settings/external-executor-plugins', { expected_revision: plugins.revision,
      expected_client_settings_revision: plugins.client_settings_revision,
      plugins: Object.fromEntries(plugins.plugins.map(plugin => [plugin.id, { enabled: true }])) }, 'PUT');
    const fresh = await fixture.read('settings');
    await fixture.write('settings/external-proxy', { record_conversations: { claude: false, codex: false }, expected_revision: fresh.external_proxy.revision });
    fixture.requests.length = 0;
    return fixture.read('settings');
  };
  fixture.close = async () => {
    await fixture.settle();
    globalThis.fetch = previousFetch;
    await stopServer();
    credential = undefined;
  };
  return fixture;
}

export function delayedRequest() {
  let finish;
  const promise = new Promise(resolve => { finish = resolve; });
  const release = () => { delayed.delete(release); finish(); };
  delayed.add(release);
  return { promise, release };
}
