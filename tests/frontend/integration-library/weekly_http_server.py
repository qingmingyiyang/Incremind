import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys


def main():
    repository = Path(__file__).resolve().parents[3]
    root = Path(sys.argv[1]).resolve(strict=True)
    port = int(sys.argv[2])
    usage_mode = sys.argv[3:] == ['usage']
    if sys.argv[3:] and not usage_mode:
        raise ValueError('weekly_fixture_mode_invalid')
    if not root.is_relative_to((repository / 'work/r').resolve()):
        allocated = repository / 'work' / 'y6-ui'
        if allocated.resolve() != allocated.absolute() or not root.is_relative_to(allocated.resolve()):
            raise ValueError('每周回顾检查必须使用任务隔离目录')
        marker = json.loads((allocated / '.y6-ui-samples.json').read_text(encoding='utf-8'))
        if marker != {'task': 'Y6-ui', 'repository': repository.as_posix(), 'purpose': 'isolated samples'}:
            raise ValueError('隔离样例所有权不匹配')
    sys.path.insert(0, str(repository))
    from tests.memory_app.v2.test_server_product_composition import environment
    isolated = environment(root, root)
    isolated.update(PYTHONPATH=str(repository / 'src'), APPDATA=str(root / 'appdata'),
        CODEX_HOME=str(root / 'codex'), CLAUDE_CONFIG_DIR=str(root / 'claude'),
        LITELLM_LOCAL_MODEL_COST_MAP='True')
    binaries = root / 'bin'
    binaries.mkdir(exist_ok=True)
    isolated['PATH'] = str(binaries)
    os.environ.clear()
    os.environ.update(isolated)
    sys.path.insert(0, str(repository / 'src'))
    from cryptography.fernet import Fernet
    os.environ['CHRIPTMAS_SERVER_MASTER_KEY'] = Fernet.generate_key().decode('ascii')
    # Windows 自唤醒通道先创建，后续连接全部受审计约束。
    loop = asyncio.new_event_loop()

    def isolate(event, arguments):
        if event in {'socket.connect', 'subprocess.Popen'}:
            raise RuntimeError('每周回顾验收禁止外部连接和进程')

    sys.addaudithook(isolate)
    import httpx
    import uvicorn
    from backend.memory_app.app import create_server_app
    from backend.memory_app.document_recognition import ensure_document_experience
    from backend.memory_app.workspace_generation import _draft
    from backend.memory_app.v2.external_agent_settings import external_agent_settings, replace_external_agent_settings
    from backend.memory_app.v2.links import InsightLinks
    from backend.recognition import WorkScope
    from backend.security.user_context import authorize_user, user_context
    from backend.shared.deployment import DeploymentLayout

    application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=port)
    registry = application.state.device_registry
    administrator = registry.exchange(registry.issue_pairing(user_id='local-user', actor='install')['code'], name='每周回顾验收管理员')
    actor = registry.authenticate(administrator['key'])
    user = application.state.server_users.create(actor, name='每周回顾验收', login_name='weekly-ui', password='Y4-ui-test-password')
    if usage_mode:
        application.state.server_users.create(actor, name='使用记录另一账号', login_name='usage-other', password='Y6-other-ui-password')
    seed_device = registry.exchange(registry.issue_pairing(user_id=user['user_id'], actor=actor.device_id)['code'], name='每周回顾样例创建')
    seed_actor = registry.authenticate(seed_device['key'])
    headers = {'Authorization': 'Bearer ' + seed_device['key'], 'Origin': f'http://127.0.0.1:{port}'}

    async def seed():
        transport = httpx.ASGITransport(app=application, client=('192.0.2.41', 40138))
        async with httpx.AsyncClient(transport=transport, base_url=f'http://127.0.0.1:{port}', trust_env=False) as client:
            settings = await client.get('/api/recognition/settings', headers=headers)
            if settings.status_code != 200:
                raise RuntimeError('weekly_fixture_settings_unavailable')
            disabled = await client.put('/api/recognition/settings', headers=headers, json={
                'purpose': 'generation', 'allow_remote': False,
                'expected_revision': settings.json()['generation']['revision']})
            if disabled.status_code != 200:
                raise RuntimeError('weekly_fixture_egress_not_disabled')
            child = application.state.server_user_pool._children[user['user_id']].application
            await child.state.memory_daily_jobs.stop()
            service, records = child.state.recognition_service, child.state.recognition_records

            def propose(project, text, conditions, evidence=None):
                with user_context(authorize_user(application.state.server_users, seed_actor)):
                    scope = WorkScope('local-user', project)
                    evidence = evidence or service.stage_experience(scope=scope, content='本次独立验收样例依据。')
                    return service.propose(scope=scope, content=text, conditions=conditions, source_experience_ids=[evidence])

            async def confirm(project, text, conditions, evidence=None):
                candidate = propose(project, text, conditions, evidence)
                result = await client.post('/api/v2/library/insights/' + candidate.id + '/confirm', headers=headers,
                    json={'project_id': project, 'expected_revision': candidate.revision})
                if result.status_code != 200:
                    raise RuntimeError('weekly_fixture_confirmation_failed_' + str(result.status_code))
                return result.json()

            def external(codex=True):
                with user_context(authorize_user(application.state.server_users, seed_actor)):
                    replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                        'daily_limit': 200, 'clients': {'codex': codex, 'claude': True}},
                        expected_revision=external_agent_settings(records)['revision'])

            with user_context(authorize_user(application.state.server_users, seed_actor)):
                workspace = child.state.workspace_domains
                source = '验收之前核对证据，并保留适用条件。'
                item = workspace.items.create('weekly-ui', 'text', '每周回顾资料样例', source)
                draft = _draft({'title': '每周回顾资料样例', 'summary': source, 'topics': [],
                    'facts': [], 'todos': [], 'uncertainties': [], 'people': [], 'dates': [], 'suggestions': []}, source)
                item = workspace.items.update(item['id'], 'weekly-ui', {'staged'}, status='ready', draft=draft)
                document = await workspace.review.confirm(item['id'], {'project_id': 'weekly-ui', 'expected_revision': item['revision']})
                evidence, _ = ensure_document_experience(child.state.recognition_documents, service, 'weekly-ui', document['document_id'])
            method = await confirm('weekly-ui', '验收之前先核对证据。', ['验收之前'], evidence)
            other = await confirm('weekly-ui', '另一份对照认识。', [])
            propose('weekly-ui', '待确认的复盘认识。', ['每周复盘'])
            await confirm('weekly-quiet', '已核对的普通认识。', [])
            external()
            base = '/api/v2/projects/weekly-ui/skill-exports'
            published = await client.post(base, headers=headers,
                json={'sources': [{'id': method['id'], 'revision': method['revision']}], 'publish': True})
            if published.status_code != 200:
                raise RuntimeError('weekly_fixture_publication_failed_' + str(published.status_code))
            saved = published.json()
            manifest = await client.get('/api/v2/skill-sync/manifest', headers=headers)
            first = next(item for item in manifest.json()['items'] if item['target'] == 'codex')
            report = await client.post('/api/v2/skill-sync/reports', headers=headers, json={'items': [{
                'name': first['name'], 'target': first['target'], 'revision': first['revision'],
                'result': 'conflict', 'directory_names': [first['name']]}]})
            if report.status_code != 200 or report.json()['accepted'] != 1:
                raise RuntimeError('weekly_fixture_conflict_failed')
            changed = await client.patch('/api/v2/library/insights/' + method['id'], headers=headers,
                json={'project_id': 'weekly-ui', 'expected_revision': method['revision'],
                    'text': '验收之前先核对证据，再核对条件。', 'conditions': ['验收之前']})
            if changed.status_code != 200:
                raise RuntimeError('weekly_fixture_edit_failed')
            external(False)
            updated = await client.put(base + '/' + saved['id'] + '/publication', headers=headers,
                json={'expected_revision': saved['revision']})
            if updated.status_code != 200:
                raise RuntimeError('weekly_fixture_update_failed')
            external()
            with user_context(authorize_user(application.state.server_users, seed_actor)):
                links = InsightLinks(records, service, source_owner=records)
                relation = links.propose('weekly-ui', method['id'], other['id'], 'refutes', '本次自建对照')
                links.review('weekly-ui', relation['id'], relation['revision'], True)
            if usage_mode:
                preferences = '/api/v2/skill-sync/preferences'
                initial = await client.get(preferences, headers=headers)
                if initial.status_code != 200 or initial.json() != {'revision': 0, 'usage_enabled': False}:
                    raise RuntimeError('usage_fixture_default_not_disabled')
                enabled = await client.put(preferences, headers=headers,
                    json={'expected_revision': 0, 'usage_enabled': True})
                if enabled.status_code != 200:
                    raise RuntimeError('usage_fixture_enable_failed')
                current_manifest = await client.get('/api/v2/skill-sync/manifest', headers=headers)
                skill = next(item for item in current_manifest.json()['items'] if item['target'] == 'codex')
                use = {'name': skill['name'], 'target': 'codex', 'time': datetime.now(timezone.utc).isoformat()}
                recorded = await client.post('/api/v2/skill-sync/reports', headers=headers, json={'items': [], 'uses': [use]})
                if recorded.status_code != 200 or recorded.json()['uses_recorded'] != 1:
                    raise RuntimeError('usage_fixture_event_failed')
                from backend.memory_app.v2.library import LibraryRead
                from backend.memory_app.v2.weekly.summary import WeeklySummary
                reference = datetime.now(timezone.utc) + timedelta(days=61)
                with user_context(authorize_user(application.state.server_users, seed_actor)):
                    library = LibraryRead(records, service, child.state.recognition_documents, workspace)
                    projected = WeeklySummary(library).get('weekly-ui', reference=reference)
                if not all(projected['counts'].values()):
                    raise RuntimeError('usage_fixture_six_groups_missing')
                methods = await client.get('/api/v2/projects/weekly-ui/skill-exports/methods', headers=headers)
                (root / 'weekly-reference.json').write_text(json.dumps({'reference': reference.isoformat(),
                    'value': projected, 'methods': methods.json()['items']}), encoding='utf-8')
                disabled = await client.put(preferences, headers=headers,
                    json={'expected_revision': enabled.json()['revision'], 'usage_enabled': False})
                if disabled.status_code != 200 or disabled.json()['usage_enabled'] is not False:
                    raise RuntimeError('usage_fixture_disable_failed')
                with user_context(authorize_user(application.state.server_users, seed_actor)):
                    stored = records.list('v2_agent_skill_uses')
                (root / 'usage-fixture.json').write_text(json.dumps({'use': use, 'preference': disabled.json(),
                    'stored_fields': [sorted(row.payload) for row in stored]}), encoding='utf-8')
            (root / 'weekly-fixture.json').write_text(json.dumps({'project_id': 'weekly-ui',
                'method_id': method['id'], 'export_id': saved['id'], 'document_id': document['document_id'], 'model_calls': 0}), encoding='utf-8')

    @application.middleware('http')
    async def record(request, call_next):
        entry = {'method': request.method, 'path': request.url.path, 'query': dict(request.query_params)}
        if request.url.path.endswith('/publication') and request.method in {'PUT', 'DELETE'}:
            body = await request.json()
            entry['expected_revision'] = body.get('expected_revision')
        if request.url.path == '/api/v2/skill-sync/preferences' and request.method == 'PUT':
            body = await request.json()
            entry.update(expected_revision=body.get('expected_revision'), usage_enabled=body.get('usage_enabled'))
        with (root / 'requests.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(entry) + '\n')
        return await call_next(request)

    server = uvicorn.Server(uvicorn.Config(application, host='127.0.0.1', port=port,
        lifespan='off', access_log=False, log_level='info', use_colors=False))

    async def serve():
        async with application.router.lifespan_context(application):
            await seed()
            await server.serve()

    try:
        loop.run_until_complete(serve())
        loop.run_until_complete(loop.shutdown_asyncgens())
    finally:
        loop.close()


if __name__ == '__main__':
    main()
