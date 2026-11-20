import { formatWeekStart, formatWeeklyNumber, validateWeeklyMetrics, validateWeeklyNumbers, weeklyMetricLabels } from '../lib/weeklyNumbers';
import { Row } from './Row';
import './weeklyNumbers.css';

export function WeeklyNumbers({ metrics, label = '本周数字' }) {
  validateWeeklyMetrics(metrics);
  return <span className="weekly-numbers" role="group" aria-label={label}>
    {Object.entries(weeklyMetricLabels).map(([key, name]) => <span key={key} data-metric={key}
      aria-label={name} title={metrics[key] === null ? '—' : String(metrics[key])}>{formatWeeklyNumber(metrics[key])}</span>)}
  </span>;
}

export function WeeklyNumbersHistory({ weeks }) {
  validateWeeklyNumbers({ metrics: weeks?.[0]?.metrics, weeks });
  return <section className="weekly-numbers-history" aria-label="最近五周">
    {weeks.map(week => <Row key={week.week_start} readOnly
      title={<time dateTime={week.week_start} title={week.week_start}>{formatWeekStart(week.week_start)}</time>}
      trailing={<WeeklyNumbers metrics={week.metrics} label={week.week_start}/>}/>)}
  </section>;
}
