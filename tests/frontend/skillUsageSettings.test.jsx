import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import * as sync from '@src/features/settings/SkillSyncSettings';

afterEach(cleanup);
const Preference = props => sync.SkillUsageSwitch(props);

it('keeps an unread preference disabled rather than permitting a guessed setting', () => {
  render(<Preference pending/>);
  expect(screen.getByRole('switch', { name: '读取使用记录' })).toBeDisabled();
  expect(screen.getByRole('status')).toHaveTextContent('读取中');
});

it('shows the actual default preference as an available off switch', () => {
  render(<Preference value={{ revision: 0, usage_enabled: false }}/>);
  expect(screen.getByRole('switch', { name: '读取使用记录' })).not.toBeChecked();
  expect(screen.getByRole('switch', { name: '读取使用记录' })).toBeEnabled();
});

it('preserves the saved on value and disables repeat writes while saving', () => {
  render(<Preference value={{ revision: 4, usage_enabled: true }} saving/>);
  expect(screen.getByRole('switch', { name: '读取使用记录' })).toBeChecked();
  expect(screen.getByRole('switch', { name: '读取使用记录' })).toBeDisabled();
});

it('requires a fresh read after a conflict without offering a stale revision write', () => {
  render(<Preference error="设置已变化 · 刷新"/>);
  expect(screen.getByRole('alert')).toHaveTextContent('设置已变化');
  expect(screen.getByRole('button', { name: '刷新', exact: true })).toBeEnabled();
  expect(screen.getByRole('switch', { name: '读取使用记录' })).toBeDisabled();
});
