import asyncio
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

import pytest


def test_shared_local_task_coverage_rechecks_membership_and_evidence(monkeypatch):
    repo = Path(__file__).resolve().parents[3]
    root = (repo / 'work' / ('c' + uuid4().hex[:7])).resolve()
    (root / 'config').mkdir(parents=True)
    copyfile(repo / 'config/settings.toml.example', root / 'config/settings.toml')
    monkeypatch.setenv('CHRIPTMAS_APP_ROOT', str(root))
    monkeypatch.setenv('CHRIPTMAS_DEPLOY', 'server')
    monkeypatch.setenv('LITELLM_LOCAL_MODEL_COST_MAP', 'True')

    from backend.memory_app.app import create_app
    from backend.memory_app.kernel.ai_runtime import RecallFirstLocalPlanner
    from backend.memory_app.server_runtime import create_server_application
    from backend.memory_app.v2.shared_search import SharedSearchTurn
    from backend.memory_app.v2.shared_search_input import task_facts
    from backend.memory_app.v2.task_search_admission import TaskSearchAdmission
    from backend.memory_app.v2.devices import DeviceRegistry
    from backend.memory_app.v2.server_users import ServerUsers
    from backend.memory_app.v2.shared_projects import SharedProjectError
    from backend.recognition import RecognitionConflict, RecognitionService, WorkScope
    from backend.security.user_context import authorize_user, user_context
    from backend.shared.deployment import DeploymentLayout
    from backend.shared.server_resources import resource_context
    from core.ai_kernel.product_admission import bundle_from_payload
    from core.ai_kernel.registry import ScopedCapabilityRegistry
    from core.ai_kernel.runtime import SynchronousAIRuntime

    devices = DeviceRegistry(root / 'server')
    users = ServerUsers(root, records=devices.records)

    def paired(user_id, issuer, name):
        invitation = devices.issue_pairing(user_id=user_id, actor=issuer)
        return devices.authenticate(devices.exchange(invitation['code'], name=name)['key'])

    owner = paired('local-user', 'install', '覆盖验收管理员')
    user = users.create(owner, name='覆盖验收成员')
    viewer = paired(user['user_id'], owner.device_id, '覆盖验收成员设备')

    def child(path, user_id, context):
        with resource_context(context.resources):
            return create_app(runtime_root=path, deployment_layout=DeploymentLayout('server', path, root),
                              server_context=context)

    server = create_server_application(DeploymentLayout('server', root / 'users/local-user', root),
                                       child_factory=child, port=8165)
    registry = server.state.shared_projects
    project = registry.create(owner, project_name='共享证据覆盖', operation_id=uuid4().hex)['project']
    project_id = project['id']
    registry.invite(owner, project_id, user_id=viewer.user_id, role='viewer', authority=project['authority'],
                    operation_id=uuid4().hex)
    invitation = registry.invitations(viewer)[0]
    registry.accept(viewer, invitation['id'], expected_revision=invitation['revision'], operation_id=uuid4().hex)
    data = registry.roots._data(project_id)
    source = RecognitionService(data.records)
    scope = WorkScope('local-user', project_id)
    question = 'alpha beta gamma?'

    async def scenario():
        async with server.router.lifespan_context(server):
            factory, pool = server.state.shared_query_factory, server.state.server_user_pool
            async with pool.lease(viewer.user_id) as app:
                access = authorize_user(registry.users, viewer, viewer.user_id)
                with user_context(access), pool.request_scope(viewer.user_id, app, access):
                    query = factory.query(app, viewer, project_id)
                    local = query.local_reader()
                    assert query in factory._issued_queries and local not in factory._issued_queries
                    empty = local.local_coverage(project_id, question)
                    assert empty['status'] == 'known' and empty['coverage'] == 0 and not empty['chosen']
                    empty['validate_current']()
                    query.answer_turns._runtime()
                    models = query.models
                    for purpose in ('generation', 'search'):
                        settings = models.public_for_purpose(purpose)
                        models.update(purpose, {'allow_remote': True, 'expected_revision': settings['revision']})
                    tasks = app.state.workbench_research_service.with_source_query(query)
                    _, execution = tasks.initial('task-coverage', project_id, question, None)
                    native = app.state.ai_turn_store
                    runtime = SynchronousAIRuntime(planner=RecallFirstLocalPlanner(), registry=ScopedCapabilityRegistry(),
                                                   events=native, payloads=native, state=native)
                    runtime.accept_turn(execution['request'], admission_bundle=bundle_from_payload(execution['admission_bundle']))
                    parent_id = execution['request']['turn_id']
                    parent = native.get_request(parent_id)
                    assert parent['privacy']['allow_remote'] is True
                    runtime._append(parent_id, 'model.requested', 'running', 'planner step requested',
                        step_id='step-search-parent', model_request_id='model-search-parent', model_call_purpose='primary')
                    control = runtime._begin_planner_control(parent_id, step_id='step-search-parent',
                        model_request_id='model-search-parent', timeout_ms=120_000)
                    admission = TaskSearchAdmission(query.receipt_records, parent, control)
                    child = SharedSearchTurn(query, parent=None, number=None, question=question, key=admission.key,
                        validate=empty['validate_current'], task_source=admission)
                    assert child.store.claim_turn(child.request) == (child.turn_id, True)
                    expected = query.origin_admission.restore(child.request).auxiliary
                    assert expected['search_input'] == admission.fact and expected['materials'] == []
                    child.validate_wire_parent()
                    experience = source.stage_experience(scope=scope, content='alpha beta gamma delta evidence')
                    candidate = source.propose(scope=scope, content='alpha beta gamma delta evidence',
                                               source_experience_ids=[experience])
                    insight = source.publish(scope=scope, candidate_id=candidate.id,
                                             expected_revision=candidate.revision, reviewer=owner.user_id)
                    with pytest.raises(RecognitionConflict, match='local_coverage_changed'):
                        empty['validate_current']()
                    found = local.local_coverage(project_id, question)
                    assert found['status'] == 'known' and found['coverage'] == 1
                    assert any(row['layer'] == 'L3' and row['id'] == insight.id for row in found['chosen'])
                    found['validate_current']()
                    detail = registry.detail(owner, project_id)
                    membership = next(row for row in detail['members'] if row['user_id'] == viewer.user_id)
                    registry.change_member(owner, project_id, user_id=viewer.user_id, action='remove',
                                           expected_revision=membership['revision'], authority=detail['project']['authority'],
                                           operation_id=uuid4().hex)
                    with pytest.raises(SharedProjectError) as revoked:
                        found['validate_current']()
                    assert revoked.value.status == 403
                    unknown = local.local_coverage(project_id, question)
                    assert unknown == {'status': 'unknown', 'coverage': None, 'stopped': None, 'chosen': [], 'trace': []}
                    with pytest.raises(SharedProjectError) as search_revoked:
                        task_facts(query, admission.fact)
                    assert search_revoked.value.status == 403
                    assert not native.model_attempt_bindings(parent_id) and not native.model_attempt_bindings(child.turn_id)

    asyncio.run(scenario())
