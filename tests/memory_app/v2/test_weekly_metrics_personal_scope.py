import asyncio
import os
from pathlib import Path
import shutil
from uuid import uuid4

import httpx

from tests.memory_app.v2.test_material_logical_scope import _native


def test_real_shared_and_personal_materials_keep_weekly_numbers_personal():
    repo = Path(__file__).resolve().parents[3]
    base = Path(os.environ.get('CHRIPTMAS_Y9_SCOPE_ROOT', repo / 'work')) / ('ys-' + uuid4().hex[:7])
    (base / 'config').mkdir(parents=True)
    base = base.resolve(strict=True)
    assert 'work' in base.parts and 'runtime' not in base.parts
    shutil.copyfile(repo / 'config/settings.toml.example', base / 'config/settings.toml')
    prior = {key: os.environ.get(key) for key in ('CHRIPTMAS_APP_ROOT', 'CHRIPTMAS_DEPLOY')}
    os.environ['CHRIPTMAS_APP_ROOT'], os.environ['CHRIPTMAS_DEPLOY'] = str(base), 'server'
    assert Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True) == base
    try:
        _check_personal_numbers(base)
    finally:
        for key, value in prior.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _check_personal_numbers(base):
    from backend.memory_app.app import create_app
    from backend.memory_app.server_runtime import create_server_application
    from backend.memory_app.v2.devices import DeviceRegistry
    from backend.memory_app.v2.server_users import ServerUsers
    from backend.security.user_context import authorize_user, user_context
    from backend.shared.deployment import DeploymentLayout
    from backend.shared.server_resources import resource_context

    devices = DeviceRegistry(base / 'server')
    users = ServerUsers(base, records=devices.records)
    paired = devices.exchange(devices.issue_pairing(user_id='local-user', actor='install')['code'], name='周指标管理员')
    admin = devices.authenticate(paired['key'])
    account = users.create(admin, name='周指标归属核验')
    paired = devices.exchange(devices.issue_pairing(user_id=account['user_id'], actor=admin.device_id)['code'], name='周指标设备')
    owner, headers = devices.authenticate(paired['key']), {'Authorization': 'Bearer ' + paired['key']}

    def child(path, user_id, context):
        with resource_context(context.resources):
            return create_app(runtime_root=path, deployment_layout=DeploymentLayout('server', path, base),
                server_context=context)

    server = create_server_application(DeploymentLayout('server', base / 'users/local-user', base), child_factory=child, port=8015)
    registry = server.state.shared_projects
    project = registry.create(owner, project_name='周指标共享材料', operation_id='create-' + uuid4().hex)['project']

    async def scenario():
        async with server.router.lifespan_context(server):
            pool = server.state.server_user_pool
            async with pool.lease(owner.user_id) as app:
                access = authorize_user(registry.users, owner, owner.user_id)
                with user_context(access), pool.request_scope(owner.user_id, app, access):
                    _personal_materials(app, server, owner, project['id'])
                records = app.state.recognition_records
                data = registry.roots._data(project['id'])
                assert Path(data.records.database_path).resolve() != Path(records.database_path).resolve()
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server), base_url='http://test',
                        headers=headers) as client:
                    await _shared_materials(client, registry, owner, project['id'], data, records)
                    before = _snapshots(records)
                    shared_before = _snapshots(data.records)
                    response = await client.get('/api/v2/weekly/summary')
                    assert response.status_code == 200, response.status_code
                    value = response.json()
                    scoped = await client.get('/api/v2/weekly/summary', params={'project_id': 'alpha', 'q': '没有对应材料'})
                    assert scoped.status_code == 200, scoped.status_code
                    assert _snapshots(records) == before
                    assert _snapshots(data.records) == shared_before
                    with app.state.ai_turn_store._connect() as connection:
                        assert connection.execute("SELECT COUNT(*) FROM ai_turn_events WHERE json_extract(event_json,'$.type')=?",
                            ('model.attempt.dispatched',)).fetchone()[0] == 0
                    print('personal_originals=2; personal_confirmations=1; shared_root_fixture=1; '
                        'native_shared_original_and_alias_fixture=1; same_project_fixture=1; model_dispatches=0')
                    expected = {'inputs': 2, 'confirmed': 1, 'used_methods': None,
                        'median_days_to_first_use': None}
                    assert value['metrics'] == expected
                    assert scoped.json()['metrics'] == expected
                    assert value['weeks'][0]['metrics'] == expected
                    assert len(value['weeks']) == 5
                    print('weekly_personal_scope_verified=1')
    asyncio.run(scenario())


def _personal_materials(app, server, owner, project):
    from backend.memory_app.document_recognition import ensure_document_experience
    from backend.memory_app.v2.material_logical_scope import bind_material_scope_in_uow
    from backend.recognition import WorkScope
    from backend.recognition.material_logical_scope import require_material_logical_scope

    records, documents, domains = app.state.recognition_records, app.state.recognition_documents, app.state.workspace_domains
    # 同一个项目编号分别创建个人原件和真实共享原生搜索原件，核验逐材料归属。
    first = domains.items.create(project, 'text', '个人同编号原件', '人工提供的个人交付核验材料。')
    domains.items.create('alpha', 'text', '另一个个人项目', '人工提供的第二份个人材料。')
    confirmed = _confirm_original(domains, first, project)
    experience, _ = ensure_document_experience(documents, app.state.recognition_service, project, confirmed['document_id'])
    scope = WorkScope('local-user', project)
    candidate = app.state.recognition_service.propose(scope=scope, content='交付前核对每份原件。',
        source_experience_ids=[experience])
    personal = app.state.recognition_service.publish(scope=scope, candidate_id=candidate.id,
        expected_revision=candidate.revision, reviewer=owner.user_id)
    assert records.read('recognitions', personal.id).payload['published_by'] == owner.user_id

    query = server.state.shared_query_factory.query(app, owner, project)
    query.answer_turns._runtime()
    request = _native(app, query, project, 'web.search')
    # 复用既有原生准入及原创建事务，不构造逻辑归属证明。
    with records.begin() as tx:
        from backend.memory_app.transaction_records import TransactionRecords
        shared = domains.items.with_records(TransactionRecords(tx)).create(project, 'text', '共享搜索原件',
            '人工提供的共享搜索材料。', origin='search', search_turn_id=request['turn_id'])
        bind_material_scope_in_uow(tx, records, material_type='workspace_item', identity=shared['id'],
            project_id=project, namespace_id=documents.namespace_id, source_request=request)
        tx.commit()
    alias = _confirm_original(domains, shared, project)
    for kind, identity in (('workspace_item', shared['id']), ('original_source', alias['source_id']),
            ('document', alias['document_id'])):
        logical = require_material_logical_scope(records, material_type=kind, identity=identity,
            project_id=project, namespace_id=documents.namespace_id)
        assert logical['scope_kind'] == 'shared'
        assert logical['execution']['owner_user_id'] == owner.user_id
    assert len(records.list('workspace_items')) == 3
    assert len(records.list('recognitions')) == 1


def _confirm_original(domains, item, project):
    ready = domains.items.update(item['id'], project, {'staged'}, status='ready',
        draft={'title': item['title'], 'summary': item['source_text'], 'facts': [], 'todos': []})
    return domains.confirmations.confirm(item['id'], project, ready['revision'],
        lambda draft: '# ' + draft['title'] + '\n\n' + draft['summary'])


async def _shared_materials(client, registry, owner, project, data, personal_records):
    path = '/api/v2/server/shared-projects/' + project
    for kind in ('text', 'inspiration'):
        response = await client.post(path + '/intake/' + kind, json={'text': '人工提供的共享' + kind + '材料。'},
            headers={'Idempotency-Key': 'scope-' + uuid4().hex})
        assert response.status_code == 200, response.status_code
        if kind == 'inspiration':
            candidate = response.json()['insight']
    authority = registry.detail(owner, project)['project']['authority']
    response = await client.post(path + '/library/insights/' + candidate['id'] + '/review',
        json={'action': 'confirm', 'expected_revision': candidate['revision'], 'authority': authority})
    assert response.status_code == 200, response.status_code
    shared = response.json()['insight']
    assert shared['confirmed_by'] == owner.user_id
    assert data.records.read('recognitions', shared['id']).payload['scope'] == {
        'user_id': 'local-user', 'project_id': project}
    assert personal_records.read('recognitions', shared['id']) is None
    assert len(data.records.list('workspace_items')) == 1


def _snapshots(records):
    return {kind: records.list(kind) for kind in ('workspace_items', 'workspace_confirmation_operations',
        'documents', 'recognitions', 'recognition_candidates', 'v2_projects', 'v2_skill_publications')}
