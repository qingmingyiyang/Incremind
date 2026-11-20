from datetime import datetime, timezone

from .receipts import publication_receipts


def event_time(value):
    if not isinstance(value, str):
        raise ValueError('invalid_skill_use')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ValueError('invalid_skill_use') from None
    if parsed.tzinfo is None:
        raise ValueError('invalid_skill_use')
    return parsed.astimezone(timezone.utc)


class UseHistory:
    def __init__(self, reader):
        self.intervals, self.valid = [], True
        try:
            receipts = publication_receipts(reader)
        except ValueError as error:
            if str(error) != 'skill_publication_receipt_invalid':
                raise
            self.valid = False
            return
        opened = {}
        try:
            ordered = sorted(receipts, key=lambda row: (event_time(row['at']), row['id']))
            for receipt in ordered:
                at = event_time(receipt['at'])
                imported = receipt.get('source_type') == 'import'
                for delivery in receipt['deliveries']:
                    if (set(delivery) != {'target', 'name', 'revision', 'content', 'sources'}
                            or delivery['target'] not in {'codex', 'claude'}
                            or not isinstance(delivery['name'], str) or not delivery['name']
                            or type(delivery['revision']) is not int or delivery['revision'] < 1
                            or not isinstance(delivery['sources'], list) or not imported and not delivery['sources']):
                        raise ValueError('skill_publication_receipt_invalid')
                    key = (receipt['export_id'], delivery['target'])
                    previous = opened.pop(key, None)
                    if previous is not None:
                        previous['end'] = at
                    if receipt['action'] == 'revoke':
                        continue
                    for source in delivery['sources']:
                        if (set(source) != {'id', 'revision'} or not isinstance(source['id'], str)
                                or type(source['revision']) is not int or source['revision'] < 1
                                or source not in receipt['sources']):
                            raise ValueError('skill_publication_receipt_invalid')
                    if len({source['id'] for source in delivery['sources']}) != len(delivery['sources']):
                        raise ValueError('skill_publication_receipt_invalid')
                    interval = {'export_id': receipt['export_id'], 'project_id': receipt['project_id'],
                        'target': delivery['target'], 'name': delivery['name'], 'revision': delivery['revision'],
                        'sources': delivery['sources'], 'start': at, 'end': None,
                        'policy_versions': receipt['policy_versions']}
                    if imported:
                        interval.update(source_type='import', import_source=receipt['import_source'])
                    self.intervals.append(interval)
                    opened[key] = interval
        except (KeyError, TypeError, ValueError):
            self.intervals, self.valid = [], False

    def resolve(self, use):
        if not self.valid:
            return None
        at = event_time(use['time'])
        matches = [item for item in self.intervals if item['name'] == use['name'] and item['target'] == use['target']
            and item['start'] <= at and (item['end'] is None or at < item['end'])]
        starts = [item for item in self.intervals if item['name'] == use['name']
            and item['target'] == use['target'] and item['start'] == at]
        return matches[0] if len(matches) == 1 and len(starts) <= 1 else None
