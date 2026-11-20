export const weeklyMetricLabels = {
  inputs: '投入条数', confirmed: '确认条数', used_methods: '被用到的方法条数',
  median_days_to_first_use: '从投入到第一次被用到的天数',
};
const keys = Object.keys(weeklyMetricLabels), weekMilliseconds = 7 * 86400000;
const compact = new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1, useGrouping: false });
const scientific = new Intl.NumberFormat('en', { notation: 'scientific', maximumFractionDigits: 1, useGrouping: false });
const shortDate = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit' });

export function validateWeeklyMetrics(metrics) {
  if (!metrics || Object.keys(metrics).length !== keys.length || keys.some(key => {
    const value = metrics[key];
    return value !== null && (typeof value !== 'number' || !Number.isFinite(value) || value < 0
      || key !== 'median_days_to_first_use' && !Number.isSafeInteger(value));
  })) throw new Error('weekly_numbers_invalid');
  return metrics;
}

export function validateWeeklyNumbers(value) {
  validateWeeklyMetrics(value?.metrics);
  if (!Array.isArray(value.weeks) || value.weeks.length !== 5) throw new Error('weekly_numbers_invalid');
  let previous;
  for (const [index, week] of value.weeks.entries()) {
    validateWeeklyMetrics(week?.metrics);
    const time = typeof week.week_start === 'string' ? Date.parse(week.week_start) : NaN;
    const beijing = new Date(time + 8 * 3600000);
    if (!Number.isFinite(time) || !week.week_start.endsWith('+08:00') || beijing.getUTCDay() !== 1
        || beijing.getUTCHours() || beijing.getUTCMinutes() || beijing.getUTCSeconds() || beijing.getUTCMilliseconds()
        || index && previous - time !== weekMilliseconds
        || index === 0 && keys.some(key => value.metrics[key] !== week.metrics[key])) throw new Error('weekly_numbers_invalid');
    previous = time;
  }
  return value;
}

export function formatWeeklyNumber(value) {
  if (value === null) return '—';
  const text = compact.format(value);
  return text.length > 5 ? scientific.format(value) : text;
}

export function weeklyNumbersDescription(metrics) {
  validateWeeklyMetrics(metrics);
  return keys.map(key => `${weeklyMetricLabels[key]} ${metrics[key] === null ? '—' : metrics[key]}`).join(' · ');
}

export function formatWeekStart(value) {
  return shortDate.formatToParts(new Date(value)).filter(part => ['month', 'day'].includes(part.type))
    .map(part => part.value).join('·');
}
