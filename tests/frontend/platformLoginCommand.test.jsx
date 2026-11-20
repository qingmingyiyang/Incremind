import { expect, it } from 'vitest';
import { xiaohongshuLoginCommand } from '@src/features/settings/platformLoginCommand';

it('uses the current HTTPS server root and excludes navigation and query data', () => {
  expect(xiaohongshuLoginCommand('https://memory.example.com:9443/#view=settings&token=private'))
    .toBe('.\\.venv\\Scripts\\python.exe tools\\xiaohongshu_login.py --server https://memory.example.com:9443');
});

it.each(['http://localhost:8001', 'http://127.0.0.1:8001', 'http://[::1]:8001'])('supports the desktop loopback server %s', origin => {
  expect(xiaohongshuLoginCommand(origin)).toBe(`.\\.venv\\Scripts\\python.exe tools\\xiaohongshu_login.py --server ${origin}`);
});

it.each([
  'http://memory.example.com', 'https://user:password@memory.example.com',
  'file:///C:/app/index.html', 'javascript:alert(1)', 'not a URL',
  'https://memory.example.com:0', 'https://example.$(calc).com', "https://example'.com",
])('withholds an unusable or unsafe server command %s', value => {
  expect(xiaohongshuLoginCommand(value)).toBeNull();
});
