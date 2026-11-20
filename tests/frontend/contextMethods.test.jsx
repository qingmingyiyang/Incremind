import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdirSync, mkdtempSync } from 'node:fs';
import { createServer } from 'node:net';
import path from 'node:path';
import { ContextPanel } from '@src/features/workbench/ContextPanel';

const repository = path.resolve(process.cwd(), '../..');
const original = globalThis.electronAPI;
let server, base;
async function read(turn) {
  const response = await fetch(`${base}/test/state/${turn}`);
  expect(response.status).toBe(200);
  return response.json();
}
beforeAll(async () => {
  const listener = createServer().listen(0, '127.0.0.1');
  await once(listener, 'listening');
  const { port } = listener.address();
  await new Promise(resolve => listener.close(resolve));
  mkdirSync(path.join(repository, 'work'), { recursive: true });
  const root = mkdtempSync(path.join(repository, 'work/CTX-'));
  base = `http://127.0.0.1:${port}`;
  server = spawn(path.join(repository, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'),
    [path.join(repository, 'tests/frontend/integration-context/server.py'), root, String(port)], {
      cwd: repository, windowsHide: true, env: { ...process.env, CHRIPTMAS_APP_ROOT: root, PYTHONPATH: path.join(repository, 'src') },
    });
  let output = '';
  for (const stream of [server.stdout, server.stderr]) stream.on('data', value => { output += value; });
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline && server.exitCode === null) {
    try {
      if ((await fetch(`${base}/test/state/turn-ask`, { signal: AbortSignal.timeout(1000) })).ok) {
        globalThis.electronAPI = { backendBaseUrl: base };
        return;
      }
    } catch { /* 等待自建样例服务 */ }
    await new Promise(resolve => setTimeout(resolve, 150));
  }
  throw new Error(`上下文真实服务启动未完成 ${output}`);
}, 100_000);
afterEach(cleanup);
afterAll(async () => {
  globalThis.electronAPI = original;
  if (server?.exitCode === null) {
    const exited = once(server, 'exit');
    try { await fetch(`${base}/test/release`, { method: 'POST' }); }
    finally { server.stdin.end(); await exited; }
  }
});
const strike = () => screen.getByRole('button', { name: '划掉 留出换货余地' });
const entryRow = () => within(screen.getByLabelText('条目')).getByText('留出换货余地').closest('.ui-row');
async function panel(turn, kind) {
  const value = await read(turn);
  const view = render(<ContextPanel kind={kind} receipt={value.receipt}/>);
  fireEvent.click(screen.getByText('条目'));
  await waitFor(() => expect(strike()).toBeEnabled());
  return { ...value, view };
}

it.each(['ask', 'do'])('marks methods and persists a strike without mutating the %s receipt', async kind => {
  const turn = `turn-${kind}`, { receipt } = await panel(turn, kind);
  expect(screen.getByText('补')).toHaveClass('context-item-layer');
  fireEvent.click(strike());
  await waitFor(async () => expect((await read(turn)).feedback.some(item => item.turn_id === turn)).toBe(true));
  await waitFor(() => expect(strike()).toBeDisabled());
  expect(entryRow()).toHaveClass('context-item-struck');
  const stored = await read(turn);
  expect(stored.requests.filter(item => item.method === 'GET' && item.path.includes(turn))).toHaveLength(1);
  expect(stored.requests.find(item => item.method === 'POST' && item.path.includes(turn)).body).toEqual({
    project_id: 'alpha', object_kind: 'recognition', object_id: `method-${kind}`, object_revision: 2, expected_revision: 0 });
  expect(stored.receipt).toEqual(receipt);
  expect(stored.feedback.find(item => item.turn_id === turn)).toMatchObject({
    project_id: 'alpha', object_kind: 'recognition', object_id: `method-${kind}`, object_revision: 2, action: 'strike' });
});

it('restores a persisted strike when reopening context', async () => {
  const turn = 'turn-reopen', { view, receipt } = await panel(turn);
  fireEvent.click(strike());
  await waitFor(async () => expect((await read(turn)).feedback.some(item => item.turn_id === turn)).toBe(true));
  view.unmount();
  render(<ContextPanel receipt={receipt}/>);
  fireEvent.click(screen.getByText('条目'));
  await waitFor(() => expect(entryRow()).toHaveClass('context-item-struck'));
  expect(strike()).toBeDisabled();
});

it('ignores a late strike after changing the turn', async () => {
  const { view } = await panel('turn-late');
  fireEvent.click(strike());
  await waitFor(async () => expect((await read('turn-late')).requests.some(item => item.path.includes('turn-late') && item.method === 'POST')).toBe(true));
  const next = await read('turn-next');
  view.rerender(<ContextPanel receipt={next.receipt}/>);
  const released = await fetch(`${base}/test/release`, { method: 'POST' });
  expect(released.status).toBe(200);
  await waitFor(async () => expect((await read('turn-late')).feedback.some(item => item.turn_id === 'turn-late')).toBe(true));
  await waitFor(() => expect(strike()).toBeEnabled());
  expect(entryRow()).not.toHaveClass('context-item-struck');
  expect((await read('turn-next')).feedback.filter(item => item.turn_id === 'turn-next')).toEqual([]);
});
