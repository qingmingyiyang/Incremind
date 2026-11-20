from datetime import datetime, timedelta, timezone

from .preferences import preferences
from .use_history import UseHistory, event_time
from .uses import COLLECTION


def apply_usage(reader, published, *, reference=None):
    enabled = preferences(reader)['usage_enabled']
    if not enabled:
        return False, []
    now = reference if reference is not None else datetime.now(timezone.utc)
    history = UseHistory(reader)
    events = []
    complete = history.valid
    for row in reader.list(COLLECTION):
        if set(row.payload) != {'name', 'time', 'target'} or row.revision != 1:
            raise ValueError('skill_use_binding_invalid')
        resolved = history.resolve(row.payload)
        if resolved is not None:
            events.append((row.payload, resolved))
        else:
            complete = False
    unused = []
    for insight in published:
        project, identity = insight['project_id'], insight['id']
        matches = [(use, interval) for use, interval in events if interval['project_id'] == project
            and any(source['id'] == identity for source in interval['sources'])]
        insight['usage_counts'] = ({target: sum(use['target'] == target for use, _ in matches)
            for target in ('codex', 'claude')} if complete else {'codex': None, 'claude': None})
        current = [item for item in history.intervals if item['end'] is None and item['project_id'] == project
            and any(source['id'] == identity for source in item['sources'])
            and any(value['export_id'] == item['export_id'] and value['target'] == item['target']
                and value['published_revision'] == item['revision'] for value in insight['publications'])]
        times = [item['start'] for item in current] + [event_time(use['time']) for use, _ in matches]
        if complete and current and times and now - max(times) >= timedelta(days=60):
            unused.append(insight)
    return True, unused
