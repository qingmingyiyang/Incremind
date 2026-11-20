import { useState } from 'react';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { Composer } from '@src/shared/ui/Composer';
import { expectNoSevereA11yViolations } from '../../a11y/axeTestUtils';
function EditableComposer({ events, initialIntent, ...props }) {
 const [intent, setIntent] = useState(initialIntent);
 return <Composer {...props} intent={intent} onIntent={next => { events.push(next); setIntent(next); }}/>;
}
const input = () => screen.getByRole('textbox', { name: '输入' });
const route = () => screen.getByLabelText('发送范围和动作');

describe('Composer', () => {
 it('renders two-line input and selected intent', () => {
  render(<Composer intent="remember" projectTag="创作助手"/>);
  expect(input()).toHaveAttribute('rows', '2');
  expect(route()).toHaveTextContent('范围 · 创作助手');
  expect(route()).toHaveTextContent('记住');
  expect(screen.queryByRole('button', { name: '记住', exact: true })).not.toBeInTheDocument();
 });
 it.each(['https://example.com', '灵感 新开头', '帮我写选题', '怎么写？'])('keeps %s under automatic routing until an explicit action', text => {
  const events = []; render(<EditableComposer events={events}/>);
  fireEvent.change(input(), { target: { value: text } });
  expect(events).toEqual([]);
  expect(route()).toHaveTextContent('自动判断');
 });
 it('keeps plain text intent and locks after manual selection', () => {
  const events = []; render(<EditableComposer events={events} initialIntent="ask"/>);
  fireEvent.change(input(), { target: { value: '一些笔记' } });
  expect(events).toEqual([]);
  fireEvent.change(input(), { target: { value: '/' } });
  fireEvent.click(within(screen.getByRole('menu', { name: '动作' })).getByRole('menuitem', { name: /^干活/ }));
  expect(events).toEqual(['do']);
  fireEvent.change(input(), { target: { value: '怎么写？' } });
  expect(events).toEqual(['do']); expect(route()).toHaveTextContent('干活');
 });
 it('shows scope and sends original input', () => {
  const events = [], submissions = [];
  render(<EditableComposer events={events} initialIntent="ask" onSend={submission => { submissions.push(submission); }}/>);
  fireEvent.change(input(), { target: { value: '#创作助手/选题 一些笔记' } });
  expect(route()).toHaveTextContent('#创作助手/选题'); expect(events).toEqual([]);
  fireEvent.click(screen.getByRole('button', { name: '发送' }));
  expect(submissions).toHaveLength(1);
  expect(submissions[0]).toEqual({ text: '#创作助手/选题 一些笔记', files: [], intent: 'ask', onAccepted: expect.any(Function) });
 });
 it('Enter sends while Shift and IME do not', () => {
  const submissions = []; render(<Composer onSend={submission => { submissions.push(submission); }}/>);
  fireEvent.change(input(), { target: { value: '笔记' } });
  fireEvent.keyDown(input(), { key: 'Enter', shiftKey: true });
  fireEvent.compositionStart(input()); fireEvent.keyDown(input(), { key: 'Enter' });
  expect(submissions).toEqual([]);
  fireEvent.compositionEnd(input()); fireEvent.keyDown(input(), { key: 'Enter' });
  expect(submissions).toHaveLength(1); expect(submissions[0].text).toBe('笔记');
 });
 it('adds and removes files and delegates microphone', () => {
  const events = [], recordings = [];
  const view = render(<EditableComposer events={events} initialIntent="ask" onRecord={() => { recordings.push('record'); }}/>);
  const file = new File(['x'], '笔记.txt');
  fireEvent.change(view.container.querySelector('input[type=file]'), { target: { files: [file] } });
  expect(screen.getByText('笔记.txt')).toBeInTheDocument(); expect(events).toEqual([]);
  expect(route()).toHaveTextContent('记住');
  fireEvent.click(screen.getByRole('button', { name: '移除 笔记.txt' }));
  expect(screen.queryByText('笔记.txt')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '录音' })); expect(recordings).toEqual(['record']);
 });
 it('has no serious accessibility violations', async () => {
  const { container } = render(<Composer/>); await expectNoSevereA11yViolations(container);
 });
 it('follows external intent after ordinary text entry', () => {
  const { rerender } = render(<Composer intent="do"/>);
  fireEvent.change(input(), { target: { value: 'https://example.com' } });
  rerender(<Composer intent="ask"/>); expect(route()).toHaveTextContent('问');
 });
 it('preserves draft when no send callback exists', () => {
  render(<Composer/>); fireEvent.change(input(), { target: { value: '草稿' } });
  fireEvent.keyDown(input(), { key: 'Enter' }); expect(input()).toHaveValue('草稿');
 });
 it('parses a scope at a CRLF line boundary', () => {
  render(<Composer projectTag="我"/>);
  fireEvent.change(input(), { target: { value: '笔记 #创作助手/选题\r\n第二行' } });
  expect(route()).toHaveTextContent('#创作助手/选题'); expect(input()).toHaveValue('笔记 #创作助手/选题\n第二行');
 });
});
