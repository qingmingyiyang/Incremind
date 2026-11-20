import { afterEach, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { SkillSyncSettings, pairingCommand } from '@src/features/settings/SkillSyncSettings';

afterEach(cleanup);

it('derives the sync command from the pairing link and preserves its server origin', () => {
  expect(pairingCommand('https://memory.example.com/pair#code=qa_code-1')).toEqual({
    code: 'qa_code-1',
    command: 'apps\\sync\\incremind-sync.cmd pair --server https://memory.example.com --code qa_code-1',
  });
});

it('keeps an explicit local port in the command', () => {
  expect(pairingCommand('http://127.0.0.1:8001/pair#code=sample_code').command)
    .toContain('--server http://127.0.0.1:8001 --code sample_code');
});

it.each([
  'https://memory.example.com/pair',
  'https://memory.example.com/pair#code=a%20%26%20b',
  'https://account:password@memory.example.com/pair#code=sample',
  'javascript:alert(1)#code=sample',
])('rejects pairing links that cannot form a valid command', (url) => {
  expect(() => pairingCommand(url)).toThrow();
});

it('keeps the pairing detail collapsed for an unpaired account', () => {
  render(<SkillSyncSettings projectId="alpha" value={{ devices: [] }}/>);
  expect(screen.getByRole('button', { name: '同步', exact: true })).toHaveAttribute('aria-expanded', 'false');
  expect(screen.getByText('未配对')).toBeInTheDocument();
  expect(screen.queryByRole('textbox', { name: '同步配对命令' })).toBeNull();
});

it('shows the projected device names and preserves an unknown sync time', () => {
  render(<SkillSyncSettings projectId="alpha" value={{ devices: [
    { device_id: 'computer-one', name: '同步测试电脑', last_sync_at: null, result: null },
    { device_id: 'computer-two', name: '第二台测试电脑', last_sync_at: '2026-11-18T09:00:00Z', result: 'synced' },
    { device_id: 'computer-three', name: '有冲突的测试电脑', last_sync_at: '2026-11-18T10:00:00Z', result: 'conflict' },
  ] }}/>);
  expect(screen.getByText('同步测试电脑')).toBeInTheDocument();
  expect(screen.getByText('第二台测试电脑')).toBeInTheDocument();
  expect(screen.getByText('尚未同步')).toBeInTheDocument();
  expect(screen.getByText('冲突')).toBeInTheDocument();
  expect(screen.getByTitle('2026-11-18T09:00:00Z')).toHaveAttribute('dateTime', '2026-11-18T09:00:00Z');
});
