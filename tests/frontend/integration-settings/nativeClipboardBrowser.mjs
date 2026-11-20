import assert from 'node:assert/strict';
import { randomBytes, randomInt } from 'node:crypto';
import { spawn, execFileSync } from 'node:child_process';
import { access, mkdir, mkdtemp } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';

const [scenario, windowsOrigin, executablePath, workRoot, playwrightEntry] = process.argv.slice(2);
assert.ok(workRoot?.startsWith('/') && workRoot !== '/' && workRoot !== '/tmp' && !workRoot.startsWith('/tmp/'), 'A dedicated Linux work directory is required');
await access(executablePath);
const { chromium } = await import(pathToFileURL(playwrightEntry).href);
const gateway = execFileSync('ip', ['route', 'show', 'default'], { encoding: 'utf8' }).split(/\s+/)[2];
const origin = new URL(windowsOrigin);
origin.hostname = gateway;
await mkdir(workRoot, { recursive: true });
const runtime = await mkdtemp(workRoot + '/runtime-');
process.env.TMPDIR = runtime;
const env = { ...process.env, TMPDIR: runtime, XDG_RUNTIME_DIR: runtime, XDG_SESSION_TYPE: 'x11' };
delete env.WAYLAND_DISPLAY;
delete env.DISPLAY;
delete env.PULSE_SERVER;
const children = [];
const clip = (display, input) => execFileSync('xclip', ['-selection', 'clipboard', input === undefined ? '-o' : '-i'], {
  env: { ...env, DISPLAY: display }, input, encoding: 'utf8', timeout: 10000,
  stdio: input === undefined ? ['ignore', 'pipe', 'pipe'] : ['pipe', 'ignore', 'ignore'],
});
async function display() {
  // 私有授权的独立 X display 避开 WSLg 的共享显示连接。
  const number = randomInt(1000, 20000);
  const authority = runtime + '/authority';
  execFileSync('xauth', ['-f', authority, '-q'], {
    input: `add 127.0.0.1:${number} . ${randomBytes(16).toString('hex')}\n`, stdio: ['pipe', 'ignore', 'ignore'],
  });
  env.XAUTHORITY = authority;
  const child = spawn('Xvfb', [':' + number, '-displayfd', '1', '-screen', '0', '1440x900x24', '-nolock', '-nolisten', 'unix', '-listen', 'tcp', '-auth', authority], { env, stdio: ['ignore', 'pipe', 'ignore'] });
  children.push(child);
  return new Promise((resolve, reject) => {
    child.stdout.once('data', data => resolve('127.0.0.1:' + data.toString().trim()));
    child.once('error', reject);
    child.once('exit', code => reject(new Error('Private Xvfb exited ' + code)));
  });
}
let browser;
try {
  const target = await display();
  const control = await display();
  clip(control, 'K1-control-display-private-sample');
  clip(target, 'K1-native-before-operation');
  browser = await chromium.launch({ executablePath, headless: false, env: { ...env, DISPLAY: target },
    args: ['--no-sandbox', '--ozone-platform=x11', '--unsafely-treat-insecure-origin-as-secure=' + origin.origin] });
  const context = await browser.newContext({ permissions: ['clipboard-read', 'clipboard-write'] });
  const page = await context.newPage();
  const negative = ['pending', 'unmount', 'foreign'].includes(scenario);
  let releaseRead;
  let observedRead;
  let holding = false;
  const held = new Promise(resolve => { releaseRead = resolve; });
  const observed = new Promise(resolve => { observedRead = resolve; });
  if (negative) await page.route('**/external-agent/connection?*', async route => {
    if (scenario === 'foreign') {
      const url = new URL(route.request().url());
      url.searchParams.set('project_id', 'beta');
      await route.continue({ url: url.href });
    } else {
      if (!holding) { holding = true; observedRead(); await held; }
      await route.continue();
    }
  });
  const debuggerSession = await context.newCDPSession(page);
  const applicationScripts = [];
  debuggerSession.on('Debugger.scriptParsed', script => {
    if (script.url.includes('/features/settings/ExternalAgentSettings.jsx')) applicationScripts.push(script);
  });
  await debuggerSession.send('Debugger.enable');
  const errors = [];
  page.on('pageerror', error => { errors.push(error.message); console.error(error.message); });
  page.on('console', message => { if (message.type() === 'error') { errors.push(message.text()); console.error(message.text()); } });
  const file = fileURLToPath(new URL('./clipboardFixture.html', import.meta.url));
  const windowsFile = execFileSync('wslpath', ['-w', file], { encoding: 'utf8' }).trim().replaceAll('\\', '/');
  await page.goto(origin.origin + '/@fs/' + windowsFile);
  await page.getByRole('article', { name: 'Claude Code接入', exact: true }).waitFor();
  assert.equal(applicationScripts.length, 1);
  const scriptId = applicationScripts[0].scriptId;
  const { scriptSource } = await debuggerSession.send('Debugger.getScriptSource', { scriptId });
  const lineNumber = scriptSource.split('\n').findIndex(line => line.includes('await navigator.clipboard.writeText(text)'));
  assert.ok(lineNumber >= 0);
  const { breakpointId } = await debuggerSession.send('Debugger.setBreakpoint', { location: { scriptId, lineNumber } });
  let nativeWriteAttempts = 0;
  // 浏览器调试协议观察真实调用次数，原生剪贴板方法保持原状。
  debuggerSession.on('Debugger.paused', async event => {
    if (event.hitBreakpoints.includes(breakpointId)) nativeWriteAttempts += 1;
    await debuggerSession.send('Debugger.resume');
  });
  if (!negative) await page.getByRole('button', { name: '复制Claude Code命令', exact: true }).waitFor();
  const metadata = negative ? null : await page.evaluate(async () => (await fetch('/api/v2/settings/external-agent/connection?project_id=alpha')).json());
  const connectionWrites = [];
  page.on('request', request => { if (request.method() !== 'GET') connectionWrites.push(request.url()); });
  const cdp = await browser.newBrowserCDPSession();
  const { browserContextIds } = await cdp.send('Target.getBrowserContexts');
  assert.equal(browserContextIds.length, 1);
  const permission = setting => cdp.send('Browser.setPermission', { permission: { name: 'clipboard-write' }, setting, origin: origin.origin, browserContextId: browserContextIds[0] });
  const read = () => page.evaluate(() => navigator.clipboard.readText());
  const copied = async (button, text) => {
    await page.getByRole('button', { name: button, exact: true }).click();
    await page.getByRole('button', { name: button, exact: true }).filter({ hasText: '已复制' }).waitFor();
    assert.equal(await read(), text);
    assert.equal(clip(target), text);
  };
  if (negative) {
    if (scenario === 'foreign') {
      await page.getByRole('alert').filter({ hasText: '指引未读取' }).waitFor();
      assert.equal(await page.getByRole('region', { name: 'Claude Code连接说明', exact: true }).getByRole('button', { name: /复制/ }).count(), 0);
    } else {
      await observed;
      assert.equal(await page.getByRole('region', { name: 'Claude Code连接说明', exact: true }).getByRole('button', { name: /复制/ }).count(), 0);
      if (scenario === 'unmount') await page.evaluate(() => window.unmountPage());
      releaseRead();
      if (scenario === 'pending') await page.getByRole('button', { name: '复制Claude Code命令', exact: true }).waitFor();
      else {
        await page.waitForLoadState('networkidle');
        assert.equal(await page.getByRole('button', { name: /复制/ }).count(), 0);
      }
    }
    assert.equal(nativeWriteAttempts, 0);
    assert.equal(clip(target), 'K1-native-before-operation');
  } else if (scenario === 'commands') {
    await copied('复制Claude Code命令', metadata.commands.claude);
    await copied('复制说明', metadata.instructions);
    await page.getByRole('article', { name: 'Codex接入', exact: true }).getByRole('button', { name: '连接说明', exact: true }).click();
    await copied('复制Codex命令', metadata.commands.codex);
    assert.equal(await page.getByRole('button', { name: '复制快照', exact: true }).isDisabled(), true);
    assert.equal(nativeWriteAttempts, 3);
  } else if (scenario === 'retry') {
    await permission('denied');
    assert.equal(await page.evaluate(async () => (await navigator.permissions.query({ name: 'clipboard-write' })).state), 'denied');
    await page.getByRole('button', { name: '复制Claude Code命令', exact: true }).click();
    await page.getByRole('alert').filter({ hasText: '复制未完成 · 重试' }).waitFor();
    assert.doesNotMatch(await page.locator('body').innerText(), /NotAllowedError|Write permission denied/);
    assert.equal(clip(target), 'K1-native-before-operation');
    await permission('granted');
    await copied('复制Claude Code命令', metadata.commands.claude);
    assert.equal(await page.getByRole('alert').count(), 0);
    assert.equal(nativeWriteAttempts, 2);
  } else {
    assert.ok(scenario === 'resolve' || scenario === 'reject');
    if (scenario === 'reject') {
      await permission('denied');
      assert.equal(await page.evaluate(async () => (await navigator.permissions.query({ name: 'clipboard-write' })).state), 'denied');
    }
    await page.evaluate(() => {
      // 在原生复制的异步反馈之前切换项目。
      document.querySelector('[aria-label="复制Claude Code命令"]').click();
      window.showProject('beta');
    });
    await page.getByRole('button', { name: '复制Claude Code命令', exact: true }).waitFor();
    const current = await page.evaluate(async () => (await fetch('/api/v2/settings/external-agent/connection?project_id=beta')).json());
    await page.getByText(current.instructions, { exact: true }).waitFor();
    assert.equal(await page.getByText(metadata.instructions, { exact: true }).count(), 0);
    assert.equal(await page.getByText('已复制', { exact: true }).count(), 0);
    assert.equal(await page.getByRole('alert').count(), 0);
    if (scenario === 'resolve') assert.equal(await read(), metadata.commands.claude);
    else assert.equal(clip(target), 'K1-native-before-operation');
    assert.equal(nativeWriteAttempts, 1);
  }
  assert.deepEqual(connectionWrites, []);
  assert.deepEqual(errors, []);
  assert.equal(clip(control), 'K1-control-display-private-sample');
  console.log('K1_CLIPBOARD_RESULT:' + JSON.stringify({ scenario, nativeClipboard: true, nativeWriteAttempts, controlClipboardUnchanged: true, windowsClipboardAccessed: false }));
} finally {
  await browser?.close();
  for (const child of children.reverse()) child.kill('SIGTERM');
}
