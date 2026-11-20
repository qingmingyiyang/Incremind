import { cleanup, fireEvent, render, screen, waitFor, act, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { spawn } from 'node:child_process';
import { mkdtempSync, mkdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { Library } from '@src/features/library/Library';
import { countRestBudget } from '@src/shared/lib/restBudget';
import { Shell, Tray } from '@src/shared/ui';

const repo = path.resolve(process.cwd(), '../..');
mkdirSync(path.join(repo, 'work'), { recursive: true });
const root = mkdtempSync(path.join(repo, 'work/R4-http-'));
const base = 'http://127.0.0.1:8014';
let server, output = '';
const originalElectron = globalThis.electronAPI;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const requests = () => readFileSync(path.join(root, 'requests.jsonl'), 'utf8').trim().split('\n').filter(Boolean).map(JSON.parse);
const lists = () => requests().filter(row => /^\/api\/v2\/library\/(insights|summaries|notes|sources)$/.test(row.path));
const layerRequests = layer => lists().filter(row => row.path.endsWith('/' + layer) && row.query.project_id === 'alpha');

beforeAll(async () => {
  const python = process.platform === 'win32' ? path.join(repo, '.venv/Scripts/python.exe') : path.join(repo, '.venv/bin/python');
  server = spawn(python, [path.join(repo, 'tests/frontend/library_http_server.py'), root, '8014'], {
    cwd: repo, env: { ...process.env, PYTHONPATH: path.join(repo, 'src'), PYTHONUNBUFFERED: '1', CHRIPTMAS_APP_ROOT: root }, windowsHide: true,
  });
  server.stdout.on('data', data => { output += data; });
  server.stderr.on('data', data => { output += data; });
  const deadline = Date.now() + 180000;
  let ready = false;
  while (Date.now() < deadline && server.exitCode === null) {
    try { ready = (await fetch(base + '/api/health')).ok; } catch { /* 等待真实服务开始监听。 */ }
    if (ready) break;
    await sleep(100);
  }
  if (!ready) throw new Error('Library HTTP server did not start: ' + output);
  globalThis.electronAPI = { backendBaseUrl: base };
}, 190000);
afterEach(() => cleanup());
afterAll(async () => {
  globalThis.electronAPI = originalElectron;
  if (server && server.exitCode === null) {
    server.kill();
    await new Promise(resolve => server.once('exit', resolve));
  }
});

const budgetProject = { id: 'ui-budget', name: '阅读', scenes: ['早晨'] };

it('opens on confirmed insights and keeps both library views within the rest budgets', async () => {
  const view = render(<Shell active="library" project={budgetProject.id} projects={[budgetProject]} tray={<Tray/>}>
    <Library projectId={budgetProject.id} projects={[budgetProject]}/>
  </Shell>);
  const page = view.container.querySelector('.ui-shell');
  expect(await screen.findByRole('button', { name: '间隔重复，记得更牢。' })).toBeVisible();
  expect(screen.queryByRole('button', { name: '复习前先自测一遍。' })).not.toBeInTheDocument();
  const filters = screen.getByRole('group', { name: '认识状态' });
  expect(within(filters).getAllByRole('button').map(button => button.textContent)).toEqual(['生效', '需复核', '已遗忘']);
  expect(within(filters).getByRole('button', { name: /生效/ })).toHaveAttribute('aria-pressed', 'true');
  const review = screen.getByRole('button', { name: '逐条确认' });
  expect(review).toHaveClass('ui-button-primary');
  expect(page.querySelectorAll('.ui-button-primary')).toHaveLength(1);
  const layerBudget = countRestBudget(page);
  console.log(`[S5 budget] insight layer ${JSON.stringify(layerBudget)}`);
  expect(layerBudget.actionable).toBeLessThanOrEqual(22);
  expect(layerBudget.chars).toBeLessThanOrEqual(70);

  fireEvent.click(review);
  const card = await screen.findByRole('article', { name: '当前待确认认识' });
  expect(await within(card).findByText('复习前先自测一遍。')).toBeVisible();
  const actions = within(card).getByRole('group', { name: '当前认识操作' });
  await waitFor(() => expect(within(actions).getByRole('button', { name: '确认' })).toBeEnabled());
  expect(within(actions).getByRole('button', { name: '确认' })).toHaveClass('ui-button-primary');
  expect(within(actions).getByRole('button', { name: '编辑' })).toHaveClass('ui-button-outline');
  expect(within(actions).getByRole('button', { name: '丢弃' })).toHaveClass('ui-button-outline');
  expect(within(actions).getByRole('button', { name: '暂缓' })).toHaveClass('ui-button-link');
  const reviewBudget = countRestBudget(page);
  const budgetLabel = JSON.stringify(reviewBudget);
  expect(reviewBudget.actionable, budgetLabel).toBeLessThanOrEqual(14);
  expect(reviewBudget.chars, budgetLabel).toBeLessThanOrEqual(40);
  expect(within(card).getByRole('img', { name: '暂无可核对的原句' })).toBeVisible();
  expect(screen.queryByRole('complementary', { name: '场景' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '回到列表' }));
  expect(screen.getByRole('complementary', { name: '场景' })).toBeVisible();
});

it('hides the review entry at zero and offers library tools through the more menu', async () => {
  render(<Library projectId="alpha" projects={[{ id: 'alpha', name: '阅读' }]}/>);
  await screen.findByRole('button', { name: '认识 0' });
  expect(screen.queryByRole('button', { name: '逐条确认' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '资料库更多' }));
  const menu = screen.getByRole('menu', { name: '资料库更多' });
  for (const name of [/提炼灵感/, /导出为 skill/, /使用记录/, /约束/, /备忘/]) {
    expect(within(menu).getByRole('menuitem', { name })).toBeVisible();
  }
  fireEvent.click(within(menu).getByRole('menuitem', { name: /使用记录/ }));
  expect(screen.getByRole('dialog', { name: '使用记录' })).toBeVisible();
  fireEvent.click(within(screen.getByRole('dialog', { name: '使用记录' })).getByRole('button', { name: '关闭' }));
  fireEvent.click(screen.getByRole('button', { name: '资料库更多' }));
  fireEvent.click(screen.getByRole('menuitem', { name: /导出为 skill/ }));
  expect(await screen.findByRole('dialog', { name: 'skill 草稿' })).toBeVisible();
}, 30000);

it('debounces searches and waits for Chinese composition using actual HTTP and SQLite', async () => {
  render(<Library projectId="alpha" initialLayer="source"/>);
  await screen.findByRole('button', { name: 'Alpha original' });
  const before = layerRequests('sources').length;
  const search = screen.getByRole('searchbox');
  fireEvent.change(search, { target: { value: 'a' } });
  fireEvent.change(search, { target: { value: 'al' } });
  fireEvent.change(search, { target: { value: 'alpha' } });
  await screen.findByRole('button', { name: 'Alpha original' });
  expect(layerRequests('sources').slice(before).map(row => row.query.q)).toEqual(['alpha']);
  fireEvent.compositionStart(search);
  fireEvent.change(search, { target: { value: '搜' } });
  await act(() => sleep(350));
  expect(layerRequests('sources').length).toBe(before + 1);
  fireEvent.change(search, { target: { value: '搜索' } });
  fireEvent.compositionEnd(search);
  await screen.findByRole('button', { name: 'Alpha original' });
  expect(layerRequests('sources').slice(before).map(row => row.query.q)).toEqual(['alpha', '搜索']);
});

it('loads only the selected layer and requests archives only for forgotten notes', async () => {
  const start = lists().length;
  const archivesBefore = requests().filter(row => row.path.endsWith('/documents-archived')).length;
  render(<Library projectId="alpha" initialLayer="source"/>);
  await screen.findByRole('button', { name: 'Alpha original' });
  await act(() => sleep(350));
  expect(lists().slice(start).filter(row => row.query.project_id === 'alpha').map(row => row.path)).toEqual(['/api/v2/library/sources']);
  expect(screen.getByRole('button', { name: '摘要 —' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '整理稿 —' }));
  await screen.findByRole('button', { name: '整理稿 0' });
  expect(requests().filter(row => row.path.endsWith('/documents-archived'))).toHaveLength(archivesBefore);
  fireEvent.click(screen.getByRole('button', { name: '已遗忘 0' }));
  await waitFor(() => expect(requests().filter(row => row.path.endsWith('/documents-archived'))).toHaveLength(archivesBefore + 1));
  fireEvent.click(screen.getByRole('button', { name: '摘要 —' }));
  await screen.findByRole('button', { name: '摘要 0' });
  expect(lists().slice(start).filter(row => row.query.project_id === 'alpha').map(row => row.path))
    .toEqual(['/api/v2/library/sources', '/api/v2/library/notes', '/api/v2/library/summaries']);
});

it('discards a slow original-list response after switching the current layer', async () => {
  render(<Library projectId="alpha" initialLayer="source"/>);
  await screen.findByRole('button', { name: 'Alpha original' });
  const before = layerRequests('sources').length;
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'slow' } });
  await waitFor(() => expect(layerRequests('sources').length).toBe(before + 1));
  fireEvent.click(screen.getByRole('button', { name: '整理稿 —' }));
  await screen.findByRole('button', { name: '整理稿 0' });
  await act(() => sleep(600));
  expect(screen.getByRole('button', { name: '整理稿 0' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByRole('button', { name: '原件 —' })).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

it('keeps the inbox search scope when moving to originals, and returns from full text to the matched passage', async () => {
  render(<Library projectId="alpha" projects={[{ id: 'alpha', name: '工作', scenes: [] }]}/>);
  fireEvent.click(await screen.findByRole('button', { name: '收件箱 0' }));
  expect(screen.getByRole('combobox', { name: '归入目标' })).toHaveValue('alpha');
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: '独有正文' } });
  fireEvent.click(await screen.findByRole('button', { name: '搜原件' }));
  const result = await screen.findByRole('button', { name: '收件箱原件' });
  expect(result).toHaveAccessibleDescription(/收件箱\s*独有正文/);
  expect(screen.getByRole('button', { name: '收件箱 0' })).toHaveAttribute('aria-pressed', 'true');
  expect(lists().filter(row => row.path.endsWith('/sources')).at(-1).query.project_id).toBe('inbox');
  fireEvent.click(result);
  const open = await screen.findByRole('button', { name: '展开全文' });
  fireEvent.click(open);
  expect(screen.getByLabelText('原句')).toHaveTextContent('独有正文');
  const heading = await screen.findByRole('heading', { name: '全文' });
  await waitFor(() => expect(heading).toHaveFocus());
  fireEvent.click(screen.getByRole('button', { name: '回到原句' }));
  expect(screen.getByLabelText('原句')).toHaveFocus();
  expect(screen.queryByRole('heading', { name: '全文' })).not.toBeInTheDocument();
});

it('opens the review queue directly, stores edited conditions, and defers without dropping the recognition', async () => {
  render(<Library projectId="ui-review" projects={[{ id: 'ui-review', name: '复盘' }]} initialReview/>);
  expect(await screen.findByRole('heading', { name: '逐条确认' })).toBeInTheDocument();
  const card = await screen.findByRole('article', { name: '当前待确认认识' });
  expect(await within(card).findByText('项目已经结束')).toBeInTheDocument();
  expect(card.querySelector('.library-queue-destination')).toHaveTextContent('复盘');
  expect(within(card).getByRole('button', { name: '确认' })).toHaveAccessibleDescription('确认后在 复盘 生效');
  fireEvent.keyDown(within(card).getByText('复盘保留原始数据'), { key: 'd' });
  fireEvent.click(within(card).getByRole('button', { name: '编辑' }));
  fireEvent.change(within(card).getByRole('textbox', { name: '适用条件' }), { target: { value: '资料已核对' } });
  const detailReads = () => requests().filter(row => row.path.endsWith('/drill') && row.query.project_id === 'ui-review').length;
  const beforeSave = detailReads();
  fireEvent.click(within(card).getByRole('button', { name: '保存' }));
  expect(await within(card).findByRole('listitem')).toHaveTextContent('资料已核对');
  const defer = within(card).getByRole('button', { name: '暂缓' });
  await waitFor(() => expect(defer).toBeEnabled());
  expect(detailReads()).toBe(beforeSave + 1);
  fireEvent.click(defer);
  expect(await screen.findByText('1 条暂缓')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '继续审核' }));
  expect(await screen.findByText('资料已核对')).toBeInTheDocument();
});
