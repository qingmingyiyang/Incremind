from datetime import datetime, timedelta
from statistics import median

from ..stats import BEIJING


def derive_weeks(reference, *, inputs=(), confirmed=(), uses=(), imported_skills=(), usage_enabled=False, usage_complete=True):
    if not isinstance(reference, datetime) or reference.tzinfo is None:
        raise ValueError('weekly_reference_requires_timezone')
    local = reference.astimezone(BEIJING)
    monday = (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    inputs, confirmed = tuple(inputs), tuple(confirmed)
    uses = [(identity, at, origin) for identity, at, origin in uses if at <= reference]
    first = {}
    for identity, at, origin in uses:
        if identity not in first or at < first[identity][0]:
            first[identity] = (at, [origin])
        elif at == first[identity][0]:
            first[identity][1].append(origin)

    def count(values, start, end):
        return None if any(at is None for at in values) else sum(start <= at < end and at <= reference for at in values)

    result = []
    for offset in range(5):
        start, end = monday - timedelta(weeks=offset), monday - timedelta(weeks=offset - 1)
        numbers = {'inputs': count(inputs, start, end), 'confirmed': count(confirmed, start, end),
            'used_methods': None, 'median_days_to_first_use': None}
        if usage_enabled and usage_complete:
            numbers['used_methods'] = len({identity for identity, at, _ in uses if start <= at < end})
            samples, known = [], True
            for identity, (at, origins) in first.items():
                # 纯导入技能没有原件投入，独立于来源时间未知的认识方法。
                if identity in imported_skills or not start <= at < end:
                    continue
                if any(origin is None or origin > at for origin in origins):
                    known = False
                else:
                    samples.append((at - min(origins)).total_seconds() / 86400)
            if known and samples:
                numbers['median_days_to_first_use'] = median(samples)
        result.append({'week_start': start.isoformat(), 'metrics': numbers})
    return result
