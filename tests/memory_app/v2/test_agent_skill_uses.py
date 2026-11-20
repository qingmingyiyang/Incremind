from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import sqlite3

import pytest

from tests.memory_app.v2.test_weekly_summary import weekly_env, confirm, publish, summary

PREFERENCES = '/api/v2/skill-sync/preferences'
REPORTS = '/api/v2/skill-sync/reports'


def enable(env):
    response = env.client.get(PREFERENCES)
    assert response.status_code == 200
    response = env.client.put(PREFERENCES, json={'expected_revision': response.json()['revision'], 'usage_enabled': True})
    assert response.status_code == 200 and response.json()['usage_enabled'] is True


def event(env, saved, *, target='codex'):
    receipt = next(row.payload for row in env.records.list('v2_skill_publications')
        if row.payload['kind'] == 'receipt' and row.payload['export_id'] == saved['id'])
    delivery = next(item for item in receipt['deliveries'] if item['target'] == target)
    assert env.client.get('/api/v2/skill-sync/manifest').status_code == 200
    return {'name': delivery['name'], 'time': receipt['at'], 'target': target}


def test_preferences_default_cas_manifest_and_disabled_reports(weekly_env):
    env = weekly_env
    response = env.client.get(PREFERENCES)
    assert response.status_code == 200 and response.json() == {'revision': 0, 'usage_enabled': False}
    saved = publish(env, confirm(env))
    use = event(env, saved)
    before = env.records.change_stamp()
    denied = env.client.post(REPORTS, json={'items': [], 'uses': [use]})
    assert denied.status_code == 403 and denied.json()['detail'] == 'skill_usage_disabled'
    assert env.records.change_stamp() == before
    empty = env.client.post(REPORTS, json={'items': [], 'uses': []})
    assert empty.status_code == 200
    assert empty.json() == {'accepted': 0, 'uses_received': 0, 'uses_recorded': 0, 'uses_duplicates': 0, 'uses_unknown': 0}
    enable(env)
    assert env.client.get('/api/v2/skill-sync/manifest').json()['usage_enabled'] is True
    assert env.client.put(PREFERENCES, json={'expected_revision': 0, 'usage_enabled': False}).status_code == 409


def test_three_field_event_and_strength_are_atomic_and_idempotent(weekly_env):
    env = weekly_env
    enable(env)
    method = confirm(env)
    saved = publish(env, method)
    use = event(env, saved)
    before = env.records.read('recognitions', method['id'])
    result = env.client.post(REPORTS, json={'items': [], 'uses': [use]})
    assert result.status_code == 200
    assert result.json() == {'accepted': 0, 'uses_received': 1, 'uses_recorded': 1, 'uses_duplicates': 0, 'uses_unknown': 0}
    rows = env.records.list('v2_agent_skill_uses')
    assert len(rows) == 1 and dict(rows[0].payload) == use
    usage = env.records.read('v2_usage_insight', method['id'])
    assert usage.payload['agent_count'] == 1 and usage.payload['count'] == 2
    again = env.client.post(REPORTS, json={'items': [], 'uses': [use, use]})
    assert again.status_code == 200 and again.json()['uses_duplicates'] == 2
    assert env.records.read('v2_usage_insight', method['id']) == usage
    assert env.records.read('recognitions', method['id']) == before
    value = summary(env, project_id='alpha')
    assert value['usage_enabled'] is True
    assert value['groups']['published'][0]['usage_counts'] == {'codex': 1, 'claude': 0}


@pytest.mark.parametrize('extra', ['content', 'session_id', 'source_id', 'device_key'])
def test_event_extra_fields_are_rejected_without_writes(weekly_env, extra):
    env = weekly_env
    enable(env)
    use = event(env, publish(env, confirm(env)))
    before = env.records.change_stamp()
    response = env.client.post(REPORTS, json={'items': [], 'uses': [{**use, extra: 'fixture'}]})
    assert response.status_code == 400
    assert env.records.change_stamp() == before


def test_historical_revision_records_fact_without_strengthening_new_body(weekly_env):
    env = weekly_env
    enable(env)
    method = confirm(env)
    saved = publish(env, method)
    use = event(env, saved)
    changed = env.client.patch('/api/v2/library/insights/' + method['id'], json={
        'project_id': 'alpha', 'expected_revision': method['revision'], 'text': '改后的新正文', 'conditions': ['交付之前']})
    assert changed.status_code == 200
    usage = env.records.read('v2_usage_insight', method['id'])
    result = env.client.post(REPORTS, json={'items': [], 'uses': [use]})
    assert result.status_code == 200 and result.json()['uses_recorded'] == 1 and result.json()['uses_unknown'] == 0
    assert env.records.read('v2_usage_insight', method['id']) == usage


def test_revoked_name_reuse_attributes_old_event_to_old_recognition(weekly_env):
    env = weekly_env
    enable(env)
    first = confirm(env)
    published = publish(env, first)
    old_use = event(env, published)
    response = env.client.request('DELETE', '/api/v2/projects/alpha/skill-exports/' + published['id'] + '/publication',
        json={'expected_revision': published['revision']})
    assert response.status_code == 200
    second = confirm(env, text='同名目录对应的另一条认识')
    new = publish(env, second)
    new_use = event(env, new)
    assert old_use['name'] == new_use['name'] and old_use['time'] != new_use['time']
    result = env.client.post(REPORTS, json={'items': [], 'uses': [old_use]})
    assert result.status_code == 200 and result.json()['uses_recorded'] == 1
    assert env.records.read('v2_usage_insight', first['id']).payload['agent_count'] == 1
    assert env.records.read('v2_usage_insight', second['id']).payload.get('agent_count', 0) == 0
    value = summary(env, project_id='alpha')
    assert value['groups']['published'][0]['id'] == second['id']
    assert value['groups']['published'][0]['usage_counts']['codex'] == 0


def test_unmanaged_and_unseen_uses_are_unknown(weekly_env):
    env = weekly_env
    enable(env)
    use = event(env, publish(env, confirm(env)))
    result = env.client.post(REPORTS, json={'items': [], 'uses': [{**use, 'name': 'personal-skill'}]})
    assert result.status_code == 200 and result.json()['uses_unknown'] == 1
    assert len(env.records.list('v2_agent_skill_uses')) == 0


def test_database_failure_rolls_back_event_and_recognition_usage(weekly_env):
    env = weekly_env
    enable(env)
    method = confirm(env)
    use = event(env, publish(env, method))
    original = env.records.read('v2_usage_insight', method['id'])
    with sqlite3.connect(env.records.database_path) as connection:
        connection.execute("""CREATE TRIGGER reject_agent_usage BEFORE UPDATE ON crp_structured_records
            WHEN NEW.collection = 'v2_usage_insight'
            BEGIN SELECT RAISE(ABORT, 'usage write rejected'); END""")
    with pytest.raises(sqlite3.IntegrityError, match='usage write rejected'):
        env.client.post(REPORTS, json={'items': [], 'uses': [use]})
    assert len(env.records.list('v2_agent_skill_uses')) == 0
    assert env.records.read('v2_usage_insight', method['id']) == original


def test_concurrent_duplicate_reports_strengthen_once(weekly_env):
    from backend.memory_app.v2.skills.publications import SkillPublications
    from backend.memory_app.v2.skills.sync import SkillSync
    from backend.memory_app.v2.skill_exports import SkillExports
    env = weekly_env
    enable(env)
    method = confirm(env)
    use = event(env, publish(env, method))
    sync = SkillSync(SkillPublications(SkillExports(env.records, env.service, owner_id='local-user')))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: sync.reports('desktop', [], uses=[use]), range(2)))
    assert sum(row['uses_recorded'] for row in results) == 1
    assert sum(row['uses_duplicates'] for row in results) == 1
    assert env.records.read('v2_usage_insight', method['id']).payload['agent_count'] == 1


def test_later_normal_usage_keeps_agent_count_and_does_not_double_count(weekly_env):
    from backend.memory_app.v2.usage import UsageService, read_usage_count
    env = weekly_env
    enable(env)
    method = confirm(env)
    use = event(env, publish(env, method))
    assert env.client.post(REPORTS, json={'items': [], 'uses': [use]}).status_code == 200
    UsageService(env.records).record_usage('insight', method['id'], 'alpha', 1.0, event_kind='open')
    row = env.records.read('v2_usage_insight', method['id'])
    assert row.payload['count'] == 3 and row.payload['agent_count'] == 1
    assert read_usage_count(env.records, 'insight', method['id'], 'alpha') == 2


def test_unused_uses_publication_time_and_is_hidden_when_disabled(weekly_env):
    from backend.memory_app.v2.skills.use_summary import apply_usage
    from core.storage_provider.sqlite_uow import begin_read
    env = weekly_env
    enable(env)
    method = confirm(env)
    saved = publish(env, method)
    use = event(env, saved)
    value = summary(env, project_id='alpha')
    with begin_read(env.records) as reader:
        enabled, unused = apply_usage(reader, value['groups']['published'],
            reference=datetime.fromisoformat(use['time']) + timedelta(days=61))
        assert enabled and len(unused) == 1
    prefs = env.client.get(PREFERENCES).json()
    assert env.client.put(PREFERENCES, json={'expected_revision': prefs['revision'], 'usage_enabled': False}).status_code == 200
    value = summary(env, project_id='alpha')
    assert not value['usage_enabled'] and value['groups']['unused'] == []
    assert value['groups']['published'][0]['usage_counts'] == {'codex': None, 'claude': None}


def test_missing_real_receipt_is_unknown_without_augmenting_recognition(weekly_env):
    env = weekly_env
    enable(env)
    method = confirm(env)
    saved = publish(env, method)
    use = event(env, saved)
    with env.records.begin() as tx:
        row = next(row for row in tx.list('v2_skill_publications') if row.payload['kind'] == 'receipt')
        tx.delete('v2_skill_publications', row.object_id, expected_revision=row.revision)
        tx.commit()
    original = env.records.read('v2_usage_insight', method['id'])
    result = env.client.post(REPORTS, json={'items': [], 'uses': [use]})
    assert result.status_code == 200 and result.json()['uses_unknown'] == 1
    assert env.records.read('v2_usage_insight', method['id']) == original
    assert len(env.records.list('v2_agent_skill_uses')) == 0


def test_exact_update_and_revoke_boundaries_use_actual_receipt_times(weekly_env):
    env = weekly_env
    enable(env)
    method = confirm(env)
    saved = publish(env, method)
    old_use = event(env, saved)
    revised = env.client.patch('/api/v2/library/insights/' + method['id'], json={
        'project_id': 'alpha', 'expected_revision': method['revision'], 'text': '修订后的实际方法', 'conditions': ['交付之前']})
    assert revised.status_code == 200
    updated = env.client.put('/api/v2/projects/alpha/skill-exports/' + saved['id'] + '/publication',
        json={'expected_revision': saved['revision']})
    assert updated.status_code == 200
    receipt = next(row.payload for row in env.records.list('v2_skill_publications')
        if row.payload['kind'] == 'receipt' and row.payload['action'] == 'update')
    assert env.client.get('/api/v2/skill-sync/manifest').status_code == 200
    new_use = {**old_use, 'time': receipt['at']}
    response = env.client.post(REPORTS, json={'items': [], 'uses': [old_use, new_use]})
    assert response.status_code == 200 and response.json()['uses_recorded'] == 2
    assert env.records.read('v2_usage_insight', method['id']).payload['agent_count'] == 1
    revoked = env.client.request('DELETE', '/api/v2/projects/alpha/skill-exports/' + saved['id'] + '/publication',
        json={'expected_revision': updated.json()['revision']})
    assert revoked.status_code == 200
    at = next(row.payload['at'] for row in env.records.list('v2_skill_publications')
        if row.payload['kind'] == 'receipt' and row.payload['action'] == 'revoke')
    result = env.client.post(REPORTS, json={'items': [], 'uses': [{**old_use, 'time': at}]})
    assert result.status_code == 200 and result.json()['uses_unknown'] == 1


def test_missing_revoke_makes_same_name_intervals_ambiguous(weekly_env):
    env = weekly_env
    enable(env)
    first = publish(env, confirm(env))
    event(env, first)
    assert env.client.request('DELETE', '/api/v2/projects/alpha/skill-exports/' + first['id'] + '/publication',
        json={'expected_revision': first['revision']}).status_code == 200
    second = publish(env, confirm(env, text='另一条同名方法'))
    use = event(env, second)
    with env.records.begin() as tx:
        row = next(row for row in tx.list('v2_skill_publications')
            if row.payload['kind'] == 'receipt' and row.payload['action'] == 'revoke')
        tx.delete('v2_skill_publications', row.object_id, expected_revision=row.revision)
        tx.commit()
    response = env.client.post(REPORTS, json={'items': [], 'uses': [use]})
    assert response.status_code == 200 and response.json()['uses_unknown'] == 1
    assert len(env.records.list('v2_agent_skill_uses')) == 0


def test_manual_forget_keeps_fact_without_automatic_recovery(weekly_env):
    env = weekly_env
    enable(env)
    method = confirm(env)
    use = event(env, publish(env, method))
    assert env.client.post('/api/v2/library/insights/' + method['id'] + '/forget',
        json={'project_id': 'alpha', 'forgotten': True}).status_code == 200
    baseline = env.records.read('v2_usage_insight', method['id'])
    response = env.client.post(REPORTS, json={'items': [], 'uses': [use]})
    assert response.status_code == 200 and response.json()['uses_recorded'] == 1
    assert env.records.read('v2_usage_insight', method['id']) == baseline
    assert env.records.read('recognition_recall_preferences', method['id']).payload['state'] == 'forgotten'


def test_reference_day_is_only_a_read_model_input(weekly_env):
    from backend.memory_app.v2.weekly.summary import WeeklySummary
    env = weekly_env
    enable(env)
    use = event(env, publish(env, confirm(env)))
    at = datetime.fromisoformat(use['time'])
    reader = WeeklySummary(env.library)
    before = env.records.change_stamp()
    assert reader.get('alpha', reference=at + timedelta(days=59))['counts']['unused'] == 0
    assert reader.get('alpha', reference=at + timedelta(days=60))['counts']['unused'] == 1
    assert env.client.get('/api/v2/weekly/summary', params={'project_id': 'alpha'}).json()['counts']['unused'] == 0
    assert env.records.change_stamp() == before


def test_stored_event_with_lost_attribution_is_unknown_not_reliable_zero(weekly_env):
    env = weekly_env
    enable(env)
    use = event(env, publish(env, confirm(env)))
    assert env.client.post(REPORTS, json={'items': [], 'uses': [use]}).json()['uses_recorded'] == 1
    with env.records.begin() as tx:
        receipt = next(row for row in tx.list('v2_skill_publications') if row.payload['kind'] == 'receipt')
        tx.delete('v2_skill_publications', receipt.object_id, expected_revision=receipt.revision)
        tx.commit()
    value = summary(env, project_id='alpha')
    assert value['groups']['published'][0]['usage_counts'] == {'codex': None, 'claude': None}
    assert value['groups']['unused'] == []


def test_legacy_seen_revision_cannot_authorize_a_later_same_name_publication(weekly_env):
    env = weekly_env
    enable(env)
    first = publish(env, confirm(env))
    old = event(env, first)
    assert env.client.request('DELETE', '/api/v2/projects/alpha/skill-exports/' + first['id'] + '/publication',
        json={'expected_revision': first['revision']}).status_code == 200
    second_method = confirm(env, text='后来才发布的同名方法')
    second = publish(env, second_method)
    with env.records.begin() as tx:
        for row in tx.list('v2_skill_sync_states'):
            if row.payload.get('name') == old['name'] and row.payload.get('target') == old['target']:
                tx.put('v2_skill_sync_states', row.object_id,
                    {key: value for key, value in row.payload.items() if key != 'seen_publications'},
                    expected_revision=row.revision)
        for row in tx.list('v2_skill_publications'):
            if row.payload['kind'] == 'receipt' and row.payload['export_id'] == first['id']:
                tx.delete('v2_skill_publications', row.object_id, expected_revision=row.revision)
        tx.commit()
    receipt = next(row.payload for row in env.records.list('v2_skill_publications')
        if row.payload['kind'] == 'receipt' and row.payload['export_id'] == second['id'])
    response = env.client.post(REPORTS, json={'items': [], 'uses': [{**old, 'time': receipt['at']}]})
    assert response.status_code == 200 and response.json()['uses_unknown'] == 1
    assert len(env.records.list('v2_agent_skill_uses')) == 0
    assert env.records.read('v2_usage_insight', second_method['id']).payload.get('agent_count', 0) == 0
