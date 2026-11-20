import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { dirname, isAbsolute, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const repository = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const phase = process.argv.includes('--red') ? 'red' : process.argv.includes('--panels-only') ? 'panels' : 'green';
const samples = join(repository, 'work', 'first-use');
await mkdir(samples, { recursive: true });
const root = await mkdtemp(join(samples, 'run-'));
const output = resolve(process.env.CHRIPTMAS_Y8_OUTPUT || `${repository}/work/stage-y/Y8`);
const screenshots = resolve(process.env.CHRIPTMAS_Y8_SCREENSHOTS || `${repository}/work/qa/Y/Y8`);
await Promise.all([mkdir(output, { recursive: true }), mkdir(screenshots, { recursive: true }), mkdir(`${root}/temp`)]);
process.env.TEMP = `${root}/temp`;
process.env.TMP = `${root}/temp`;
const playwright = process.env.CHRIPTMAS_TEST_PLAYWRIGHT_CORE;
assert.ok(playwright && isAbsolute(playwright), '请提供 Playwright Core 入口的绝对路径');
const { chromium } = await import(pathToFileURL(playwright).href);
const processes = [];
let browser;
let backend;
const runId = new Date().toISOString().replaceAll(':', '-');
const report = { phase, runId, root, layouts: [], screenshots, modelAccess: 'isolated environment without model credentials' };
report.candidate = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: repository, encoding: 'utf8' }).trim();
report.observationScope = 'workbench first use after normal account login';
function start(command, args, cwd) {
  const child = spawn(command, args, { cwd, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
  child.diagnostics = '';
  for (const stream of [child.stdout, child.stderr]) stream.on('data', value => {
    child.diagnostics = (child.diagnostics + value).slice(-3000);
  });
  processes.push(child);
  return child;
}
async function ready(url, child) {
  const deadline = Date.now() + 180000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null || child.signalCode !== null) throw new Error(`验收服务退出 ${child.exitCode}: ${child.diagnostics}`);
    try { if ((await fetch(url, { signal: AbortSignal.timeout(2000) })).ok) return; } catch {}
    await new Promise(resolveWait => setTimeout(resolveWait, 500));
  }
  throw new Error('验收服务未在约定时间监听');
}
async function stop(child) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  const closed = once(child, 'close');
  child.stdin.end();
  if (child.spawnargs[0] === process.execPath) child.kill();
  let timer;
  await Promise.race([closed, new Promise(resolveWait => { timer = setTimeout(resolveWait, 20000); })]);
  clearTimeout(timer);
  if (child.exitCode === null && child.signalCode === null) {
    child.kill();
    report.cleanupFailure = true;
    throw new Error('验收服务没有正常关闭');
  }
}
async function api(page, path) {
  return page.evaluate(async path => {
    const { productFetch } = await import('/src/shared/api/deviceTransport.js');
    const response = await productFetch(path);
    if (!response.ok) throw new Error(`真实接口读取失败 ${response.status}`);
    return response.json();
  }, path);
}
function verify(layout, label, assertion) {
  try { assertion(); }
  catch (error) { layout.failures.push({ label, message: error.message }); }
}
async function measure(page, state, layout) {
  const value = await page.evaluate(async () => {
    const { countRestBudget } = await import('/src/shared/lib/restBudget.js');
    const main = document.querySelector('main[aria-label="工作台"]');
    if (!main) throw new Error('工作台不可见');
    const count = countRestBudget(main);
    const dialogs = [...document.querySelectorAll('[role="dialog"]')].filter(node => !main.contains(node));
    const heading = main.querySelector('h1');
    return { count, outsideDialogs: dialogs.length,
      overflow: document.documentElement.scrollWidth > innerWidth || document.body.scrollWidth > innerWidth,
      theme: document.documentElement.dataset.theme,
      heading: heading && { fontSize: getComputedStyle(heading).fontSize, fontWeight: getComputedStyle(heading).fontWeight },
      digits: [...main.querySelectorAll('[aria-label="导入结果"] [aria-label]')].map(node => ({
        name: node.getAttribute('aria-label'), text: node.textContent,
        fontSize: getComputedStyle(node).fontSize, fontWeight: getComputedStyle(node).fontWeight,
      })),
      controls: [...main.querySelectorAll('button,input,textarea,select,a[href]')].filter(node => node.getClientRects().length)
        .map(node => ({ name: node.getAttribute('aria-label') || node.textContent.trim(), fontSize: getComputedStyle(node).fontSize,
          left: node.getBoundingClientRect().left, right: node.getBoundingClientRect().right })),
    };
  });
  layout.states[state] = value;
  await page.screenshot({ path: `${screenshots}/${state}-${layout.width}-${layout.theme}.png` });
  verify(layout, `${state}:主题`, () => assert.equal(value.theme, layout.theme));
  verify(layout, `${state}:横向溢出`, () => assert.equal(value.overflow, false));
  verify(layout, `${state}:面板`, () => assert.equal(value.outsideDialogs, 0, '静止画面不能漏算外部面板'));
  verify(layout, `${state}:控件边界`, () => assert.ok(value.controls.every(control => control.left >= -0.5 && control.right <= layout.width + 0.5), '可见控件不得越出左右视口'));
  if (state === 'first-screen') {
    verify(layout, `${state}:字号`, () => assert.equal(value.heading?.fontSize, layout.width === 390 ? '30px' : '52px'));
    verify(layout, `${state}:字重`, () => assert.equal(value.heading?.fontWeight, '700'));
  }
  verify(layout, `${state}:控件预算`, () => assert.ok(value.count.actionable <= 8, `${state}: 控件 ${value.count.actionable}>8`));
  verify(layout, `${state}:文字预算`, () => assert.ok(value.count.chars <= 40, `${state}: 字数 ${value.count.chars}>40`));
}
async function measureImportPanel(page, layout) {
  await page.getByRole('dialog', { name: '导入技能', exact: true }).waitFor();
  await page.getByRole('dialog', { name: '导入技能', exact: true }).locator('[aria-label="导入结果"]').waitFor();
  const value = await page.evaluate(async () => {
    const { countRestBudget } = await import('/src/shared/lib/restBudget.js');
    const main = document.querySelector('main[aria-label="工作台"]');
    const workspace = main.closest('.workbench-layout');
    const panel = workspace.querySelector('[role="dialog"]');
    const prior = document.activeElement;
    const focusedInside = panel.contains(prior);
    const focusEscapes = [], hitTargets = [];
    for (const control of main.querySelectorAll('button,input,textarea,select,a[href],[tabindex]')) {
      control.focus();
      if (document.activeElement === control) focusEscapes.push(control.getAttribute('aria-label') || control.textContent.trim());
      const rect = control.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
        if (hit && (control === hit || control.contains(hit))) hitTargets.push(control.getAttribute('aria-label') || control.textContent.trim());
      }
    }
    prior?.focus();
    return { count: countRestBudget(workspace), panelCount: countRestBudget(panel), focusedInside, focusEscapes, hitTargets,
      main: { visibility: getComputedStyle(main).visibility, inert: main.inert,
        ariaHidden: main.getAttribute('aria-hidden'), width: main.getBoundingClientRect().width },
      panel: { left: panel.getBoundingClientRect().left, right: panel.getBoundingClientRect().right },
      controlFonts: [...panel.querySelectorAll('button,input,select')].map(node => getComputedStyle(node).fontSize),
      overflow: document.documentElement.scrollWidth > innerWidth || document.body.scrollWidth > innerWidth };
  });
  const cdp = await page.context().newCDPSession(page);
  try {
    const { root: document } = await cdp.send('DOM.getDocument');
    const { nodeId } = await cdp.send('DOM.querySelector', { nodeId: document.nodeId, selector: 'main[aria-label="工作台"]' });
    const { node } = await cdp.send('DOM.describeNode', { nodeId, depth: -1, pierce: true });
    const background = new Set();
    function collect(node) {
      background.add(node.backendNodeId);
      for (const child of [...(node.children ?? []), ...(node.shadowRoots ?? [])]) collect(child);
    }
    collect(node);
    const tree = await cdp.send('Accessibility.getFullAXTree');
    value.exposedBackground = tree.nodes.filter(node => !node.ignored && background.has(node.backendDOMNodeId))
      .map(node => ({ role: node.role?.value, name: node.name?.value }));
  } finally { await cdp.detach(); }
  await page.keyboard.press('Tab');
  value.tabStayedInside = await page.getByRole('dialog', { name: '导入技能', exact: true }).evaluate(panel => panel.contains(document.activeElement));
  await page.keyboard.press('Shift+Tab');
  layout.importPanel = value;
  await mkdir(`${screenshots}/panels`, { recursive: true });
  await page.screenshot({ path: `${screenshots}/panels/import-${layout.width}-${layout.theme}.png` });
  verify(layout, '导入面板:背景隐藏', () => assert.equal(value.main.visibility, 'hidden'));
  verify(layout, '导入面板:背景不可聚焦', () => assert.deepEqual(value.focusEscapes, []));
  verify(layout, '导入面板:背景不可命中', () => assert.deepEqual(value.hitTargets, []));
  verify(layout, '导入面板:原生辅助访问隐藏', () => assert.deepEqual(value.exposedBackground, []));
  verify(layout, '导入面板:初始焦点', () => assert.equal(value.focusedInside, true));
  verify(layout, '导入面板:Tab焦点', () => assert.equal(value.tabStayedInside, true));
  verify(layout, '导入面板:保留布局', () => assert.ok(value.main.width > 0));
  verify(layout, '导入面板:控件预算', () => assert.ok(value.count.actionable <= 8));
  verify(layout, '导入面板:文字预算', () => assert.ok(value.count.chars <= 40));
  verify(layout, '导入面板:边界', () => assert.ok(value.panel.left >= 0 && value.panel.right <= layout.width + 0.5));
  verify(layout, '导入面板:横向溢出', () => assert.equal(value.overflow, false));
}
async function open(context, index, layout, path) {
  const page = await context.newPage();
  const started = Date.now();
  const steps = [];
  await page.goto('http://127.0.0.1:8165/');
  await page.getByRole('textbox', { name: '账号', exact: true }).fill(`y8-${index}`);
  steps.push({ label: '输入账号', kind: 'text-entry' });
  await page.getByLabel('密码', { exact: true }).fill('Y8-isolated-sample-password');
  steps.push({ label: '输入密码', kind: 'text-entry' });
  await page.getByRole('button', { name: '登录', exact: true }).click();
  steps.push({ label: '登录', kind: 'click' });
  await page.getByRole('main', { name: '工作台' }).waitFor({ timeout: 90000 });
  assert.equal((await api(page, '/api/v2/settings')).model.generation.configured, false);
  (layout.login ??= {})[path] = { actions: steps.length, steps, pageOpenAndLoginMs: Date.now() - started };
  return page;
}
async function step(layout, path, label, kind, action) {
  await action();
  (layout.steps[path] ??= []).push({ label, kind });
}
function observe(page, layout) {
  page.on('pageerror', error => layout.errors.push(error.message));
  page.on('console', message => { if (message.type() === 'error') layout.errors.push(message.text()); });
  page.on('response', response => { if (response.status() >= 400) layout.resourceErrors.push({ path: new URL(response.url()).pathname, status: response.status() }); });
}
try {
  const vite = start(process.execPath, [`${repository}/src/frontend/node_modules/vite/bin/vite.js`, '--config',
    `${dirname(fileURLToPath(import.meta.url))}/vite.config.mjs`], `${repository}/src/frontend`);
  await ready('http://127.0.0.1:8165/', vite);
  browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true });
  for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    for (const theme of ['light', 'dark']) {
      const layout = { ...viewport, theme, states: {}, errors: [], resourceErrors: [], steps: {}, failures: [] };
      report.layouts.push(layout);
      if (backend) await stop(backend);
      layout.root = await mkdtemp(`${root}/space-`);
      const backendStarted = Date.now();
      backend = start(`${repository}/.venv/Scripts/python.exe`, [`${dirname(fileURLToPath(import.meta.url))}/server.py`, layout.root], repository);
      await ready('http://127.0.0.1:8164/api/health', backend);
      layout.backendStartWaitMs = Date.now() - backendStarted;
      const context = await browser.newContext({ viewport, colorScheme: theme, deviceScaleFactor: 1 });
      try {
        const page = await open(context, 0, layout, 'import');
        observe(page, layout);
        const importButton = page.getByRole('button', { name: '导入技能', exact: true });
        await page.getByRole('button', { name: '放一篇示例', exact: true }).waitFor();
        assert.equal(await importButton.count(), 1, '首次首页必须提供导入技能');
        if (phase === 'red') break;
        if (phase !== 'panels') await measure(page, 'first-screen', layout);
        await step(layout, 'import', '打开导入技能', 'click', () => importButton.click());
        await measureImportPanel(page, layout);
        if (phase === 'panels') {
          await page.getByRole('dialog', { name: '导入技能', exact: true }).getByRole('button', { name: '关闭', exact: true }).click();
          await page.evaluate(() => new Promise(resolveFrame => requestAnimationFrame(() => requestAnimationFrame(resolveFrame))));
          layout.backgroundRestored = await page.locator('main[aria-label="工作台"]').evaluate(main => getComputedStyle(main).visibility);
          verify(layout, '导入面板:关闭后背景恢复', () => assert.equal(layout.backgroundRestored, 'visible'));
          layout.focusRestored = await page.getByRole('button', { name: '导入技能', exact: true }).evaluate(button => button === document.activeElement);
          layout.activeAfterClose = await page.evaluate(() => ({ tag: document.activeElement?.tagName,
            label: document.activeElement?.getAttribute('aria-label') }));
          verify(layout, '导入面板:关闭后焦点恢复', () => assert.equal(layout.focusRestored, true));
          verify(layout, '控制台', () => assert.deepEqual(layout.errors, []));
          verify(layout, '资源', () => assert.deepEqual(layout.resourceErrors, []));
          continue;
        }
        const sample = `${root}/skills/existing-method/SKILL.md`;
        await mkdir(dirname(sample), { recursive: true });
        const importedBody = '---\nname: existing-method\ndescription: 核对工作方法时使用\n---\n保留原始依据，核对后再行动。\n';
        await writeFile(sample, importedBody);
        await step(layout, 'import', '选择自建技能目录', 'file-selection', () => page.getByLabel('选择技能目录', { exact: true }).setInputFiles(`${root}/skills`));
        await page.locator('[aria-label="导入结果"]').first().waitFor();
        await page.getByRole('dialog', { name: '导入技能', exact: true }).waitFor({ state: 'hidden' });
        const counts = await api(page, '/api/v2/skill-imports');
        assert.deepEqual(counts.counts, { total: 1, duplicates: 0, conflicts: 0, single_side: 1 });
        assert.deepEqual(await readFile(sample), Buffer.from(importedBody));
        assert.equal((await api(page, '/api/v2/library/sources?project_id=default')).items.length, 0);
        await page.reload();
        await page.locator('[aria-label="导入结果"]').first().waitFor();
        assert.equal(await page.getByRole('button', { name: '导入技能', exact: true }).count(), 0);
        for (const label of ['共有 1', '两边重复 0', '同名不同 0', '只在一边 1']) {
          assert.equal(await page.locator(`[aria-label="${label}"]`).count(), 1);
        }
        layout.importReentered = true;
        await measure(page, 'after-import', layout);
        layout.importFirstResult = { loginActions: layout.login.import.actions, contentActions: layout.steps.import.length,
          totalActions: layout.login.import.actions + layout.steps.import.length,
          clicks: layout.steps.import.filter(value => value.kind === 'click').length, result: '导入四个数字' };
        const sync = page.getByRole('button', { name: '同步', exact: true });
        await step(layout, 'import', '打开同步设置', 'click', () => sync.click());
        await page.getByRole('button', { name: '同步配对', exact: true }).waitFor();
      } catch (error) {
        if (phase === 'red') throw error;
        layout.failures.push({ label: '首次首页与导入路径', message: error.message });
      } finally { await context.close(); }
      const sampleContext = await browser.newContext({ viewport, colorScheme: theme, deviceScaleFactor: 1 });
      try {
        const page = await open(sampleContext, 1, layout, 'sample');
        observe(page, layout);
        await step(layout, 'sample', '放一篇示例', 'click', () => page.getByRole('button', { name: '放一篇示例', exact: true }).click());
        await page.getByRole('button', { name: '接入并开始整理', exact: true }).waitFor({ timeout: 90000 });
        await measure(page, 'after-sample', layout);
        const threads = await api(page, '/api/v2/workbench/threads?project_id=default');
        const thread = await api(page, `/api/v2/workbench/threads/${threads.items[0].id}?project_id=default`);
        const memory = thread.turns[0].receipt.remember;
        const source = await api(page, `/api/workspace/v1/items/${memory.item_id}/source?project_id=default`);
        assert.equal(source.text.trim(), (await readFile(`${repository}/samples/agent-methods.md`, 'utf8')).trim());
        const input = page.getByRole('textbox', { name: '输入', exact: true });
        await step(layout, 'ask', '打开动作菜单', 'text-entry', () => input.fill('/'));
        await step(layout, 'ask', '选择提问', 'click', () => page.getByRole('menuitem', { name: /问.*从记忆里找/ }).click());
        await step(layout, 'ask', '输入首个问题', 'text-entry', () => input.fill('这篇示例讲了哪些工作方法？'));
        await step(layout, 'ask', '发送提问', 'click', () => page.getByRole('button', { name: '发送', exact: true }).click());
        const ask = page.getByRole('region', { name: '问', exact: true });
        await ask.waitFor({ timeout: 90000 });
        assert.equal(await ask.getByRole('button', { name: '纠正分段', exact: true }).count(), 0);
        const article = ask.locator('..');
        await step(layout, 'ask', '打开更多', 'click', () => article.getByRole('button', { name: '更多', exact: true }).click());
        await step(layout, 'ask', '打开纠正分段', 'click', () => article.getByRole('menuitem', { name: '纠正分段', exact: true }).click());
        await page.getByRole('dialog', { name: '纠正分段', exact: true }).waitFor();
        layout.sampleFirstResult = { loginActions: layout.login.sample.actions, contentActions: layout.steps.sample.length,
          totalActions: layout.login.sample.actions + layout.steps.sample.length,
          clicks: layout.steps.sample.filter(value => value.kind === 'click').length,
          result: '原件保存及模型接入表单', correctionReachable: true };
      } catch (error) {
        layout.failures.push({ label: '示例与首次提问路径', message: error.message });
      } finally { await sampleContext.close(); }
      verify(layout, '控制台', () => assert.deepEqual(layout.errors, []));
      verify(layout, '资源', () => assert.deepEqual(layout.resourceErrors, []));
    }
    if (phase === 'red') break;
  }
  report.passed = report.layouts.every(layout => !layout.failures.length);
  if (!report.passed) {
    report.failure = `${report.layouts.reduce((count, layout) => count + layout.failures.length, 0)} 项实际验收失败，见逐布局结果`;
    process.exitCode = 1;
  }
} catch (error) {
  report.passed = false;
  report.failure = error.message;
  process.exitCode = 1;
} finally {
  if (browser) await browser.close();
  for (const child of processes.reverse()) {
    try { await stop(child); } catch { report.cleanupFailure = true; }
  }
  if (report.cleanupFailure) { report.passed = false; report.failure ??= '验收服务没有正常关闭'; process.exitCode = 1; }
  await writeFile(`${output}/browser-${phase}-${runId}.json`, JSON.stringify(report, null, 2));
  await writeFile(`${output}/browser-${phase}.json`, JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ phase, passed: report.passed, failure: report.failure, layouts: report.layouts.length, root }));
}
