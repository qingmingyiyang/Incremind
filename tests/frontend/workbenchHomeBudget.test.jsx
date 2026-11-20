import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { Workbench } from '@src/features/workbench/Workbench';
import { Shell } from '@src/shared/ui/Shell';
import { Tray } from '@src/shared/ui/Tray';
import { countRestBudget } from '@src/shared/lib/restBudget';

// 已有资料的用户：有待确认认识、有对话、有原件。首页清点连同壳一起，口径与原型首页画框一致。
const projects = [{ id: 'default', name: '日常' }, { id: 'travel', name: '旅行', scenes: ['机票'] }];
const insights = [
  { id: 'insight-1', text: '间隔重复的间隔应按难度调整', state: 'pending', revision: 1 },
  { id: 'insight-2', text: '主动回忆比重读更牢', state: 'pending', revision: 1 },
  { id: 'insight-3', text: '睡前复习效果更好', state: 'active', revision: 2 },
];
const threads = [{ id: 'thread-2', title: '间隔重复怎么安排' }, { id: 'thread-1', title: '上周读了什么' }];
const sources = [{ id: 'source-1', title: '间隔重复入门', created_at: '2026-11-10T08:00:00Z' }];
const thread = id => ({ id, scope_kind: 'personal', turns: [{ id: `${id}-turn`, scope_kind: 'personal', thread_id: id, intent: 'ask',
  user_text: '间隔怎么安排？', receipt: { ask: { answer: '按难度调整间隔。', citations: [], layers: {}, trace: [] } } }] });
const unavailable = id => ({ id, enabled: false, installed: false, available: false, has_key: false,
  capabilities: { task: false, memory: false, presets: [], commands: [] } });
const plugins = { revision: 1, client_settings_revision: 1, plugins: [unavailable('claude-code'), unavailable('deepseek-harness'),
  { id: 'codex', enabled: true, installed: true, available: true, has_key: true, execution_isolation: 'linux-bwrap@1',
    capabilities: { task: true, memory: true, presets: ['workspace'], commands: ['disabled'] } }] };

let navigations;
beforeEach(() => {
  localStorage.clear(); sessionStorage.clear(); navigations = [];
  vi.stubGlobal('fetch', vi.fn(async url => {
    const path = new URL(String(url), 'http://localhost').pathname;
    const value = path === '/api/v2/workbench/threads' ? { items: threads }
      : path.startsWith('/api/v2/workbench/threads/') ? thread(decodeURIComponent(path.split('/').at(-1)))
      : path === '/api/v2/library/insights' ? { items: insights }
      : path === '/api/v2/library/sources' ? { items: sources }
      : path === '/api/v2/settings/external-executor-plugins' ? plugins
      : { items: [] };
    return { ok: true, status: 200, json: async () => value };
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

async function renderHome() {
  const view = render(<Shell active="workbench" project="default" projects={projects} date={new Date(2026, 10, 14)} tray={<Tray jobs={[]}/>}>
    <Workbench projectId="default" projects={projects} onNavigate={(view, params) => navigations.push([view, params])}/>
  </Shell>);
  await screen.findByRole('button', { name: '接着聊 间隔重复怎么安排' });
  await act(async () => {});
  return view;
}

it('keeps the home at the title, the input and two lines within the rest budget', async () => {
  const { container } = await renderHome();
  const budget = countRestBudget(container);
  console.log(`workbench home rest budget: actionable ${budget.actionable}, userItems ${budget.userItems}, total ${budget.total}, chars ${budget.chars}`);
  expect(budget.actionable).toBeLessThanOrEqual(14);
  expect(budget.chars).toBeLessThanOrEqual(50);

  expect(screen.getByRole('heading', { name: '今天要记住点什么？' })).toBeInTheDocument();
  expect(screen.queryByText('认识 1')).toBeNull();
  expect(screen.queryByText(/^原件/)).toBeNull();
  expect(screen.queryByRole('region', { name: '记忆阶梯' })).toBeNull();
  expect(screen.queryByRole('region', { name: '最近原件' })).toBeNull();
  for (const name of ['选择项目或场景', '选择动作', /^执行者/]) expect(screen.queryByRole('button', { name })).toBeNull();
  expect(screen.queryByLabelText('发送范围和动作')).toBeNull();

  const review = screen.getByRole('button', { name: '2 待确认' });
  expect(review).toHaveClass('ui-button-row');
  fireEvent.click(review);
  expect(navigations.at(-1)).toEqual(['library', { layer: 'insight', filter: 'pending_memory', review: '1' }]);
  const resume = screen.getByRole('button', { name: '接着聊 间隔重复怎么安排' });
  expect(resume).toHaveClass('ui-button-row');
  expect(within(resume).getByText('间隔重复怎么安排')).toHaveAttribute('data-user-content');
  fireEvent.click(resume);
  expect(navigations.at(-1)).toEqual(['workbench', { thread_id: 'thread-2' }]);
});

it('opens the original menus from # and /, puts the executor in the / menu, and shows the route once there is input', async () => {
  await renderHome();
  const input = screen.getByRole('textbox', { name: '输入' });

  fireEvent.change(input, { target: { value: '#' } });
  const scopes = screen.getByRole('menu', { name: '项目与场景' });
  expect(within(scopes).getByRole('menuitem', { name: '#旅行/机票' })).toBeInTheDocument();
  fireEvent.keyDown(input, { key: 'Escape' });
  expect(screen.queryByRole('menu')).toBeNull();

  fireEvent.change(input, { target: { value: '/' } });
  const actions = screen.getByRole('menu', { name: '动作' });
  const executor = within(actions).getByRole('menuitem', { name: /^执行者/ });
  expect(executor).toHaveTextContent('内置');
  fireEvent.click(executor);
  expect(screen.queryByRole('menu')).toBeNull();
  expect(input.value).toBe('');
  const picker = await screen.findByRole('dialog', { name: '执行者' });
  fireEvent.click(await within(picker).findByRole('button', { name: 'Codex' }));
  expect(screen.queryByRole('dialog', { name: '执行者' })).toBeNull();
  const chosen = screen.getByLabelText('发送范围和动作');
  expect(chosen).toHaveTextContent('干活');
  expect(chosen).toHaveTextContent('@Codex');
  fireEvent.click(within(chosen).getByRole('button', { name: '改回自动判断' }));
  expect(screen.queryByLabelText('发送范围和动作')).toBeNull();

  fireEvent.change(input, { target: { value: '明天复习第三章' } });
  const route = screen.getByLabelText('发送范围和动作');
  expect(route).toHaveTextContent('默认项目 · 日常');
  expect(route).toHaveTextContent('自动判断');
  fireEvent.change(input, { target: { value: '' } });
  expect(screen.queryByLabelText('发送范围和动作')).toBeNull();
});

it('reaches all conversations from the thread that the resume line opens', async () => {
  render(<Workbench projectId="default" projects={projects} threadId="thread-2" onNavigate={(view, params) => navigations.push([view, params])}/>);
  expect(await screen.findByText('按难度调整间隔。')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '全部对话' }));
  const history = screen.getByRole('dialog', { name: '全部对话' });
  fireEvent.click(await within(history).findByRole('button', { name: /上周读了什么/ }));
  expect(navigations.at(-1)).toEqual(['workbench', { thread_id: 'thread-1' }]);
});
