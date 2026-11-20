COLLECTION = 'v2_skill_sync_preferences'


def preferences(reader):
    row = reader.read(COLLECTION, 'default')
    if row is not None and (set(row.payload) != {'usage_enabled'} or type(row.payload['usage_enabled']) is not bool):
        raise ValueError('skill_preferences_invalid')
    return {'revision': row.revision if row else 0, 'usage_enabled': row.payload['usage_enabled'] if row else False}


def replace_preferences(records, *, expected_revision, usage_enabled):
    if type(expected_revision) is not int or expected_revision < 0 or type(usage_enabled) is not bool:
        raise ValueError('skill_preferences_invalid')
    with records.begin() as tx:
        current = preferences(tx)
        if current['revision'] != expected_revision:
            raise ValueError('skill_preferences_conflict')
        if current['usage_enabled'] == usage_enabled:
            return current
        row = tx.put(COLLECTION, 'default', {'usage_enabled': usage_enabled}, expected_revision=expected_revision)
        tx.commit()
        return {'revision': row.revision, **row.payload}
