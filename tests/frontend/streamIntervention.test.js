import { expect, it } from 'vitest';
import { streamIntervention, withStreamStatus } from '@src/features/workbench/streamIntervention';

it('stops active polling on the real completed and interrupted status shapes', () => {
  const stream = { id: 'turn-one', intent: 'ask', answer: '' };
  expect(streamIntervention(stream)).toBe(stream);
  for (const state of ['completed', 'interrupted']) {
    const finished = withStreamStatus(stream, { state });
    expect(finished.id).toBe(stream.id);
    expect(streamIntervention(finished)).toBeNull();
    expect(streamIntervention({ ...finished, answer: '已收正文' })).toBeNull();
  }
});

it('preserves running and retrying turns and permits an explicit resumed running status', () => {
  for (const intent of ['ask', 'do', 'multi']) {
    const stream = withStreamStatus({ id: 'turn-one', intent }, { state: 'running' });
    expect(streamIntervention(stream)).toBe(stream);
    const retrying = withStreamStatus(stream, { state: 'retrying', retry: { attempt: 2 } });
    expect(streamIntervention(retrying)).toBe(retrying);
    expect(retrying.status.retry.attempt).toBe(2);
    expect(streamIntervention(withStreamStatus(withStreamStatus(stream, { state: 'completed' }), { state: 'running' }))).not.toBeNull();
  }
  expect(streamIntervention({ intent: 'remember' })).toBeNull();
});
