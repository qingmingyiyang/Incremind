import { execFile, spawn } from 'node:child_process';
import { once } from 'node:events';
import { promisify } from 'node:util';
import { resolve } from 'node:path';

const execute = promisify(execFile);
const fixtureRoot = resolve(process.cwd(), '../../tests/frontend/integration-settings');
function nativeRuntime() {
  const names = ['WSL_DISTRO', 'LINUX_NODE', 'LINUX_BROWSER', 'LINUX_WORK', 'PLAYWRIGHT_CORE'];
  const values = names.map(name => {
    const value = process.env['CHRIPTMAS_TEST_' + name];
    if (!value) throw new Error(`CHRIPTMAS_TEST_${name} is required; see integration-settings/README.md`);
    if (name !== 'WSL_DISTRO' && (!value.startsWith('/') || value === '/' || value === '/tmp' || value.startsWith('/tmp/'))) {
      throw new Error(`CHRIPTMAS_TEST_${name} must name an absolute Linux path outside /tmp`);
    }
    return value;
  });
  return values;
}
export async function nativeClipboard(origin, scenario) {
  const [distribution, node, browser, work, playwright] = nativeRuntime();
  const file = resolve(fixtureRoot, 'nativeClipboardBrowser.mjs');
  const { stdout } = await execute('wsl.exe', ['-d', distribution, '--exec', 'wslpath', '-u', file.replaceAll('\\', '/')], { timeout: 15000, windowsHide: true });
  const result = await execute('wsl.exe', ['-d', distribution, '--exec', node, stdout.trim(), scenario, origin, browser, work, playwright], { timeout: 90000, windowsHide: true });
  const line = result.stdout.split('\n').find(line => line.startsWith('K1_CLIPBOARD_RESULT:'));
  if (!line) throw new Error('Native clipboard browser did not return its isolation evidence');
  const evidence = JSON.parse(line.slice('K1_CLIPBOARD_RESULT:'.length));
  return evidence;
}

export async function nativeClipboardFixture(backendOrigin) {
  nativeRuntime();
  const child = spawn(process.execPath, [resolve(fixtureRoot, 'nativeClipboardServer.mjs'), backendOrigin], {
    windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'],
  });
  const closed = once(child, 'close');
  await new Promise((resolve, reject) => {
    let diagnostics = '';
    child.stdout.on('data', data => { if (data.toString().includes('K1_CLIPBOARD_SERVER_READY')) resolve(); });
    child.stderr.on('data', data => { diagnostics = (diagnostics + data).slice(-4000); });
    child.once('error', reject);
    child.once('exit', code => reject(new Error(`Native clipboard fixture exited ${code}: ${diagnostics}`)));
  });
  return { origin: 'http://127.0.0.1:8128', close: async () => {
    child.stdin.end();
    let timer;
    const graceful = await Promise.race([
      closed.then(() => true),
      new Promise(resolve => { timer = setTimeout(() => resolve(false), 20000); }),
    ]);
    clearTimeout(timer);
    if (!graceful) {
      child.kill();
      await closed;
      throw new Error('Native clipboard fixture graceful shutdown timed out');
    }
  } };
}
