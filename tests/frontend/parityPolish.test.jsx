import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { Shell } from '@src/shared/ui/Shell';
import { MarkdownBody } from '@src/shared/ui/MarkdownBody';
import { CompanionPage } from '@src/features/companion/CompanionPage';
import { createCompanionApi } from '@src/features/companion/companionApi';
import { ReceiptDetail, receiptTime } from '@src/features/settings/ReceiptInspection';
import { productionCostSamples, realAppServer } from './integration-app/appFixture';

let fixture, samples;
beforeAll(async () => {
 samples = await productionCostSamples(); fixture = await realAppServer({ dataset: 'library' });
}, 180000);
afterEach(async () => { cleanup(); await fixture?.settle(); });
afterAll(async () => { await fixture?.close(); }, 30000);

it('gives navigation buttons explicit accessible names', () => {
 render(<Shell/>);
 for (const name of ['工作台', '资料库', '设置']) expect(screen.getByRole('button', { name, exact: true })).toHaveAttribute('aria-label', name);
});
it('renders original prose while omitting the observed empty note artifact', () => {
 const { container } = render(<MarkdownBody omitEmptyArtifacts>{'有意义的正文。\n\n：。。\n\n标点：。。仍是正文。'}</MarkdownBody>);
 expect(container.querySelectorAll('p')).toHaveLength(2);
 expect(screen.getByText('有意义的正文。')).toBeInTheDocument();
 expect(screen.getByText('标点：。。仍是正文。')).toBeInTheDocument();
});
it('keeps review counts once and explicitly names todo checkboxes', async () => {
 const api = createCompanionApi(), actual = await api.getWeekStats({ projectId: 'default' });
 render(<CompanionPage projectId="default" initialMode="review"/>);
 const review = await screen.findByRole('region', { name: '本周回顾' });
 await waitFor(() => expect([...review.querySelectorAll('.companion-page-stats strong')].map(node => node.textContent))
  .toEqual([actual.remember, actual.confirm, actual.forget].map(String)));
 expect(review.querySelectorAll('.companion-page-stats strong')).toHaveLength(3);
 expect(review).not.toHaveTextContent(`本周记住 ${actual.remember}，确认 ${actual.confirm}，遗忘 ${actual.forget}。`);
 fireEvent.click(screen.getByRole('button', { name: '安排', exact: true }));
 const checkbox = await screen.findByRole('checkbox', { name: '写提纲' });
 expect(checkbox).toHaveAttribute('aria-label', '写提纲');
 fireEvent.click(checkbox);
 await waitFor(async () => expect((await api.listTodos({ projectId: 'default' })).items.find(row => row.text === '写提纲').done).toBe(true));
});
it('formats receipt dates locally and keeps duration out of the token column', () => {
 expect(receiptTime(samples.known.at, 'Asia/Shanghai')).toBe('2026/10/02 02:03');
 const view = render(<ReceiptDetail value={samples.unknown} timezone="Asia/Shanghai"/>);
 expect(screen.getByText('输入 / 输出').closest('.ui-row')).toHaveTextContent('—');
 view.rerender(<ReceiptDetail value={samples.zero_usage} timezone="Asia/Shanghai"/>);
 const usage = screen.getByText('输入 / 输出').closest('.ui-row');
 expect(usage).toHaveTextContent('0 / 20');
 expect(usage).not.toHaveTextContent('8s'); expect(usage).not.toHaveTextContent('12s');
 expect(within(view.container).queryByText(samples.known.at)).not.toBeInTheDocument();
});
