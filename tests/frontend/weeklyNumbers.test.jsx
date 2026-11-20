import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { WeeklyNumbers, WeeklyNumbersHistory } from '@src/shared/ui/WeeklyNumbers';
import { validateWeeklyNumbers } from '@src/shared/lib/weeklyNumbers';

afterEach(cleanup);
const metrics = { inputs: 0, confirmed: 0, used_methods: null, median_days_to_first_use: null };
const weeks = () => ['2027-01-04', '2026-12-28', '2026-12-21', '2026-12-14', '2026-12-07']
  .map(date => ({ week_start: date + 'T00:00:00+08:00', metrics: { ...metrics } }));

it('keeps zero counts distinct from unknown use values and names every metric', () => {
  render(<WeeklyNumbers metrics={metrics}/>);
  expect(screen.getByLabelText('投入条数')).toHaveTextContent('0');
  expect(screen.getByLabelText('确认条数')).toHaveTextContent('0');
  expect(screen.getByLabelText('被用到的方法条数')).toHaveTextContent('—');
  expect(screen.getByLabelText('从投入到第一次被用到的天数')).toHaveTextContent('—');
});

it('shows compact counts and one decimal while retaining the exact source value', () => {
  render(<WeeklyNumbers metrics={{ inputs: 12500, confirmed: 2, used_methods: 1, median_days_to_first_use: 1.25 }}/>);
  expect(screen.getByLabelText('投入条数')).toHaveTextContent('1.3万');
  expect(screen.getByLabelText('投入条数')).toHaveAttribute('title', '12500');
  expect(screen.getByLabelText('从投入到第一次被用到的天数')).toHaveTextContent('1.3');
  expect(screen.getByLabelText('从投入到第一次被用到的天数')).toHaveAttribute('title', '1.25');
});

it('accepts five actual calendar weeks across a year boundary with an equal current metric row', () => {
  const value = { metrics, weeks: weeks() };
  expect(validateWeeklyNumbers(value)).toBe(value);
});

it('renders exactly five date rows with the original year-bearing dates and distinct unknown values', () => {
  const actual = weeks();
  render(<WeeklyNumbersHistory weeks={actual}/>);
  const dates = [...screen.getByRole('region', { name: '最近五周' }).querySelectorAll('time')];
  expect(dates.map(node => node.dateTime)).toEqual(actual.map(row => row.week_start));
  expect(dates[0]).toHaveTextContent('01·04'); expect(dates[1]).toHaveTextContent('12·28');
  expect(screen.getAllByLabelText('投入条数').map(node => node.textContent)).toEqual(['0', '0', '0', '0', '0']);
  expect(screen.getAllByLabelText('被用到的方法条数').every(node => node.textContent === '—')).toBe(true);
});

it.each(['missing', 'current', 'order', 'date', 'fraction', 'unknown', 'negative'])(
  'rejects an invalid weekly contract instead of manufacturing a value: %s', kind => {
    const value = { metrics: { ...metrics }, weeks: weeks() };
    if (kind === 'missing') value.weeks.pop();
    if (kind === 'current') value.weeks[0].metrics.inputs = 1;
    if (kind === 'order') value.weeks.reverse();
    if (kind === 'date') value.weeks[1].week_start = '2026-12-29T00:00:00+08:00';
    if (kind === 'fraction') value.weeks[1].metrics.confirmed = 1.5;
    if (kind === 'unknown') delete value.weeks[1].metrics.used_methods;
    if (kind === 'negative') value.weeks[1].metrics.median_days_to_first_use = -1;
    expect(() => validateWeeklyNumbers(value)).toThrow('weekly_numbers_invalid');
  });
