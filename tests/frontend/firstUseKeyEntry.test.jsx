import { afterEach, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { ModelConnectionForm, PROVIDER_PRESETS } from '@src/features/settings/ProviderConnections';

afterEach(cleanup);

const row = { revision: 0, base_url: '', model: '', configured: false,
  has_api_key: false, allow_remote: false, enabled: false };

it('names the compact first-use key field with its provider', () => {
  render(<ModelConnectionForm row={row} compact submitLabel="接入并开始整理"/>);
  const input = screen.getByLabelText('DeepSeek API 密钥');
  expect(input).toHaveAttribute('type', 'password');
  expect(input).toHaveAttribute('placeholder', 'DeepSeek API 密钥');
});

it('provides the official key entry as an accessible independent link', () => {
  render(<ModelConnectionForm row={row} compact submitLabel="接入并开始整理"/>);
  const link = screen.getByRole('link', { name: '获取密钥' });
  expect(link).toHaveAttribute('href', 'https://platform.deepseek.com/api_keys');
  expect(link).toHaveAttribute('target', '_blank');
  expect(link.rel.split(/\s+/)).toEqual(expect.arrayContaining(['noopener', 'noreferrer']));
});

it('retains the provider-specific expanded connection entry', () => {
  render(<ModelConnectionForm row={row} preset={PROVIDER_PRESETS.find(item => item.id === 'qwen')}/>);
  expect(screen.getByLabelText('接入密钥')).toHaveAttribute('placeholder', '填入此服务商密钥');
  expect(screen.queryByRole('link', { name: '获取密钥' })).toBeNull();
});
