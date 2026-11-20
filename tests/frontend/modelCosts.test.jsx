import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import SettingsPage, { ModelPanel, PriceFields } from '@src/features/settings/SettingsPage';
import { ReceiptDetail } from '@src/features/settings/ReceiptInspection';
import { ContextPanel } from '@src/features/workbench/ContextPanel';
import { settingsApi } from '@src/features/settings/settingsApi';
import { formatModelCost } from '@src/shared/lib/modelCost';
import { productionCostSamples, realAppServer } from './integration-app/appFixture';

const rates = { input_per_million: '2', output_per_million: '8', cache_read_per_million: '0.04' };
let fixture, samples;
beforeAll(async () => {
 samples = await productionCostSamples();
 expect(samples.kind).toBe('production-read-model-component-inputs'); expect(samples.model_calls).toBe(0);
 fixture = await realAppServer();
}, 180000);
afterEach(async () => { cleanup(); await fixture?.settle(); if (fixture) fixture.requests.length = 0; });
afterAll(async () => { await fixture?.close(); }, 30000);

it.each([
 ['0.00015', '¥0.0002'], ['0.00105', '¥0.0011'], ['0.00014', '¥0.0001'],
 ['0', '¥0.0000'], ['999999999999999999999999.99995', '¥1000000000000000000000000.0000'],
])('rounds exact decimal cost %s to four places without binary or exponential conversion', (amount, shown) => {
 expect(formatModelCost({ currency: 'CNY', amount })).toBe(shown);
});

async function configureCustom() {
 let value = await settingsApi.load();
 await settingsApi.saveMode({ mode: 'api', localEnabled: false, localBaseUrl: value.model.generation_mode.local_base_url,
  expectedRevision: value.model.generation_mode.revision });
 value = await settingsApi.load();
 await settingsApi.saveModel({ purpose: 'generation', model: 'prices-configuration-only', baseUrl: 'https://prices.example.invalid/v1',
  apiKey: 'configuration-only', enabled: false, allowRemote: false, expectedRevision: value.model.generation.revision });
 return settingsApi.load();
}
function OfficialPrices({ pricing }) {
 const row = { ...samples.configuration, pricing };
 return <ModelPanel purpose="generation" row={row} modeRevision={0} modeSelection={{ mode: 'api' }}
  api={settingsApi} run={operation => operation()} busy={false}>
  <PriceFields purpose="generation" label="生成" row={row} modeRevision={0} api={settingsApi} busy={false}/>
 </ModelPanel>;
}
function openTechnicalDetails() {
 const summary = screen.getByText('技术详情', { exact: true }); fireEvent.click(summary);
 expect(summary.closest('details')).toHaveAttribute('open');
 return screen.getByRole('region', { name: '这次的设置' });
}

it('saves nullable unknown model prices with their own CAS and explicit CNY unit', async () => {
 const value = await configureCustom();
 render(<SettingsPage initialSection="model"/>);
 fireEvent.click(await screen.findByRole('button', { name: '生成', exact: true }));
 expect(screen.getByText('¥ / 百万 token')).toBeInTheDocument();
 fireEvent.change(screen.getByLabelText('生成输入单价'), { target: { value: '2' } });
 fireEvent.change(screen.getByLabelText('生成输出单价'), { target: { value: '8' } });
 fixture.requests.length = 0; fireEvent.click(screen.getByRole('button', { name: '保存', exact: true }));
 await screen.findByRole('button', { name: '✓ 已保存', exact: true });
 const writes = fixture.requests.filter(row => row.method === 'PATCH' && row.path === '/api/v2/settings/model-prices');
 expect(writes).toHaveLength(1);
 expect(writes[0].body).toEqual({ purpose: 'generation', rates: { ...rates, cache_read_per_million: null },
  expected_revision: value.model.generation.pricing.revision, expected_configuration_revision: value.model.generation.revision });
 expect(fixture.requests.some(row => row.path === '/api/v2/settings/model' && row.method === 'PUT')).toBe(false);
 expect((await settingsApi.load()).model.generation.pricing.rates).toEqual({ ...rates, cache_read_per_million: null });
});
it('shows documented official prices without enabling manual edits', () => {
 render(<OfficialPrices pricing={samples.peak}/>);
 expect(screen.getByLabelText('生成输入单价')).toHaveValue(2);
 expect(screen.getByLabelText('生成缓存命中单价')).toHaveValue(0.04);
 expect(screen.getByLabelText('生成输入单价')).toBeDisabled();
 expect(screen.queryByRole('button', { name: '保存单价' })).not.toBeInTheDocument();
});
it('refreshes readonly official rates when the peak period changes', () => {
 const { rerender } = render(<OfficialPrices pricing={samples.peak}/>);
 expect(screen.getByLabelText('生成输入单价')).toHaveValue(2);
 rerender(<OfficialPrices pricing={samples.off_peak}/>);
 expect(screen.getByLabelText('生成输入单价')).toHaveValue(1);
 expect(screen.getByLabelText('生成输出单价')).toHaveValue(4);
 expect(screen.getByLabelText('生成缓存命中单价')).toHaveValue(0.02);
 expect(screen.getByLabelText('生成输入单价')).toBeDisabled();
});
it.each(['ask', 'do'])('formats the complete cost in the %s context row', kind => {
 render(<ContextPanel kind={kind} receipt={{ model_cost: { currency: 'CNY', amount: '0.01234' } }}/>);
 expect(within(openTechnicalDetails()).getByText('花费').closest('.ui-row')).toHaveTextContent('¥0.0123');
});
it.each([null, { currency: 'USD', amount: '1' }, { currency: 'CNY', amount: null }, { currency: 'CNY', amount: 'NaN' },
 { currency: 'CNY', amount: '0.01', observed_only: true }])('keeps unknown or partial cost as a dash', cost => {
 render(<ContextPanel receipt={{ model_cost: cost }}/>);
 expect(within(openTechnicalDetails()).getByText('花费').closest('.ui-row')).toHaveTextContent('—');
});
it('shows known and historical unknown expenses after usage in egress records', () => {
 const view = render(<ReceiptDetail value={samples.known} timezone="Asia/Shanghai"/>);
 expect(screen.getByText('输入 / 输出').closest('.ui-row')).toHaveTextContent('90 / 20');
 expect(screen.getByText('花费').closest('.ui-row')).toHaveTextContent('¥0.0123');
 view.rerender(<ReceiptDetail value={samples.unknown} timezone="Asia/Shanghai"/>);
 expect(screen.getByText('输入 / 输出').closest('.ui-row')).toHaveTextContent('—');
 expect(screen.getByText('花费').closest('.ui-row')).toHaveTextContent('—');
});
it('sends independent price revisions without credentials or a model-config write', async () => {
 const value = await settingsApi.load(); fixture.requests.length = 0;
 await settingsApi.savePrices({ purpose: 'generation', rates, expectedRevision: value.model.generation.pricing.revision,
  expectedConfigurationRevision: value.model.generation.revision });
 const writes = fixture.requests.filter(row => row.method === 'PATCH');
 expect(writes).toHaveLength(1); expect(writes[0].path).toBe('/api/v2/settings/model-prices');
 expect(writes[0].body).toEqual({ purpose: 'generation', rates, expected_revision: value.model.generation.pricing.revision,
  expected_configuration_revision: value.model.generation.revision });
 expect(fixture.requests.some(row => row.path === '/api/v2/settings/model' && row.method === 'PUT')).toBe(false);
 expect((await settingsApi.load()).model.generation.pricing.rates).toEqual(rates);
});
