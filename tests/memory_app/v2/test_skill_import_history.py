from core.storage_provider.sqlite_uow import begin_read
import pytest
from tests.memory_app.v2.test_agent_skill_uses import enable, event, REPORTS
from tests.memory_app.v2.test_weekly_summary import weekly_env, confirm, publish, summary


def imported(env, *, target='codex', name='review-method', content=None, relative_path=None):
    from backend.memory_app.v2.skills.imports import SkillImports
    from backend.memory_app.v2.skill_exports import SkillExports
    from backend.memory_app.v2.skills.publications import SkillPublications
    content = content or ('\ufeff---\r\nname: ' + name
        + '\r\ndescription: Delivery review\r\n---\r\n\r\nCheck sources.  \r\n')
    exports = SkillExports(env.records, env.service, owner_id='local-user')
    imports = SkillImports(exports, SkillPublications(exports))
    inventory = imports.ingest(target, [(relative_path or name + '/SKILL.md', content.encode('utf-8'))])
    original = next(item for item in inventory['items'] if item['name'] == name and item['target'] == target)
    adopted = imports.adopt(original['id'], expected_revision=original['revision'])
    return original, adopted['export'], content


def test_import_and_recognition_histories_record_real_events_without_cross_enhancement(weekly_env):
    from backend.memory_app.v2.skills.use_history import UseHistory
    env = weekly_env
    enable(env)
    method = confirm(env)
    normal = publish(env, method)
    original, saved, content = imported(env)
    normal_use, imported_use = event(env, normal), event(env, saved)
    with begin_read(env.records) as reader:
        history = UseHistory(reader)
        assert history.valid
        interval = history.resolve(imported_use)
        assert interval['source_type'] == 'import'
        assert interval['import_source'] == {'id': original['id'], 'revision': original['revision']}
        assert interval['sources'] == []
    before = {row.object_id: row for row in env.records.list('recognitions')}
    response = env.client.post(REPORTS, json={'items': [], 'uses': [normal_use, imported_use]})
    assert response.status_code == 200
    assert response.json()['uses_recorded'] == 2 and response.json()['uses_unknown'] == 0
    assert env.records.read('v2_usage_insight', method['id']).payload['agent_count'] == 1
    assert {row.object_id: row for row in env.records.list('recognitions')} == before
    assert {tuple(sorted(row.payload)) for row in env.records.list('v2_agent_skill_uses')} == {('name', 'target', 'time')}
    receipt = next(row.payload for row in env.records.list('v2_skill_publications')
        if row.payload.get('kind') == 'receipt' and row.payload['export_id'] == saved['id'])
    assert receipt['sources'] == [] and receipt['policy_versions'] == {}
    assert all(item['content'] == content and item['sources'] == [] for item in receipt['deliveries'])
    assert summary(env, project_id='alpha')['groups']['published'][0]['usage_counts']['codex'] == 1


def test_reimport_pointer_does_not_replace_frozen_import_publication(weekly_env):
    from backend.memory_app.v2.skills.imports import SkillImports
    from backend.memory_app.v2.skill_exports import SkillExports
    from backend.memory_app.v2.skills.publications import SkillPublications
    from backend.memory_app.v2.skills.use_history import UseHistory
    env = weekly_env
    enable(env)
    original, saved, _ = imported(env)
    use = event(env, saved)
    newer = ('---\nname: review-method\ndescription: A different version\n---\n\nNew body.\n').encode('utf-8')
    exports = SkillExports(env.records, env.service, owner_id='local-user')
    SkillImports(exports, SkillPublications(exports)).ingest('codex', [('review-method/SKILL.md', newer)])
    with begin_read(env.records) as reader:
        history = UseHistory(reader)
        assert history.valid
        assert history.resolve(use)['import_source']['id'] == original['id']
    response = env.client.post(REPORTS, json={'items': [], 'uses': [use, use]})
    assert response.status_code == 200
    assert response.json()['uses_recorded'] == response.json()['uses_duplicates'] == 1
    assert env.records.list('recognitions') == ()


def test_import_conflict_is_readable_globally_and_in_its_project_without_recognition(weekly_env):
    from backend.memory_app.v2.skill_exports import SkillExports
    from backend.memory_app.v2.skills.publications import SkillPublications
    from backend.memory_app.v2.skills.sync import SkillSync
    env = weekly_env
    original, saved, _ = imported(env, relative_path='nested/real-folder/SKILL.md')
    sync = SkillSync(SkillPublications(SkillExports(env.records, env.service, owner_id='local-user')))
    item = next(item for item in sync.manifest('import-device')['items'] if item['export_id'] == saved['id'])
    response = sync.reports('import-device', [{'target': 'codex', 'name': item['name'], 'revision': item['revision'],
        'result': 'conflict', 'directory_names': ['nested/real-folder']}])
    assert response['accepted'] == 1
    before = env.records.change_stamp()
    for params in ({}, {'project_id': original['project_id']}):
        value = summary(env, **params)
        assert value['counts']['conflicts'] == 1
        conflict = value['groups']['conflicts'][0]
        assert conflict['recognitions'] == []
        association = conflict['publications'][0]
        assert association['export_id'] == saved['id'] and association['expected_revision'] == saved['revision']
        assert association['source_import_id'] == original['id']
    assert summary(env, project_id='unrelated')['counts']['conflicts'] == 0
    assert summary(env, project_id=original['project_id'], scene='unrelated')['counts']['conflicts'] == 0
    assert env.records.change_stamp() == before


@pytest.mark.parametrize('field,value', [('source_import_revision', 2), ('source_import_id', 'missing-import')])
def test_import_receipt_requires_actual_draft_source_binding(weekly_env, field, value):
    from backend.memory_app.v2.skills.receipts import publication_receipts
    env = weekly_env
    _, saved, _ = imported(env)
    with env.records.begin() as tx:
        row = tx.read('v2_skill_exports', saved['id'])
        tx.put(row.collection, row.object_id, {**row.payload, field: value}, expected_revision=row.revision)
        tx.commit()
    with pytest.raises(ValueError, match='skill_publication_receipt_invalid'):
        publication_receipts(env.records)
    assert summary(env)['counts']['published'] == 0


def test_modified_import_snapshot_cannot_authenticate_historical_content(weekly_env):
    from backend.memory_app.v2.skills.receipts import publication_receipts
    env = weekly_env
    original, _, _ = imported(env)
    with env.records.begin() as tx:
        row = tx.read('v2_skill_imports', original['id'])
        tx.put(row.collection, row.object_id, {**row.payload, 'content': 'changed'}, expected_revision=row.revision)
        tx.commit()
    with pytest.raises(ValueError, match='skill_publication_receipt_invalid'):
        publication_receipts(env.records)
    assert summary(env)['counts']['published'] == 0


def test_cross_target_import_withdrawal_keeps_delayed_use_in_original_interval(weekly_env):
    from backend.memory_app.v2.skills.use_history import UseHistory, event_time
    env = weekly_env
    enable(env)
    original, saved, _ = imported(env)
    first_use = event(env, saved)
    path = '/api/v2/projects/' + original['project_id'] + '/skill-exports/' + saved['id'] + '/publication'
    second = env.client.put(path, json={'expected_revision': saved['revision'], 'target': 'claude'})
    assert second.status_code == 200
    withdrawn = env.client.request('DELETE', path, json={'expected_revision': second.json()['revision']})
    assert withdrawn.status_code == 200
    with begin_read(env.records) as reader:
        history = UseHistory(reader)
        assert history.valid and len(history.intervals) == 2
        assert {item['target'] for item in history.intervals} == {'codex', 'claude'}
        assert all(item['end'] is not None for item in history.intervals)
        assert history.resolve(first_use)['import_source']['id'] == original['id']
        endpoint = max(item['end'] for item in history.intervals).isoformat()
        assert history.resolve({**first_use, 'time': endpoint}) is None
        assert event_time(first_use['time']) < event_time(endpoint)
    result = env.client.post(REPORTS, json={'items': [], 'uses': [first_use]})
    assert result.status_code == 200 and result.json()['uses_recorded'] == 1
    assert not env.records.list('v2_usage_insight')
