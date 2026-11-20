import React from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { newSharedInspirationCommand, markSharedInspirationCommand, sharedInspirationCommands, sharedInspirationResult } from '../../src/frontend/src/features/shared-projects/sharedInspirationCommands';
import { sharedInspirationRequest } from '../../src/frontend/src/features/workbench/workbenchScope';
import { SharedInspirationReceipts } from '../../src/frontend/src/features/shared-projects/SharedInspirationReceipts';
import { SharedRequestState } from '../../src/frontend/src/features/shared-projects/SharedRequestState';
import { Composer } from '../../src/frontend/src/shared/ui/Composer';

afterEach(() => { cleanup(); localStorage.clear(); });

describe('共享灵感原命令和能力', () => {
  it('真实Storage保存原请求，未知与未受理继续沿原编号和正文，范围独立', () => {
    const command = newSharedInspirationCommand('caller:target:device:shared:project:inspiration', 'same-project', '人工灵感原文', 'original-command');
    markSharedInspirationCommand(command, 'unknown');
    const [cold] = sharedInspirationCommands(command.storageKey, command.projectId);
    expect(cold.id).toBe(command.id); expect(cold.body).toEqual({ text: '人工灵感原文' }); expect(cold.phase).toBe('unknown');
    markSharedInspirationCommand(cold, 'not_received');
    const [retry] = sharedInspirationCommands(command.storageKey, command.projectId);
    expect(retry.id).toBe(command.id); expect(retry.body).toEqual(command.body); expect(retry.phase).toBe('not_received');
    expect(() => markSharedInspirationCommand({ ...retry, body: { text: '另一份正文' } }, 'unknown')).toThrow();
    expect(sharedInspirationCommands('caller:other-target:device:shared:project:inspiration', command.projectId)).toEqual([]);
    expect(sharedInspirationCommands('caller:target:other-device:shared:project:inspiration', command.projectId)).toEqual([]);
    expect(sharedInspirationCommands('caller:target:device:personal:project:inspiration', command.projectId)).toEqual([]);
  });
  it('正式pending DTO保持人审状态，错命令和错逻辑范围拒绝', () => {
    const command = newSharedInspirationCommand('scope-one', 'same-project', '真实输入形状', 'dto-command');
    const result = { command_id: command.id, state: 'accepted', project_id: command.projectId,
      scope_kind: 'shared', namespace: 'actual-server-namespace', kind: 'inspiration',
      insight: { id: 'candidate-one', revision: 1, state: 'pending', content: '待人工确认' } };
    expect(sharedInspirationResult(result, command)).toBe(result);
    expect(() => sharedInspirationResult({ ...result, command_id: 'other-command' }, command)).toThrow();
    expect(() => sharedInspirationResult({ ...result, scope_kind: 'personal' }, command)).toThrow();
    expect(() => sharedInspirationResult({ ...result, namespace: null }, command)).toThrow();
    expect(sharedInspirationRequest('same-project', command.body.text, [])).toEqual(command.body);
    expect(() => sharedInspirationRequest('same-project', '#其他项目 内容', [])).toThrow();
    expect(() => sharedInspirationRequest('same-project', '内容', [{}])).toThrow();
    render(<SharedInspirationReceipts projectId="same-project" canWrite state={{ commands: [command], values: { [command.id]: result } }}/>);
    expect(screen.getByText('待确认')).toBeTruthy();
    expect(screen.queryByRole('button', { name: '确认' })).toBeNull();
  });
  it('原Composer只呈现允许的共享动作，移除写权限后清除旧选中动作的执行资格', () => {
    const view = render(<Composer allowFiles={false} allowedIntents={['ask', 'inspiration']}/>);
    fireEvent.change(screen.getByRole('textbox', { name: '输入' }), { target: { value: '/' } });
    expect(screen.getAllByRole('menuitem')).toHaveLength(2);
    fireEvent.click(screen.getByRole('menuitem', { name: /灵感/ }));
    expect(screen.getByText('灵感')).toBeTruthy();
    expect(screen.queryByRole('button', { name: '改回自动判断' })).toBeNull();
    view.rerender(<Composer allowFiles={false} fixedIntent="ask" allowedIntents={['ask']}/>);
    expect(screen.queryByText('灵感')).toBeNull();
    expect(screen.getByText('问')).toBeTruthy();
    fireEvent.change(screen.getByRole('textbox', { name: '输入' }), { target: { value: '/' } });
    expect(screen.queryByRole('menu')).toBeNull();
  });
});

it.each([
  ['task', 'accepted', {}, 'done', '原任务已受理', '查看原回执', 'view'],
  ['task', 'preparing', {}, 'processing', '原任务正在准备', '核对', 'check'],
  ['task', 'unknown', {}, 'pending', '原任务结果待核对', '核对', 'check'],
  ['task', 'not_received', {}, 'failed', '原任务未受理', '核对', 'check'],
  ['task', 'not_received', { canWrite: true }, 'failed', '原任务未受理', '继续原请求', 'continue'],
  ['task', 'not_received', { tooLong: true }, 'failed', '原任务未受理 · 文字超出上限', '结束原请求', 'dismiss'],
  ['task', 'storage_error', {}, 'failed', '任务记录未读取', '核对任务记录', 'check'],
  ['remember', 'checking', {}, 'processing', '核对记住记录', '核对', 'check'],
  ['remember', 'accepted', {}, 'done', '原记住已受理', '查看回执', 'view'],
  ['remember', 'preparing', {}, 'processing', '正在准备', '核对', 'check'],
  ['remember', 'failed', {}, 'failed', '记住未受理', '关闭', 'dismiss'],
  ['remember', 'failed', { canResume: true }, 'failed', '记住未受理', '核对', 'check'],
  ['remember', 'not_received', { canResume: true, canWrite: true }, 'failed', '原请求未受理', '继续原请求', 'continue'],
  ['remember', 'unknown', {}, 'pending', '记住结果待核对', '核对', 'check'],
  ['remember', 'storage_error', {}, 'failed', '记住记录未读取', '核对', 'check'],
  ['inspiration', 'storage_error', {}, 'failed', '灵感记录未读取', '核对', 'check'],
])('%s %s 只显示一个动作和状态点', (kind, status, options, dot, message, label, choice) => {
  const actions = [];
  render(<SharedRequestState kind={kind} status={status} {...options} onAction={mode => actions.push(mode)}/>);
  const state = screen.getByRole('status');
  expect(state).toHaveAttribute('title', message);
  expect(state).not.toHaveTextContent(message);
  expect(within(state).getByRole('img')).toHaveAttribute('data-state', dot);
  expect(within(state).getAllByRole('button')).toHaveLength(1);
  fireEvent.click(within(state).getByRole('button', { name: label }));
  expect(actions).toEqual([choice]);
});

it.each([
  ['unknown', true, false, '结果待核对', 'pending', '核对', 'read'],
  ['not_received', false, true, '尚未受理', 'failed', '核对', 'read'],
  ['not_received', true, false, '尚未受理', 'failed', '重试', 'retry'],
  ['not_received', true, true, '尚未受理', 'failed', '重试', null],
])('共享灵感 %s 在写权限及忙碌条件下只显示一个动作', (phase, canWrite, retryDisabled, message, dot, label, mode) => {
  const command = newSharedInspirationCommand('scope-one', 'same-project', '人工灵感原文', 'receipt-command');
  const unresolved = markSharedInspirationCommand(command, phase);
  const actions = [];
  render(<SharedInspirationReceipts projectId="same-project" canWrite={canWrite} retryDisabled={retryDisabled}
    state={{ commands: [unresolved], values: {}, errorId: unresolved.id, error: '原记录待核对',
      read: record => actions.push(['read', record.id]), retry: record => actions.push(['retry', record.id]) }}/>);
  const state = screen.getByRole('status');
  expect(state).toHaveAttribute('title', `${message} · 原记录待核对`);
  expect(state).not.toHaveTextContent(message);
  expect(within(state).getByRole('img')).toHaveAttribute('data-state', dot);
  expect(within(state).getAllByRole('button')).toHaveLength(1);
  fireEvent.click(within(state).getByRole('button', { name: label }));
  expect(actions).toEqual(mode ? [[mode, command.id]] : []);
});
