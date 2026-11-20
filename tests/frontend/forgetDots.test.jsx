import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdirSync, mkdtempSync } from 'node:fs';
import path from 'node:path';
import { Library } from '@src/features/library/Library';

const repo = path.resolve(process.cwd(), '../..');
const originalElectron = globalThis.electronAPI;
const originalFetch = globalThis.fetch;
let server, samples;
beforeAll(async () => {
  mkdirSync(path.join(repo, 'work'), { recursive: true });
  const root = mkdtempSync(path.join(repo, 'work/forget-ui-'));
  server = spawn(path.join(repo, '.venv/Scripts/python.exe'),
    [path.join(repo, 'tests/frontend/forgetting_http_server.py'), root], {
      cwd: repo, windowsHide: true, env: { ...process.env, CHRIPTMAS_APP_ROOT: root,
        PYTHONPATH: path.join(repo, 'src') }, stdio: ['pipe', 'pipe', 'pipe'],
    });
  let diagnostics = '', output = '';
  server.stderr.on('data', chunk => { diagnostics = (diagnostics + String(chunk)).slice(-5000); });
  const ready = new Promise((resolve, reject) => {
    server.on('error', reject);
    server.once('exit', code => reject(new Error('forget_ui_start_failed:' + code + ':' + diagnostics)));
    server.stdout.on('data', chunk => {
      output += String(chunk);
      const lines = output.split('\n'); output = lines.pop();
      for (const line of lines) if (line.startsWith('READY:')) resolve(JSON.parse(line.slice(6)));
    });
  });
  const value = await ready;
  samples = value.samples;
  expect(path.resolve(value.root)).toBe(path.resolve(root));
  expect(samples.recognition_bodies_unchanged).toBe(true);
  expect(samples.preferences.auto).toMatchObject({ state: 'forgotten', by: 'auto' });
  expect(samples.preferences.cooled).toMatchObject({ state: 'cooled', by: 'auto' });
  expect(samples.preferences.manual).toMatchObject({ state: 'forgotten', by: 'user' });
  expect(samples.preferences.legacy).toMatchObject({ state: 'forgotten' });
  expect(samples.preferences.legacy).not.toHaveProperty('by');
  expect(samples.archived_document).toBe('archived');
  globalThis.electronAPI = { backendBaseUrl: value.origin };
}, 180000);
afterEach(() => { cleanup(); expect(globalThis.fetch).toBe(originalFetch); });
afterAll(async () => {
  globalThis.electronAPI = originalElectron;
  if (server && server.exitCode === null) {
    const closed = once(server, 'exit'); server.stdin.end(); await closed;
    expect(server.exitCode).toBe(0);
  }
});

it('distinguishes automatic and manual forgetting and cooling in real library rows', async () => {
  render(<Library projectId="forget-ui" projects={[{id:'forget-ui',name:'项目',scenes:[]}]}/>);
  const dot = async text => within((await screen.findByRole('button', {name:text})).closest('.ui-row')).getByRole('img');
  expect(await dot('淡忘认识')).toHaveAttribute('data-state', 'cooled');
  fireEvent.click(screen.getByRole('button', { name: '已遗忘 3' }));
  expect(await dot('自动认识')).toHaveAttribute('data-state', 'forgotten');
  expect(await dot('手动认识')).toHaveAttribute('data-state', 'forgotten-user');
  expect(await dot('历史认识')).toHaveAttribute('data-state', 'forgotten-user');
  expect((await dot('手动认识')).closest('.ui-row')).toHaveClass('ui-row-forgotten');
});

it('shows manually forgotten drafts with the solid state point', async () => {
  render(<Library projectId="draft-ui" projects={[{id:'draft-ui',name:'项目',scenes:[]}]}/>);
  fireEvent.click(await screen.findByRole('button', {name:'整理稿 —'}));
  expect(await screen.findByRole('button', {name:'整理稿 1'})).toHaveAttribute('aria-pressed', 'true');
  const row = (await screen.findByRole('button', {name:'整理稿正文'})).closest('.ui-row');
  expect(within(row).getByRole('img')).toHaveAttribute('data-state', 'forgotten-user');
  expect(row).toHaveClass('ui-row-forgotten');
});
