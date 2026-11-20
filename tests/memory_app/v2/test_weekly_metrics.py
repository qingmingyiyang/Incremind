from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from backend.recognition import WorkScope
from tests.memory_app.test_workspace_confirmation import _ready_item
from tests.memory_app.v2.test_weekly_summary import weekly_env, confirm, publish, summary
from tests.memory_app.v2.test_agent_skill_uses import enable, event, REPORTS
from tests.memory_app.v2.test_skill_import_history import imported


def original(env, received, project='alpha'):
    from backend.memory_app.workspace_generation import _markdown
    payload = _ready_item('workspace-' + uuid4().hex, project)
    payload['created_at'] = received.isoformat()
    payload['draft'].update(summary='Reviewed sample.', topics=[], uncertainties=[], people=[], dates=[], suggestions=[])
    item = env.library.workspace.items.create_upload(payload)
    env.library.documents.now = datetime.now(timezone.utc).isoformat()
    saved = env.library.workspace.confirmations.confirm(item['id'], project, item['revision'], _markdown)
    document = env.library.documents.read(saved['document_id'])
    evidence = env.service.stage_experience(scope=WorkScope('local-user', project), content=document['title'],
        provenance={'kind': 'workspace_confirmed_document', 'actor': 'local-user',
            'source_refs': [{'type': 'document', 'id': document['id'], 'revision': document['revision']}]})
    return saved, evidence


def method(env, experiences, project='alpha'):
    proposed = env.service.propose(scope=WorkScope('local-user', project), content='交付前核对来源与适用条件',
        conditions=['交付之前'], source_experience_ids=experiences)
    response = env.client.post('/api/v2/library/insights/' + proposed.id + '/confirm',
        json={'project_id': project, 'expected_revision': proposed.revision})
    assert response.status_code == 200
    return response.json()


def test_empty_metrics_and_five_weeks_are_derived_without_writes(weekly_env):
    env = weekly_env
    before = env.records.change_stamp()
    value = summary(env)
    assert value['metrics'] == {'inputs': 0, 'confirmed': 0, 'used_methods': None, 'median_days_to_first_use': None}
    assert len(value['weeks']) == 5 and value['weeks'][0]['metrics'] == value['metrics']
    starts = [datetime.fromisoformat(row['week_start']) for row in value['weeks']]
    assert all(at.weekday() == at.hour == at.minute == at.second == at.microsecond == 0 for at in starts)
    assert all(at.utcoffset() == timedelta(hours=8) for at in starts)
    assert all(left - right == timedelta(days=7) for left, right in zip(starts, starts[1:]))
    assert env.records.change_stamp() == before


def test_inputs_include_unfinished_and_confirmations_do_not_follow_filters_or_revisions(weekly_env):
    env = weekly_env
    env.library.workspace.items.create('beta', 'text', '未整理原件', '原件保留在真实投喂集合')
    saved = confirm(env)
    response = env.client.patch('/api/v2/library/insights/' + saved['id'], json={
        'project_id': 'alpha', 'expected_revision': saved['revision'], 'text': '修订后的方法', 'conditions': ['交付之前']})
    assert response.status_code == 200
    before = env.records.change_stamp()
    values = [summary(env, **params) for params in ({}, {'project_id': 'alpha'},
        {'project_id': 'beta', 'scene': '不存在的场景', 'q': '不存在的内容'})]
    assert all(value['metrics']['inputs'] == value['metrics']['confirmed'] == 1 for value in values)
    assert all(value['metrics'] == values[0]['metrics'] and value['weeks'] == values[0]['weeks'] for value in values)
    assert env.records.change_stamp() == before


def test_earliest_actual_original_and_two_targets_count_one_method(weekly_env):
    env = weekly_env
    enable(env)
    now = datetime.now(timezone.utc)
    received = [now - timedelta(days=3.25), now - timedelta(days=1.75)]
    materials = [original(env, at) for at in received]
    saved_method = method(env, [evidence for _, evidence in materials])
    saved = publish(env, saved_method)
    uses = [event(env, saved, target=target) for target in ('codex', 'claude')]
    assert env.client.post(REPORTS, json={'items': [], 'uses': uses}).json()['uses_recorded'] == 2
    first = datetime.fromisoformat(uses[0]['time'])
    before = env.records.change_stamp()
    value = summary(env)
    expected_inputs = sum(datetime.fromisoformat(value['weeks'][0]['week_start']) <= at for at in received)
    assert value['metrics']['inputs'] == expected_inputs
    assert value['metrics']['confirmed'] == value['metrics']['used_methods'] == 1
    assert value['metrics']['median_days_to_first_use'] == pytest.approx((first - min(received)).total_seconds() / 86400)
    assert env.records.change_stamp() == before
    # 当前来源修订变化不能把首次使用的投入时间替换为新材料。
    later, evidence = original(env, now - timedelta(hours=1))
    revised = env.service.revise(scope=WorkScope('local-user', 'alpha'), recognition_id=saved_method['id'],
        expected_revision=saved_method['revision'], content='新正文及新来源', source_experience_ids=[evidence],
        source_recognition_ids=[], conditions=['交付之前'])
    assert revised.revision > saved_method['revision']
    assert summary(env)['metrics']['median_days_to_first_use'] == value['metrics']['median_days_to_first_use']


def test_imported_skill_usage_has_no_original_or_confirmation_and_unknown_delay(weekly_env):
    env = weekly_env
    enable(env)
    _, saved, _ = imported(env)
    use = event(env, saved)
    assert env.client.post(REPORTS, json={'items': [], 'uses': [use]}).json()['uses_recorded'] == 1
    assert summary(env)['metrics'] == {'inputs': 0, 'confirmed': 0, 'used_methods': 1, 'median_days_to_first_use': None}


def test_mixed_import_and_recognition_usage_only_samples_real_input_delays(weekly_env):
    env = weekly_env
    enable(env)
    received = datetime.now(timezone.utc) - timedelta(hours=12)
    _, evidence = original(env, received)
    normal = publish(env, method(env, [evidence]))
    _, imported_skill, _ = imported(env)
    uses = [event(env, normal), event(env, imported_skill)]
    result = env.client.post(REPORTS, json={'items': [], 'uses': uses})
    assert result.status_code == 200 and result.json()['uses_recorded'] == 2
    metrics = summary(env)['metrics']
    assert metrics['used_methods'] == 2 and metrics['confirmed'] == 1
    assert metrics['median_days_to_first_use'] == pytest.approx(
        (datetime.fromisoformat(uses[0]['time']) - received).total_seconds() / 86400)


def test_reused_skill_name_keeps_two_actual_export_histories(weekly_env):
    env = weekly_env
    enable(env)
    first = publish(env, confirm(env))
    old_use = event(env, first)
    assert env.client.post(REPORTS, json={'items': [], 'uses': [old_use]}).json()['uses_recorded'] == 1
    withdrawn = env.client.request('DELETE', '/api/v2/projects/alpha/skill-exports/' + first['id'] + '/publication',
        json={'expected_revision': first['revision']})
    assert withdrawn.status_code == 200
    second = publish(env, confirm(env, text='同名目录的另一份方法认识'))
    new_use = event(env, second)
    assert first['id'] != second['id'] and old_use['name'] == new_use['name']
    assert env.client.post(REPORTS, json={'items': [], 'uses': [new_use]}).json()['uses_recorded'] == 1
    assert summary(env)['metrics'] == {'inputs': 0, 'confirmed': 2, 'used_methods': 2, 'median_days_to_first_use': None}


def test_retained_cross_project_source_keeps_original_identity_and_input_time(weekly_env):
    env = weekly_env
    enable(env)
    received = datetime.now(timezone.utc) - timedelta(hours=12)
    saved_original, evidence = original(env, received)
    parent = env.records.read('recognition_experiences', evidence)
    copied = env.service.stage_experience(scope=WorkScope('local-user', 'beta'), content=parent.payload['content'],
        copy_from={'project_id': 'alpha', 'experience_id': evidence, 'revision': parent.revision})
    recognized = method(env, [copied], project='beta')
    saved = publish(env, recognized, project='beta')
    use = event(env, saved)
    assert env.client.post(REPORTS, json={'items': [], 'uses': [use]}).json()['uses_recorded'] == 1
    value = summary(env)
    assert value['metrics']['used_methods'] == value['metrics']['confirmed'] == 1
    assert value['metrics']['inputs'] == int(datetime.fromisoformat(value['weeks'][0]['week_start']) <= received)
    assert value['metrics']['median_days_to_first_use'] == pytest.approx(
        (datetime.fromisoformat(use['time']) - received).total_seconds() / 86400)


@pytest.mark.parametrize('has_original', [True, False], ids=['known-original', 'unknown-original'])
def test_repeated_real_uses_resolve_each_frozen_source_set_once_per_read(weekly_env, has_original):
    from core.storage_provider.sqlite_uow import begin_read
    from backend.memory_app.v2.weekly.metric_sources import MetricSources, _Reader
    from backend.memory_app.v2.skills.use_history import UseHistory
    env = weekly_env
    if has_original:
        _, evidence = original(env, datetime.now(timezone.utc) - timedelta(days=1))
        recognized = method(env, [evidence])
    else:
        recognized = confirm(env)
    saved = publish(env, recognized)
    use = event(env, saved)
    with begin_read(env.records) as transaction:
        reader = _Reader(transaction)
        interval = UseHistory(reader).resolve(use)
        sources = MetricSources(env.library, reader)
        queries = {'count': 0}

        def trace(statement):
            if statement.lstrip().upper().startswith('SELECT'):
                queries['count'] += 1

        reader.connection.set_trace_callback(trace)
        first = sources.received_at(interval)
        assert (first is not None) == has_original
        initial = queries['count']
        assert initial > 0
        for _ in range(1001):
            assert sources.received_at(interval) == first
        assert queries['count'] == initial
        reader.connection.set_trace_callback(None)
