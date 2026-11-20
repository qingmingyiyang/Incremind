import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { WeeklyReview } from '@src/features/library/WeeklyReview';
import { countRestBudget } from '@src/shared/lib/restBudget';

afterEach(cleanup);
const publication = { export_id: 'export-weekly', expected_revision: 7, target: 'codex', name: 'incremind-weekly',
  project_id: 'alpha', status: 'published', published_revision: 3, needs_update: true, unavailable_reason: null,
  source_recognitions: [{ id: 'method-weekly', revision: 2 }] };
const method = { id: 'method-weekly', kind: 'recognition', state: 'active', text: '复盘时先核对证据。',
  project_id: 'alpha', revision: 3, conditions: ['每周复盘'], scene: null, source_count: 1,
  publications: [publication], usage_counts: { codex: null, claude: null } };
const empty = () => ({ pending: [], needs_update: [], conflicts: [], contradictions: [], unused: [], published: [] });
const value = groups => ({ groups: { ...empty(), ...groups }, usage_enabled: false,
  metrics: { inputs: null, confirmed: null, used_methods: null, median_days_to_first_use: null } });

it('keeps all four unknown metric values accessible', () => {
  render(<WeeklyReview value={value({})} methods={[]}/>);
  for (const label of ['投入条数', '确认条数', '被用到的方法条数', '从投入到第一次被用到的天数'])
    expect(screen.getByLabelText(label)).toHaveTextContent('—');
});

it('uses the existing single-review action and omits empty and disabled groups', () => {
  render(<WeeklyReview value={value({ pending: [{ ...method, state: 'pending', kind: 'candidate' }], unused: [method] })} methods={[]}/>);
  expect(screen.getByRole('button', { name: '逐条确认' })).toBeInTheDocument();
  expect(screen.queryByText('久未用')).not.toBeInTheDocument();
  for (const name of ['需更新', '冲突', '矛盾', '已发布']) expect(screen.queryByRole('region', { name })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /批量|全选/ })).not.toBeInTheDocument();
});

it('keeps every group heading within the existing library resting budget', () => {
  const current = value({ pending: [{ ...method, kind: 'candidate', state: 'pending' }], needs_update: [method],
    published: [method], conflicts: [{ id: 'conflict-1', project_id: 'alpha', name: 'incremind-weekly',
      target: 'codex', devices: [], publications: [publication], recognitions: [method] }],
    contradictions: [{ id: 'link-1', project_id: 'alpha', kind: 'refutes', state: 'active', left: method,
      right: { ...method, id: 'method-other', text: '另一份认识' } }] });
  const view = render(<WeeklyReview value={current} methods={[method]}/>);
  const budget = countRestBudget(view.container);
  expect(budget.actionable).toBeLessThanOrEqual(22);
  expect(budget.chars).toBeLessThanOrEqual(70);
  expect(screen.getByTitle('Codex 同名目录')).toHaveTextContent('incremind-weekly');
  expect(screen.getByRole('button', { name: '更新' })).toBeInTheDocument();
  expect(screen.getByRole('switch', { name: '发布 复盘时先核对证据。' })).toBeChecked();
});

it('does not offer a publication switch for a source that no longer qualifies as a method', () => {
  const unavailable = { ...method, state: 'stale', conditions: [], publications: [{ ...publication, unavailable_reason: 'skill_source_unavailable' }] };
  render(<WeeklyReview value={value({ published: [unavailable] })} methods={[]}/>);
  expect(screen.queryByRole('switch')).not.toBeInTheDocument();
});
