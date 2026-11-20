import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import yaml

from backend.recognition import RecognitionService, WorkScope
from core.storage_provider import SQLiteStructuredRecordStore
from backend.memory_app.v2.external_agent_settings import replace_external_agent_settings
from backend.memory_app.v2.library import install_library_routes
from backend.memory_app.v2.skill_export_routes import install_skill_export_routes

BASE = '/api/v2/projects/alpha/skill-exports'
MANIFEST = '/api/v2/skill-sync/manifest'


@pytest.fixture
def publication_env(tmp_path):
    records = SQLiteStructuredRecordStore(tmp_path / 'records.sqlite3')
    service = RecognitionService(records)
    app = FastAPI()
    app.state.deployment = SimpleNamespace(mode='desktop')
    install_library_routes(app, records=records, service=service)
    install_skill_export_routes(app, records=records, service=service, models=None)
    replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
        'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=0)
    with TestClient(app) as client:
        yield records, service, client


def candidate(env, *, content='交付之前核对来源。'):
    _, service, _ = env
    scope = WorkScope('local-user', 'alpha')
    evidence = service.stage_experience(scope=scope, content='本人确认的方法依据。')
    return service.propose(scope=scope, content=content, conditions=['交付之前'],
        source_experience_ids=[evidence])


def confirmed(env):
    proposed = candidate(env)
    response = env[2].post('/api/v2/library/insights/' + proposed.id + '/confirm',
        json={'project_id': 'alpha', 'expected_revision': proposed.revision})
    assert response.status_code == 200
    return response.json()


def publish(env, method):
    return env[2].post(BASE, json={'sources': [{'id': method['id'],
        'revision': method['revision']}], 'publish': True})


def test_confirmation_does_not_publish_and_pending_cannot_publish(publication_env):
    env = publication_env
    proposed = candidate(env)
    result = publish(env, {'id': proposed.id, 'revision': proposed.revision})
    assert result.status_code == 409
    assert len(env[0].list('v2_skill_publications')) == 0
    confirmed(env)
    assert len(env[0].list('v2_skill_publications')) == 0


def test_publication_manifest_receipt_and_explicit_revoke(publication_env):
    env = publication_env
    method = confirmed(env)
    response = publish(env, method)
    assert response.status_code == 200
    saved = response.json()
    manifest = env[2].get(MANIFEST)
    assert manifest.status_code == 200
    items = manifest.json()['items']
    assert {item['target'] for item in items} == {'codex', 'claude'}
    assert {item['name'] for item in items} == {'incremind-recognit'}
    for item in items:
        header = yaml.safe_load(item['content'].split('---', 2)[1])
        assert header['name'] == item['name']
        assert header['description'] == '交付之前'
        assert method['text'] in item['content']
        assert item['content'].rstrip().endswith('<!-- managed-by: incremind; revision: 1 -->')
    facts = [row for row in env[0].list('v2_skill_publications') if row.payload['kind'] == 'receipt']
    assert len(facts) == 1
    assert facts[0].payload['action'] == 'publish'
    assert set(facts[0].payload['targets']) == {'codex', 'claude'}
    revoked = env[2].request('DELETE', BASE + '/' + saved['id'] + '/publication',
        json={'expected_revision': saved['revision']})
    assert revoked.status_code == 200
    assert env[2].get(MANIFEST).json()['items'] == []
    assert len([row for row in env[0].list('v2_skill_publications') if row.payload['kind'] == 'receipt']) == 2


def test_default_names_conflict_without_overwriting_first_content(publication_env):
    env = publication_env
    first = confirmed(env)
    assert publish(env, first).status_code == 200
    before = env[2].get(MANIFEST).json()['items']
    second = confirmed(env)
    assert second['id'] != first['id']
    response = publish(env, second)
    assert response.status_code == 409
    assert response.json()['detail'] == 'skill_publication_name_conflict'
    assert env[2].get(MANIFEST).json()['items'] == before


def test_edit_keeps_frozen_publication_until_explicit_update(publication_env):
    env = publication_env
    method = confirmed(env)
    saved = publish(env, method).json()
    old = env[2].get(MANIFEST).json()['items']
    edited = env[2].patch('/api/v2/library/insights/' + method['id'], json={
        'project_id': 'alpha', 'expected_revision': method['revision'],
        'text': '交付之前逐项核对来源和条件。', 'conditions': ['交付之前']})
    assert edited.status_code == 200
    current = env[2].get(MANIFEST).json()['items']
    assert all(item['needs_update'] for item in current)
    assert [item['content'] for item in current] == [item['content'] for item in old]
    update = env[2].put(BASE + '/' + saved['id'] + '/publication',
        json={'expected_revision': saved['revision']})
    assert update.status_code == 200
    changed = env[2].get(MANIFEST).json()['items']
    assert all(not item['needs_update'] and edited.json()['text'] in item['content'] for item in changed)
    facts = [row.payload for row in env[0].list('v2_skill_publications') if row.payload['kind'] == 'receipt']
    assert {row['action'] for row in facts} == {'publish', 'update'}
    assert next(row for row in facts if row['action'] == 'update')['sources'][0]['revision'] == edited.json()['revision']


def test_sync_reports_discard_unknown_names(publication_env):
    env = publication_env
    assert publish(env, confirmed(env)).status_code == 200
    item = env[2].get(MANIFEST).json()['items'][0]
    response = env[2].post('/api/v2/skill-sync/reports', json={'items': [
        {'name': item['name'], 'target': item['target'], 'revision': item['revision'],
            'result': 'written', 'directory_names': [item['name'], 'personal-skill']},
        {'name': 'personal-skill', 'target': 'codex', 'revision': 1,
            'result': 'conflict', 'directory_names': ['personal-skill']}]})
    assert response.status_code == 200
    rows = [row for row in env[0].list('v2_skill_sync_states') if row.payload['kind'] == 'report']
    assert len(rows) == 1
    assert rows[0].payload['device_id'] == 'desktop'
    assert rows[0].payload['directory_names'] == [item['name']]
    assert 'personal-skill' not in json.dumps([dict(row.payload) for row in rows])


def settings(env, *, codex=True, claude=True):
    from backend.memory_app.v2.external_agent_settings import external_agent_settings
    current = external_agent_settings(env[0])
    replace_external_agent_settings(env[0], {'allow_remote': True, 'include_profile': False,
        'daily_limit': 200, 'clients': {'codex': codex, 'claude': claude}}, expected_revision=current['revision'])


def test_each_target_permission_is_rechecked_without_writing_action_receipts(publication_env):
    env = publication_env
    assert publish(env, confirmed(env)).status_code == 200
    settings(env, codex=False)
    assert {item['target'] for item in env[2].get(MANIFEST).json()['items']} == {'claude'}
    settings(env, codex=False, claude=False)
    assert env[2].get(MANIFEST).json()['items'] == []
    response = publish(env, confirmed(env))
    assert response.status_code == 409
    assert response.json()['detail'] == 'skill_publication_egress_disabled'
    assert len([row for row in env[0].list('v2_skill_publications') if row.payload['kind'] == 'receipt']) == 1


def test_private_project_is_removed_and_cannot_publish(publication_env):
    from backend.memory_app.v2.privacy import set_private_project
    env = publication_env
    assert publish(env, confirmed(env)).status_code == 200
    set_private_project(env[0], 'alpha', True, 0)
    assert env[2].get(MANIFEST).json()['items'] == []
    response = publish(env, confirmed(env))
    assert response.status_code == 409


def test_private_source_is_removed_and_cannot_publish(publication_env):
    from backend.memory_app.source_egress import SourceEgressService
    env = publication_env
    method = confirmed(env)
    assert publish(env, method).status_code == 200
    row = env[0].read('recognitions', method['id'])
    source = row.payload['source_experience_ids'][0]
    SourceEgressService(env[0]).set_policy(WorkScope('local-user', 'alpha'), 'experience', source, 1, 0, [])
    assert env[2].get(MANIFEST).json()['items'] == []
    assert publish(env, method).status_code == 409


def test_manual_forget_removes_publication(publication_env):
    env = publication_env
    method = confirmed(env)
    assert publish(env, method).status_code == 200
    response = env[2].post('/api/v2/library/insights/' + method['id'] + '/forget',
        json={'project_id': 'alpha', 'forgotten': True})
    assert response.status_code == 200
    assert env[2].get(MANIFEST).json()['items'] == []
    rows = [row for row in env[0].list('v2_skill_publications') if row.payload['kind'] == 'publication']
    assert all(row.payload['needs_update'] for row in rows)


def test_automatic_forget_preserves_explicit_publication(publication_env):
    env = publication_env
    method = confirmed(env)
    assert publish(env, method).status_code == 200
    # 自动降权的真实旁路格式，正文和确认事实保持不变。
    with env[0].begin() as tx:
        tx.put('recognition_recall_preferences', method['id'], {'id': method['id'],
            'user_id': 'local-user', 'project_id': 'alpha', 'state': 'forgotten', 'by': 'auto',
            'changed_at': '2026-11-18T00:00:00+00:00'}, expected_revision=0)
        tx.commit()
    items = env[2].get(MANIFEST).json()['items']
    assert len(items) == 2 and all(not item['needs_update'] for item in items)


def reviewed_export(env, method, name):
    from tests.memory_app.v2.test_skill_exports import draft
    response = env[2].post(BASE, json={'sources': [{'id': method['id'], 'revision': method['revision']}],
        'document': {**draft(), 'name': name}})
    assert response.status_code == 200
    saved = response.json()
    reviewed = env[2].post(BASE + '/' + saved['id'] + '/review',
        json={'expected_revision': saved['revision']})
    assert reviewed.status_code == 200
    return reviewed.json()


def test_thirty_per_target_limit_and_revoke_releases_capacity(publication_env):
    env = publication_env
    method = confirmed(env)
    saved = []
    for index in range(31):
        draft = reviewed_export(env, method, 'reviewed-method-' + str(index))
        response = env[2].put(BASE + '/' + draft['id'] + '/publication',
            json={'expected_revision': draft['revision']})
        if index == 30:
            assert response.status_code == 409
            assert response.json()['detail'] == 'skill_publication_limit'
            last = draft
        else:
            assert response.status_code == 200
            saved.append(response.json())
    assert len(env[2].get(MANIFEST).json()['items']) == 60
    response = env[2].request('DELETE', BASE + '/' + saved[0]['id'] + '/publication',
        json={'expected_revision': saved[0]['revision']})
    assert response.status_code == 200
    response = env[2].put(BASE + '/' + last['id'] + '/publication',
        json={'expected_revision': last['revision']})
    assert response.status_code == 200
    assert len(env[2].get(MANIFEST).json()['items']) == 60


def test_receipt_history_projects_real_publication_action(publication_env, tmp_path):
    from backend.memory_app.v2.receipt_history import ReceiptHistory
    env = publication_env
    method = confirmed(env)
    assert publish(env, method).status_code == 200
    history = ReceiptHistory(env[0], tmp_path)
    rows = [row for row in history.collect() if row['origin']['kind'] == 'skill_publication']
    assert len(rows) == 1
    assert rows[0]['action'] == 'publish' and set(rows[0]['clients']) == {'codex', 'claude'}
    assert rows[0]['_materials'] == [{'type': 'recognition', 'id': method['id'],
        'revision': method['revision'], 'project_id': 'alpha'}]


def test_publication_transaction_rolls_back_draft_targets_and_receipt_on_database_failure(publication_env):
    import sqlite3
    env = publication_env
    method = confirmed(env)
    with sqlite3.connect(env[0].database_path) as connection:
        connection.execute("""CREATE TRIGGER reject_publication BEFORE INSERT ON crp_structured_records
            WHEN NEW.collection = 'v2_skill_publications'
            AND json_extract(NEW.payload_json, '$.target') = 'claude'
            BEGIN SELECT RAISE(ABORT, 'publication write rejected'); END""")
    with pytest.raises(sqlite3.IntegrityError, match='publication write rejected'):
        publish(env, method)
    assert len(env[0].list('v2_skill_publications')) == 0
    assert len(env[0].list('v2_skill_exports')) == 0


@pytest.mark.parametrize('scene', ['', [], 12])
def test_publication_rejects_invalid_scene_without_writing(publication_env, scene):
    env = publication_env
    method = confirmed(env)
    response = env[2].post(BASE, json={'sources': [{'id': method['id'], 'revision': method['revision']}],
        'publish': True, 'scene': scene})
    assert response.status_code == 400
    assert len(env[0].list('v2_skill_exports')) == 0


def test_sync_report_removal_is_bound_to_device_manifest_history(publication_env):
    env = publication_env
    saved = publish(env, confirmed(env)).json()
    item = env[2].get(MANIFEST).json()['items'][0]
    assert env[2].request('DELETE', BASE + '/' + saved['id'] + '/publication',
        json={'expected_revision': saved['revision']}).status_code == 200
    assert env[2].get(MANIFEST).json()['items'] == []
    response = env[2].post('/api/v2/skill-sync/reports', json={'items': [{
        'name': item['name'], 'target': item['target'], 'revision': item['revision'],
        'result': 'removed', 'directory_names': []}]})
    assert response.status_code == 200 and response.json()['accepted'] == 1


def test_review_and_cas_are_required_for_edited_drafts(publication_env):
    env = publication_env
    method = confirmed(env)
    saved = publish(env, method).json()
    from tests.memory_app.v2.test_skill_exports import draft
    edited = env[2].patch(BASE + '/' + saved['id'], json={
        'expected_revision': saved['revision'], 'document': draft()})
    assert edited.status_code == 200
    denied = env[2].put(BASE + '/' + saved['id'] + '/publication',
        json={'expected_revision': edited.json()['revision']})
    assert denied.status_code == 409 and denied.json()['detail'] == 'skill_review_required'
    stale = env[2].request('DELETE', BASE + '/' + saved['id'] + '/publication',
        json={'expected_revision': saved['revision']})
    assert stale.status_code == 409


def test_old_published_source_privacy_is_checked_after_source_replacement(publication_env):
    from backend.memory_app.source_egress import SourceEgressService
    env = publication_env
    method = confirmed(env)
    assert publish(env, method).status_code == 200
    scope = WorkScope('local-user', 'alpha')
    old = env[0].read('recognitions', method['id']).payload['source_experience_ids'][0]
    new = env[1].stage_experience(scope=scope, content='替换后的公开依据。')
    edited = env[1].revise(scope=scope, recognition_id=method['id'], expected_revision=method['revision'],
        content='新依据的方法正文。', source_experience_ids=[new])
    authority = SourceEgressService(env[0])
    authority.set_policy(scope, 'experience', old, 1, 0, [])
    # 当前认识的来源公开；清单还须保护已经发布的旧正文所含来源。
    authority.require(authority.snapshot(scope, [{'type': 'recognition', 'id': edited.id,
        'revision': edited.revision}]), 'generation')
    assert env[2].get(MANIFEST).json()['items'] == []


def test_missing_draft_excludes_only_its_own_manifest_entries(publication_env):
    env = publication_env
    method = confirmed(env)
    saved = publish(env, method).json()
    reviewed = reviewed_export(env, method, 'another-reviewed-method')
    response = env[2].put(BASE + '/' + reviewed['id'] + '/publication',
        json={'expected_revision': reviewed['revision']})
    assert response.status_code == 200
    with env[0].begin() as tx:
        tx.delete('v2_skill_exports', saved['id'], expected_revision=saved['revision'])
        tx.commit()
    result = env[2].get(MANIFEST)
    assert result.status_code == 200
    assert {item['name'] for item in result.json()['items']} == {'another-reviewed-method'}
