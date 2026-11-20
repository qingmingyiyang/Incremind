import { expect, it } from 'vitest';
import { firstAskTurn } from '@src/features/workbench/firstAskTurn';

it('keeps the first ask after a remembered sample as the first-question receipt', () => {
  const turns = [
    { id: 'sample', intent: 'remember', user_text: '', receipt: { remember: {} } },
    { id: 'first', intent: 'ask', user_text: '怎样核对？', receipt: { ask: {} } },
    { id: 'next', intent: 'ask', user_text: '还有什么？', receipt: { ask: {} } },
  ];
  expect(firstAskTurn([{ id: 'thread' }], turns)).toBe('first');
  expect(firstAskTurn([{ id: 'thread' }], turns.slice(0, 1))).toBeNull();
});

it('leaves other conversations and nested receipts under their existing action rules', () => {
  const ask = { id: 'ask', intent: 'ask', user_text: '问题', receipt: { ask: {} } };
  expect(firstAskTurn([{ id: 'old' }, { id: 'new' }], [ask])).toBeNull();
  expect(firstAskTurn([{ id: 'thread' }], [{ ...ask, user_text: null }])).toBeNull();
});

it('verifies a saved first-question identity against loaded turns when old conversations are reopened', () => {
  const threads = [{ id: 'old' }, { id: 'new' }];
  const first = { id: 'first', intent: 'ask', user_text: '首问', receipt: { ask: {} } };
  expect(firstAskTurn(threads, [first, { ...first, id: 'next' }], 'first')).toBe('first');
  expect(firstAskTurn(threads, [{ ...first, id: 'new-first' }], 'first')).toBeNull();
  expect(firstAskTurn(threads, [{ ...first, intent: 'remember' }], 'first')).toBeNull();
});
