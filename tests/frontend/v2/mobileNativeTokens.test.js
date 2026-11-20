import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { expect, it } from 'vitest';

const repo = resolve(process.cwd(), '../..');
const requireFrontend = createRequire(resolve(process.cwd(), 'package.json'));
const postcss = requireFrontend('postcss');
const native = 'apps/mobile/app/src/main/res';
const source = file => readFileSync(resolve(repo, file), 'utf8');
const xml = file => new DOMParser().parseFromString(source(file), 'application/xml');
const css = postcss.parse(source('src/frontend/src/styles.css'));
const sharedColors = ['paper', 'panel', 'ink', 'ink2', 'line2', 'red', 'on-red'];

function themeTokens(theme) {
  const tokens = new Map();
  css.walkRules(rule => {
    if (!rule.selectors.includes(`:root[data-theme="${theme}"]`)) return;
    rule.walkDecls(/^--/, declaration => tokens.set(declaration.prop.slice(2), declaration.value));
  });
  return tokens;
}

it.each([['light', 'values'], ['dark', 'values-night']])('keeps %s Android colors equal to the web tokens', (theme, folder) => {
  const tokens = themeTokens(theme);
  const document = xml(`${native}/${folder}/colors.xml`);
  expect(document.querySelector('parsererror')).toBeNull();
  const colors = [...document.querySelectorAll('color')].map(node => [node.getAttribute('name').replaceAll('_', '-'), node.textContent]);
  expect(colors.map(([name]) => name).sort()).toEqual([...sharedColors].sort());
  for (const [name, value] of colors) expect(value, name).toBe(tokens.get(name));
});

it('matches the Android dialog radius to the web panel radius', () => {
  const dimensions = xml(`${native}/values/dimens.xml`);
  const radius = dimensions.querySelector('dimen[name=r_panel]')?.textContent;
  expect(radius).toMatch(/^\d+dp$/);
  expect(radius.replace('dp', 'px')).toBe(themeTokens('light').get('r-panel'));
});
