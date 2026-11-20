from contextlib import contextmanager
from pathlib import Path
import sys

import pytest

from backend.memory_app.v2.policies import get, override
from tests.memory_app.v2.test_workbench_ask import env, add_document
from tests.memory_app.v2.test_image_groups import real_group_http

CALLS = []
MODEL_CALLS = []


@contextmanager
def observed(**selections):
    from backend.memory_app.model_config import ModelConfiguration
    implementations = [(get(interface, version=selected), interface) for interface, selected in selections.items()]
    owners = {'organize': 'organize_turns.py', 'retrieve': 'workspace_query.py',
        'compose': 'profile.py', 'consolidate': 'consolidation.py'}
    models = [getattr(ModelConfiguration, name) for name in
        ('complete', 'complete_structured', 'complete_vision', 'complete_stream', 'complete_governed')]

    def call(code, offset, function, first):
        if any(function is candidate for candidate in models):
            MODEL_CALLS.append(function.__name__)
        for implementation, interface in implementations:
            if function is implementation and (interface not in owners or Path(code.co_filename).name == owners[interface]):
                CALLS.append(interface)

    monitoring = sys.monitoring
    tool = next((index for index in range(6) if monitoring.get_tool(index) is None), None)
    if tool is None:
        raise RuntimeError('policy_monitoring_slot_unavailable')
    monitoring.use_tool_id(tool, 'policy-entry-observation')
    try:
        monitoring.register_callback(tool, monitoring.events.CALL, call)
        with override(**selections):
            monitoring.set_events(tool, monitoring.events.CALL)
            yield
    finally:
        monitoring.set_events(tool, 0)
        monitoring.register_callback(tool, monitoring.events.CALL, None)
        monitoring.free_tool_id(tool)


@pytest.fixture(autouse=True)
def clear_observations():
    CALLS.clear()
    MODEL_CALLS.clear()


def manual_document(real_group_http, *, project='alpha', scene=None, text='alpha beta gamma'):
    _, records, http = real_group_http
    domains = http.app.state.workspace_domains
    item = domains.items.create(project, 'text', '人工样例', text)
    ready = domains.items.update(item['id'], project, {'staged'}, status='ready',
        draft={'title': '人工样例', 'summary': text, 'facts': [], 'todos': []})
    confirmed = domains.confirmations.confirm(item['id'], project, ready['revision'],
        lambda draft: '# 人工样例\n\n## 摘要\n' + draft['summary'] + '\n\n## 正文\n' + text)
    if scene:
        from backend.memory_app.v2.projects import assign_scene
        assign_scene(records, 'document', confirmed['document_id'], project, scene)
    return confirmed['document_id']


def confirmed_method(real_group_http, text, *, project='alpha', document=None):
    from backend.memory_app.document_recognition import ensure_document_experience
    from backend.recognition import WorkScope
    _, _, http = real_group_http
    service = http.app.state.recognition_service
    document = document or manual_document(real_group_http, project=project, text=text)
    evidence, _ = ensure_document_experience(http.app.state.recognition_documents, service, project, document)
    proposed = service.propose(scope=WorkScope('local-user', project), content=text, source_experience_ids=[evidence])
    result = http.post('/api/v2/library/insights/' + proposed.id + '/confirm',
        json={'project_id': project, 'expected_revision': proposed.revision})
    assert result.status_code == 200
    return result.json()


def test_organize_registration_dispatches_real_intake(env):
    with observed(organize='@1'):
        document, _ = add_document(env)
    assert env.documents.read(document)
    assert CALLS == ['organize']


def test_retrieve_scope_and_rank_dispatch_existing_selection(real_group_http):
    document = manual_document(real_group_http, scene='reading')
    confirmed_method(real_group_http, 'alpha beta gamma', document=document)
    _, _, http = real_group_http
    CALLS.clear()
    with observed(retrieve='@1', scope='@1', rank='@1'):
        result = http.app.state.workspace_domains.query.collect_candidates('alpha', 'alpha', scene=None)
    assert result['candidates']
    assert CALLS[0] == 'retrieve'
    assert 'scope' in CALLS and 'rank' in CALLS


def test_compose_registration_includes_existing_profile_block():
    from backend.memory_app.v2.profile import profile_messages
    profile, messages = {'text': 'Synthetic confirmed profile'}, [{'role': 'user', 'content': 'ask'}]
    with observed(compose='@1'):
        result = profile_messages(profile, messages)
    assert result == [{'role': 'system', 'content': profile['text']}, *messages]
    assert CALLS == ['compose']
    assert profile_messages({}, messages) is messages


def test_compose_registration_dispatches_real_profile_construction(real_group_http):
    from backend.memory_app.v2.profile import confirmed_profile
    confirmed_method(real_group_http, 'I prefer precise answers', project='me')
    _, records, http = real_group_http
    with observed(compose='@1'):
        profile = confirmed_profile(records, http.app.state.recognition_service)
    assert profile['count'] == 1
    assert 'I prefer precise answers' in profile['text']
    assert CALLS == ['compose']


def test_route_registration_dispatches_current_fast_path(real_group_http):
    from backend.memory_app.v2.route import RouteService
    _, records, http = real_group_http
    with observed(route='@1'):
        result = RouteService(records, http.app.state.recognition_models).route('记下测试', project_id='alpha', request_key='policy-route')
    assert result.parts[0].intent == 'remember'
    assert CALLS == ['route']


@pytest.mark.parametrize(('text', 'project'), [('灵感测试', 'inbox'), ('#我 灵感测试', 'me')])
def test_place_registration_dispatches_real_inspiration_ownership(real_group_http, text, project):
    _, records, http = real_group_http
    before = http.get('/api/v2/settings/egress-receipts')
    assert before.status_code == 200
    with observed(place='@1'):
        response = http.post('/api/v2/workbench/turns', json={
            'project_id': 'alpha', 'text': text, 'intent': 'inspiration'})
    assert response.status_code == 200, response.text
    insight = response.json()['turn']['receipt']['inspiration']['insight']
    assert records.read('recognition_candidates', insight['id']).payload['project_id'] == project
    assert MODEL_CALLS == []
    after = http.get('/api/v2/settings/egress-receipts')
    assert after.status_code == 200 and after.json() == before.json()
    assert CALLS == ['place']


def test_consolidate_registration_dispatches_real_daily_transaction(real_group_http):
    from backend.memory_app.v2.consolidation import Consolidation
    _, records, http = real_group_http
    state = http.app.state
    with observed(consolidate='@1'):
        result = Consolidation(records, state.recognition_service, state.recognition_documents,
            state.recognition_models).run('alpha')
    assert result['processed'] == 0
    assert CALLS == ['consolidate']
    assert records.list('v2_consolidation_runs')[0].payload['status'] == 'completed'
