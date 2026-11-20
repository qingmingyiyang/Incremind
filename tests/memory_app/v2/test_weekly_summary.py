from dataclasses import dataclass

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.memory_app.source_egress import recognition_service
from backend.memory_app.workspace import install_workspace_routes
from backend.memory_app.v2.external_agent_settings import replace_external_agent_settings
from backend.memory_app.v2.library import LibraryRead, install_library_routes
from backend.memory_app.v2.links import InsightLinks
from backend.memory_app.v2.projects import assign_scene
from backend.memory_app.v2.skill_export_routes import install_skill_export_routes
from backend.recognition import WorkScope
from core.document_engine import SQLiteDocumentRepository
from core.storage_provider import SQLiteStructuredRecordStore

SUMMARY = '/api/v2/weekly/summary'
GROUPS = {'pending', 'needs_update', 'conflicts', 'contradictions', 'unused', 'published'}


@dataclass
class WeeklyEnvironment:
    records: SQLiteStructuredRecordStore
    service: object
    client: TestClient
    library: LibraryRead


@pytest.fixture
def weekly_env(tmp_path):
    from backend.memory_app.v2.weekly.summary import install_weekly_routes
    records = SQLiteStructuredRecordStore(tmp_path / '.rebuild-data' / 'structured-records.sqlite3')
    service = recognition_service(records)
    documents = SQLiteDocumentRepository(records)
    app = FastAPI()
    workspace = install_workspace_routes(app, runtime_root=tmp_path, records=records,
        models=None, documents=documents, service=service)
    install_library_routes(app, records=records, service=service, documents=documents, workspace=workspace)
    install_skill_export_routes(app, records=records, service=service, models=None)
    library = LibraryRead(records, service, documents, workspace)
    install_weekly_routes(app, library=library, models=None)
    replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
        'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=0)
    # 领域路由测试不启动问答后台任务，完整服务器组合另行验收。
    client = TestClient(app)
    try:
        yield WeeklyEnvironment(records, service, client, library)
    finally:
        client.close()


def propose(env, project='alpha', *, text='交付前核对来源', scene=None):
    scope = WorkScope('local-user', project)
    evidence = env.service.stage_experience(scope=scope, content='本次独立方法依据')
    candidate = env.service.propose(scope=scope, content=text, conditions=['交付之前'],
        source_experience_ids=[evidence])
    if scene:
        assign_scene(env.records, 'candidate', candidate.id, project, scene)
    return candidate


def confirm(env, project='alpha', *, scene=None, text='交付前核对来源'):
    candidate = propose(env, project, text=text, scene=scene)
    response = env.client.post('/api/v2/library/insights/' + candidate.id + '/confirm',
        json={'project_id': project, 'expected_revision': candidate.revision})
    assert response.status_code == 200
    return response.json()


def publish(env, method, project='alpha', *, name=None, sources=None):
    path = '/api/v2/projects/' + project + '/skill-exports'
    sources = sources or [{'id': method['id'], 'revision': method['revision']}]
    if name:
        from tests.memory_app.v2.test_skill_exports import draft
        response = env.client.post(path, json={'sources': sources, 'scene': method['scene'],
            'document': {**draft(tuple(range(1, len(sources) + 1))), 'name': name}})
        assert response.status_code == 200
        saved = response.json()
        reviewed = env.client.post(path + '/' + saved['id'] + '/review',
            json={'expected_revision': saved['revision']})
        assert reviewed.status_code == 200
        response = env.client.put(path + '/' + saved['id'] + '/publication',
            json={'expected_revision': reviewed.json()['revision']})
    else:
        response = env.client.post(path, json={'sources': sources, 'scene': method['scene'], 'publish': True})
    assert response.status_code == 200
    return response.json()


def summary(env, **params):
    response = env.client.get(SUMMARY, params=params)
    assert response.status_code == 200
    value = response.json()
    assert set(value['counts']) == GROUPS and set(value['groups']) == GROUPS
    assert value['counts'] == {key: len(rows) for key, rows in value['groups'].items()}
    return value


def test_empty_summary_has_null_metrics_and_creates_no_records(weekly_env):
    env = weekly_env
    before = env.records.change_stamp()
    value = summary(env)
    assert value['counts'] == dict.fromkeys(GROUPS, 0)
    assert value['overall_counts'] == value['counts']
    assert value['most_pending_project_id'] is None
    assert value['metrics'] == {'inputs': 0, 'confirmed': 0, 'used_methods': None,
        'median_days_to_first_use': None}
    assert value['usage_enabled'] is False
    assert env.records.change_stamp() == before
    assert len(env.records.list('v2_projects')) == 0
    assert len(env.records.list('v2_skill_sync_states')) == 0


def test_project_scene_and_inbox_match_existing_review_queue_and_keep_global_totals(weekly_env):
    env = weekly_env
    a = propose(env, scene='交付')
    propose(env, scene='阅读', text='阅读时记录条件')
    propose(env, 'beta')
    propose(env, 'inbox')
    propose(env, 'inbox')
    current = env.client.get('/api/v2/library/insights', params={'project_id': 'alpha', 'scene': '交付'}).json()
    before = env.records.change_stamp()
    scoped = summary(env, project_id='alpha', scene='交付')
    assert scoped['counts']['pending'] == current['counts']['pending'] == 1
    assert [row['id'] for row in scoped['groups']['pending']] == [a.id]
    assert scoped['overall_counts']['pending'] == 5
    assert scoped['most_pending_project_id'] == 'alpha'
    inbox = summary(env, project_id='inbox')
    assert inbox['counts']['pending'] == 2
    assert inbox['overall_counts'] == scoped['overall_counts']
    assert summary(env, project_id='alpha', q='阅读')['counts']['pending'] == 1
    assert env.records.change_stamp() == before


def test_weekly_reads_do_not_confirm_or_publish_pending_recognitions(weekly_env):
    env = weekly_env
    candidate = propose(env)
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    assert value['counts']['pending'] == 1
    assert env.records.read('recognition_candidates', candidate.id).payload['state'] == 'pending'
    assert len(env.records.list('recognitions')) == 0
    assert len(env.records.list('v2_skill_publications')) == 0
    assert env.records.change_stamp() == before


def test_confirmed_methods_and_dual_target_multiple_drafts_are_deduplicated(weekly_env):
    env = weekly_env
    method = confirm(env)
    first = publish(env, method)
    second = publish(env, method, name='reviewed-independent-name')
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    assert value['counts']['pending'] == 0 and value['counts']['published'] == 1
    row = value['groups']['published'][0]
    assert row['id'] == method['id'] and len(row['publications']) == 4
    assert {item['target'] for item in row['publications']} == {'codex', 'claude'}
    assert {item['export_id']: item['expected_revision'] for item in row['publications']} == {
        first['id']: first['revision'], second['id']: second['revision']}
    assert all(item['source_recognitions'] == [{'id': method['id'], 'revision': method['revision']}]
        for item in row['publications'])
    # 发布操作按 export_id 一次，不能按双目标关联重复执行同一用户动作。
    assert len({item['export_id'] for item in row['publications']}) == 2
    assert env.records.change_stamp() == before
    assert len(env.records.list('v2_skill_sync_states')) == 0
    for identity, revision in {item['export_id']: item['expected_revision'] for item in row['publications']}.items():
        updated = env.client.put('/api/v2/projects/alpha/skill-exports/' + identity + '/publication',
            json={'expected_revision': revision})
        assert updated.status_code == 200
    receipts = [item for item in env.records.list('v2_skill_publications') if item.payload['kind'] == 'receipt']
    assert len(receipts) == 4 and sum(item.payload['action'] == 'update' for item in receipts) == 2


def test_source_revision_changes_are_derived_without_touching_publication_flags(weekly_env):
    env = weekly_env
    method = confirm(env)
    saved = publish(env, method)
    edited = env.client.patch('/api/v2/library/insights/' + method['id'], json={
        'project_id': 'alpha', 'expected_revision': method['revision'],
        'text': '交付前核对原文与适用条件', 'conditions': ['交付之前']})
    assert edited.status_code == 200
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    assert value['counts']['needs_update'] == 1
    entries = value['groups']['needs_update'][0]['publications']
    assert all(item['needs_update'] and item['expected_revision'] == saved['revision'] for item in entries)
    assert all(not row.payload['needs_update'] for row in env.records.list('v2_skill_publications')
        if row.payload['kind'] == 'publication')
    assert env.records.change_stamp() == before


def test_conflicts_deduplicate_project_directory_target_and_ignore_device_heartbeats(weekly_env):
    env = weekly_env
    method = confirm(env)
    saved = publish(env, method)
    name = 'incremind-recognit'
    from backend.memory_app.v2.skills.publications import SkillPublications
    from backend.memory_app.v2.skills.sync import SkillSync
    from backend.memory_app.v2.skill_exports import SkillExports
    sync = SkillSync(SkillPublications(SkillExports(env.records, env.service, owner_id='local-user')))
    for device in ('one', 'two'):
        sync.manifest(device)
        assert sync.reports(device, [{'target': 'codex', 'name': name, 'result': 'conflict',
            'revision': 1, 'directory_names': [name]}])['accepted'] == 1
    with env.records.begin() as tx:
        tx.put('v2_skill_sync_states', 'heartbeat', {'kind': 'device', 'owner_id': 'local-user',
            'device_id': 'heartbeat', 'target': 'claude', 'name': name, 'result': 'conflict', 'revision': 1,
            'directory_names': [name], 'at': '2026-11-18T00:00:00+00:00'}, expected_revision=0)
        tx.commit()
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    assert value['counts']['conflicts'] == 1
    row = value['groups']['conflicts'][0]
    assert row['name'] == name and row['target'] == 'codex' and row['project_id'] == 'alpha'
    assert {device['device_id'] for device in row['devices']} == {'one', 'two'}
    assert {item['export_id'] for item in row['publications']} == {saved['id']}
    assert env.records.change_stamp() == before


def test_refutes_connections_are_counted_once_per_recognition_pair(weekly_env):
    env = weekly_env
    a, b = confirm(env), confirm(env, text='交付前保留另一种意见')
    links = InsightLinks(env.records, env.service)
    proposal = links.propose('alpha', a['id'], b['id'], 'refutes', '两条认识适用条件相同但结论冲突')
    links.review('alpha', proposal['id'], proposal['revision'], True)
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    assert value['counts']['contradictions'] == 1
    row = value['groups']['contradictions'][0]
    assert {row['left']['id'], row['right']['id']} == {a['id'], b['id']}
    assert row['kind'] == 'refutes'
    assert env.records.change_stamp() == before


def test_scene_requires_a_project(weekly_env):
    assert weekly_env.client.get(SUMMARY, params={'scene': '交付'}).status_code == 400


def test_multi_source_publication_preserves_both_recognition_relationships(weekly_env):
    env = weekly_env
    a, b = confirm(env), confirm(env, text='交付之前先检查适用条件')
    descriptors = [{'id': item['id'], 'revision': item['revision']} for item in (a, b)]
    saved = publish(env, a, name='combined-reviewed-method', sources=descriptors)
    current = env.client.get('/api/v2/projects/alpha/skill-exports/' + saved['id'])
    assert current.status_code == 200 and current.json()['needs_update'] is False
    value = summary(env, project_id='alpha')
    assert value['counts']['published'] == 2
    for row in value['groups']['published']:
        assert len(row['publications']) == 2
        assert {item['export_id'] for item in row['publications']} == {saved['id']}
        assert all(item['source_recognitions'] == descriptors for item in row['publications'])
    edited = env.client.patch('/api/v2/library/insights/' + b['id'], json={
        'project_id': 'alpha', 'expected_revision': b['revision'],
        'text': '交付之前完整核对适用条件', 'conditions': ['交付之前']})
    assert edited.status_code == 200
    before = env.records.change_stamp()
    assert summary(env, project_id='alpha')['counts']['needs_update'] == 2
    assert env.records.change_stamp() == before
    from backend.memory_app.source_egress import SourceEgressService
    source = env.records.read('recognitions', b['id']).payload['source_experience_ids'][0]
    SourceEgressService(env.records).set_policy(WorkScope('local-user', 'alpha'), 'experience', source, 1, 0, [])
    before = env.records.change_stamp()
    unavailable = summary(env, project_id='alpha')
    assert unavailable['counts']['needs_update'] == 2
    assert all(item['unavailable_reason'] is not None for row in unavailable['groups']['needs_update']
        for item in row['publications'])
    assert env.records.change_stamp() == before


def test_target_revisions_remain_distinct_and_actions_share_current_draft_revision(weekly_env):
    from backend.memory_app.v2.external_agent_settings import external_agent_settings
    env = weekly_env
    method = confirm(env)
    saved = publish(env, method)
    settings = external_agent_settings(env.records)
    replace_external_agent_settings(env.records, {'allow_remote': True, 'include_profile': False,
        'daily_limit': 200, 'clients': {'codex': False, 'claude': True}}, expected_revision=settings['revision'])
    edited = env.client.patch('/api/v2/library/insights/' + method['id'], json={
        'project_id': 'alpha', 'expected_revision': method['revision'],
        'text': '交付前检查来源及全部条件', 'conditions': ['交付之前']})
    assert edited.status_code == 200
    updated = env.client.put('/api/v2/projects/alpha/skill-exports/' + saved['id'] + '/publication',
        json={'expected_revision': saved['revision']})
    assert updated.status_code == 200
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    publications = value['groups']['published'][0]['publications']
    assert len(publications) == 2 and len({item['export_id'] for item in publications}) == 1
    targets = {item['target']: item for item in publications}
    assert targets['codex']['published_revision'] == 1 and targets['claude']['published_revision'] == 2
    assert targets['codex']['source_recognitions'][0]['revision'] == 1
    assert targets['claude']['source_recognitions'][0]['revision'] == edited.json()['revision']
    assert all(item['expected_revision'] == updated.json()['revision'] for item in publications)
    assert value['counts']['needs_update'] == 1
    assert env.records.change_stamp() == before


def test_unavailable_source_is_actionable_without_mutating_sync_or_publication_state(weekly_env):
    from backend.memory_app.source_egress import SourceEgressService
    env = weekly_env
    method = confirm(env)
    saved = publish(env, method)
    source = env.records.read('recognitions', method['id']).payload['source_experience_ids'][0]
    SourceEgressService(env.records).set_policy(WorkScope('local-user', 'alpha'), 'experience', source, 1, 0, [])
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    assert value['counts']['needs_update'] == value['counts']['published'] == 1
    refs = value['groups']['needs_update'][0]['publications']
    assert all(item['export_id'] == saved['id'] and item['expected_revision'] == saved['revision'] for item in refs)
    assert all(item['unavailable_reason'] is not None for item in refs)
    assert env.records.change_stamp() == before


def test_missing_draft_keeps_review_fact_and_marks_actions_unavailable(weekly_env):
    env = weekly_env
    method = confirm(env)
    saved = publish(env, method)
    with env.records.begin() as tx:
        tx.delete('v2_skill_exports', saved['id'], expected_revision=saved['revision'])
        tx.commit()
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    assert value['counts']['needs_update'] == value['overall_counts']['needs_update'] == 1
    assert all(item['expected_revision'] is None and item['unavailable_reason'] == 'skill_export_unavailable'
        for item in value['groups']['needs_update'][0]['publications'])
    assert env.records.change_stamp() == before


def test_conflict_disappears_after_withdrawal_without_deleting_sync_report(weekly_env):
    from backend.memory_app.v2.skills.publications import SkillPublications
    from backend.memory_app.v2.skills.sync import SkillSync
    from backend.memory_app.v2.skill_exports import SkillExports
    env = weekly_env
    method = confirm(env)
    saved = publish(env, method)
    sync = SkillSync(SkillPublications(SkillExports(env.records, env.service, owner_id='local-user')))
    item = sync.manifest('sample-device')['items'][0]
    sync.reports('sample-device', [{'name': item['name'], 'target': item['target'],
        'revision': item['revision'], 'result': 'conflict', 'directory_names': [item['name']]}])
    assert summary(env, project_id='alpha')['counts']['conflicts'] == 1
    revoked = env.client.request('DELETE', '/api/v2/projects/alpha/skill-exports/' + saved['id'] + '/publication',
        json={'expected_revision': saved['revision']})
    assert revoked.status_code == 200
    before = env.records.change_stamp()
    value = summary(env, project_id='alpha')
    assert value['counts']['conflicts'] == value['counts']['published'] == 0
    assert any(row.payload.get('result') == 'conflict' for row in env.records.list('v2_skill_sync_states'))
    assert env.records.change_stamp() == before


def test_library_snapshot_cannot_read_a_different_record_owner(weekly_env, tmp_path):
    from backend.recognition import RecognitionConflict
    from core.storage_provider.sqlite_uow import begin_read
    foreign = SQLiteStructuredRecordStore(tmp_path / 'foreign' / 'records.sqlite3')
    with begin_read(foreign) as reader:
        with pytest.raises(RecognitionConflict, match='library_reader_owner_changed'):
            weekly_env.library.insights('alpha', reader=reader)


def test_unknown_frozen_policy_is_an_error_not_a_normal_update_marker(weekly_env):
    env = weekly_env
    publish(env, confirm(env))
    with env.records.begin() as tx:
        row = next(row for row in tx.list('v2_skill_publications')
            if row.payload['kind'] == 'publication' and row.payload['target'] == 'codex')
        tx.put('v2_skill_publications', row.object_id, {**row.payload,
            'policy_versions': {**row.payload['policy_versions'], 'skill_export': '@999999'}},
            expected_revision=row.revision)
        tx.commit()
    with pytest.raises(ValueError, match='unknown_policy_version'):
        env.client.get(SUMMARY)
