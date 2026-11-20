import { afterEach, expect, it } from 'vitest';
import { clientCapabilities, LATEST_ANDROID_SHELL } from '@src/shared/lib/clientCapabilities';

function setUserAgent(tokens) {
  Object.defineProperty(navigator, 'userAgent', { configurable: true, value: `Mozilla/5.0 ${tokens}` });
}

afterEach(() => { delete navigator.userAgent; });

it.each([
  ['', null],
  ['IncremindShell/6', null],
  ['IncremindAndroid/1', 5],
  ['IncremindAndroid/1 IncremindShell/6', 6],
  ['IncremindAndroid/1 IncremindShell/17', 17],
  ['IncremindAndroid/1 IncremindShell/6-beta', 5],
  ['IncremindAndroid/1 IncremindShell/0', 5],
  ['IncremindAndroid/1 IncremindShell/9007199254740992', 5],
])('reads the shell build from an Android user agent %s', (agent, expected) => {
  setUserAgent(agent);
  expect(clientCapabilities().shell).toBe(expected);
});

it('keeps the 1.0.4 shell below the update threshold and hides unsupported capabilities', () => {
  setUserAgent('IncremindAndroid/1');
  const capabilities = clientCapabilities();
  expect(capabilities.shell).toBeLessThan(LATEST_ANDROID_SHELL);
  expect(capabilities).toMatchObject({ recording: false, download: false, popupLogin: false });
});
