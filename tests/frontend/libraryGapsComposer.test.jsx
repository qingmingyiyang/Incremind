import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { Composer } from '@src/shared/ui/Composer';

afterEach(cleanup);
const settle = async () => act(async () => {});
function chooseAction(label) {
  const input = screen.getByRole('textbox', { name: '输入' });
  const previous = input.value;
  fireEvent.change(input, { target: { value: previous + ' /' } });
  fireEvent.click(within(screen.getByRole('menu', { name: '动作' })).getByRole('menuitem', { name: new RegExp('^' + label) }));
  expect(input).toHaveValue(previous + ' ');
  fireEvent.change(input, { target: { value: input.value.slice(0, -1) } });
}
const route = () => screen.getByLabelText('发送范围和动作');

it('handoff focuses and locks remember once while preserving existing Composer text and files', async () => {
  const submissions = [], send = submission => { submissions.push(submission); };
  const { rerender } = render(<Composer projectTag="甲" onSend={send}/>);
  const input = screen.getByRole('textbox', { name: '输入' });
  const file = new File(['Synthetic'], 'synthetic.txt', { type: 'text/plain' });
  fireEvent.change(input, { target: { value: '原有草稿？' } });
  fireEvent.change(screen.getByLabelText('文件'), { target: { files: [file] } });
  chooseAction('问');
  const handoff = { id: 1, scene: '阅读', intent: 'remember' };
  rerender(<Composer projectTag="甲" onSend={send} handoff={handoff}/>);
  await settle();
  expect(input).toHaveFocus(); expect(input).toHaveValue('原有草稿？');
  expect(route()).toHaveTextContent('范围 · #甲/阅读');
  expect(route()).toHaveTextContent('记住');
  expect(screen.getByText('synthetic.txt')).toBeInTheDocument();
  expect(submissions).toEqual([]);
  chooseAction('问');
  rerender(<Composer projectTag="甲" onSend={send} handoff={handoff}/>);
  await settle();
  expect(route()).toHaveTextContent('问');
  fireEvent.click(screen.getByRole('button', { name: '发送' })); await settle();
  const { onAccepted, ...submission } = submissions[0];
  expect(onAccepted).toBeTypeOf('function');
  expect(submission).toEqual({ text: '#甲/阅读\n原有草稿？', files: [file], intent: 'ask' });
});

it('keeps a manual remember lock across draft restoration even when auto-selection already matches', async () => {
  let draft;
  const first = render(<Composer onDraft={value => { draft = value; }}/>);
  fireEvent.change(screen.getByRole('textbox', { name: '输入' }), { target: { value: 'https://example.test/synthetic' } });
  chooseAction('记住'); first.unmount();
  render(<Composer draft={draft}/>);
  fireEvent.change(screen.getByRole('textbox', { name: '输入' }), { target: { value: '怎么核对？' } });
  expect(route()).toHaveTextContent('记住');
});

it('an explicit new scope after handoff wins while retaining text files and manual intent', async () => {
  const submissions = [], send = submission => { submissions.push(submission); };
  render(<Composer projectTag="甲" handoff={{ id: 1, scene: '阅读', intent: 'remember' }} onSend={send}/>);
  await settle();
  const input = screen.getByRole('textbox', { name: '输入' }), file = new File(['Synthetic'], 'retained.txt');
  fireEvent.change(screen.getByLabelText('文件'), { target: { files: [file] } });
  chooseAction('干活');
  fireEvent.change(input, { target: { value: '#乙/工作 新材料' } });
  expect(input).toHaveValue('#乙/工作 新材料'); expect(screen.getByText('retained.txt')).toBeInTheDocument();
  expect(route()).toHaveTextContent('范围 · #乙/工作');
  expect(route()).toHaveTextContent('干活');
  expect(submissions).toEqual([]);
  fireEvent.click(screen.getByRole('button', { name: '发送' })); await settle();
  const { onAccepted, ...submission } = submissions[0];
  expect(onAccepted).toBeTypeOf('function');
  expect(submission).toEqual({ text: '#乙/工作 新材料', files: [file], intent: 'do' });
});
