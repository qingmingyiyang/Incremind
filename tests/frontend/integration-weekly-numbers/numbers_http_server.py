import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import sys


def main():
    repository = Path(__file__).resolve().parents[3]
    root = Path(sys.argv[1]).resolve(strict=True)
    allocated = repository / 'work' / 'y9-ui'
    if not root.is_relative_to((repository / 'work/r').resolve()):
        if allocated.resolve() != allocated.absolute() or not root.is_relative_to(allocated.resolve()):
            raise ValueError('周数字验收必须使用任务隔离目录')
        marker = json.loads((allocated / '.y9-ui-samples.json').read_text(encoding='utf-8'))
        if marker != {'task': 'Y9-ui', 'repository': repository.as_posix(), 'purpose': 'isolated samples'}:
            raise ValueError('周数字样例所有权不匹配')
    port = int(sys.argv[2])
    sys.path.insert(0, str(repository))
    from tests.memory_app.v2.test_server_product_composition import environment
    isolated = environment(root, root)
    isolated.update(PYTHONPATH=str(repository / 'src'), APPDATA=str(root / 'appdata'),
        CODEX_HOME=str(root / 'codex'), CLAUDE_CONFIG_DIR=str(root / 'claude'),
        LITELLM_LOCAL_MODEL_COST_MAP='True', TEMP=str(root / 'temp'), TMP=str(root / 'temp'))
    for directory in ('bin', 'temp'):
        (root / directory).mkdir(exist_ok=True)
    isolated['PATH'] = str(root / 'bin')
    os.environ.clear()
    os.environ.update(isolated)
    sys.path.insert(0, str(repository / 'src'))
    from cryptography.fernet import Fernet
    os.environ['CHRIPTMAS_SERVER_MASTER_KEY'] = Fernet.generate_key().decode('ascii')
    # 先创建 Windows 唤醒通道，再禁止验收服务连接外部和启动进程。
    loop = asyncio.new_event_loop()

    def isolate(event, arguments):
        if event in {'socket.connect', 'subprocess.Popen'}:
            raise RuntimeError('周数字验收禁止外部连接和进程')

    sys.addaudithook(isolate)
    import httpx
    import uvicorn
    from backend.memory_app.app import create_server_app
    from backend.memory_app.document_recognition import ensure_document_experience
    from backend.memory_app.workspace_generation import _draft
    from backend.memory_app.v2.external_agent_settings import external_agent_settings, replace_external_agent_settings
    from backend.memory_app.v2.library import LibraryRead
    from backend.memory_app.v2.links import InsightLinks
    from backend.memory_app.v2.weekly.summary import WeeklySummary
    from backend.recognition import WorkScope
    from backend.security.user_context import authorize_user, user_context
    from backend.shared.deployment import DeploymentLayout

    application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=port)
    registry = application.state.device_registry
    admin = registry.exchange(registry.issue_pairing(user_id='local-user', actor='install')['code'], name='周数字验收管理员')
    actor = registry.authenticate(admin['key'])
    user = application.state.server_users.create(actor, name='周数字独立验收', login_name='numbers-ui', password='Y9-ui-test-password')
    application.state.server_users.create(actor, name='周数字另一账号', login_name='numbers-other', password='Y9-other-test-password')
    seed = registry.exchange(registry.issue_pairing(user_id=user['user_id'], actor=actor.device_id)['code'], name='周数字样例创建')
    seed_actor = registry.authenticate(seed['key'])
    headers = {'Authorization': 'Bearer ' + seed['key'], 'Origin': f'http://127.0.0.1:{port}'}

    async def prepare():
        transport = httpx.ASGITransport(app=application, client=('192.0.2.99', 40158))
        async with httpx.AsyncClient(transport=transport, base_url=f'http://127.0.0.1:{port}', trust_env=False) as client:
            current = await client.get('/api/recognition/settings', headers=headers)
            current.raise_for_status()
            disabled = await client.put('/api/recognition/settings', headers=headers, json={'purpose': 'generation',
                'allow_remote': False, 'expected_revision': current.json()['generation']['revision']})
            disabled.raise_for_status()
            child = application.state.server_user_pool._children[user['user_id']].application
            await child.state.memory_daily_jobs.stop()
            service, records, workspace = child.state.recognition_service, child.state.recognition_records, child.state.workspace_domains

            def context():
                return user_context(authorize_user(application.state.server_users, seed_actor))

            async def project(name):
                response = await client.post('/api/v2/projects', headers=headers, json={'name': name})
                response.raise_for_status()
                return response.json()['id']

            async def document(project_id, title):
                source = '验收之前核对实际证据，并保留认识的适用条件。'
                with context():
                    item = workspace.items.create(project_id, 'text', title, source)
                    reviewed = _draft({'title': title, 'summary': source, 'topics': [], 'facts': [], 'todos': [],
                        'uncertainties': [], 'people': [], 'dates': [], 'suggestions': []}, source)
                    item = workspace.items.update(item['id'], project_id, {'staged'}, status='ready', draft=reviewed)
                    saved = await workspace.review.confirm(item['id'], {'project_id': project_id, 'expected_revision': item['revision']})
                    evidence, _ = ensure_document_experience(child.state.recognition_documents, service, project_id, saved['document_id'])
                return evidence

            def propose(project_id, evidence, text):
                with context():
                    return service.propose(scope=WorkScope('local-user', project_id), content=text,
                        conditions=['验收之前'], source_experience_ids=[evidence])

            async def confirm(project_id, evidence, text):
                proposed = propose(project_id, evidence, text)
                response = await client.post('/api/v2/library/insights/' + proposed.id + '/confirm', headers=headers,
                    json={'project_id': project_id, 'expected_revision': proposed.revision})
                response.raise_for_status()
                return response.json()

            first, other = await project('周数字样例'), await project('另一份本人项目')
            evidence, other_evidence = await document(first, '周数字实际原件'), await document(other, '另一份实际原件')
            method = await confirm(first, evidence, '验收之前先核对实际证据。')
            opposed = await confirm(first, evidence, '另一项可以核对的认识。')
            await confirm(other, other_evidence, '另一项目的独立认识。')
            propose(first, evidence, '等待用户逐条确认的认识。')
            with context():
                settings = external_agent_settings(records)
                replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                    'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=settings['revision'])
            published = await client.post(f'/api/v2/projects/{first}/skill-exports', headers=headers,
                json={'sources': [{'id': method['id'], 'revision': method['revision']}], 'publish': True})
            published.raise_for_status()
            preference = await client.put('/api/v2/skill-sync/preferences', headers=headers,
                json={'expected_revision': 0, 'usage_enabled': True})
            preference.raise_for_status()
            manifest = await client.get('/api/v2/skill-sync/manifest', headers=headers)
            manifest.raise_for_status()
            items = manifest.json()['items']
            uses = [{'name': item['name'], 'target': item['target'], 'time': datetime.now(timezone.utc).isoformat()} for item in items]
            used = await client.post('/api/v2/skill-sync/reports', headers=headers, json={'items': [], 'uses': uses})
            used.raise_for_status()
            if used.json()['uses_recorded'] != len(uses):
                raise ValueError('周数字使用事件未建立真实归属')
            codex = next(item for item in items if item['target'] == 'codex')
            conflict = await client.post('/api/v2/skill-sync/reports', headers=headers, json={'items': [{
                'name': codex['name'], 'target': 'codex', 'revision': codex['revision'],
                'result': 'conflict', 'directory_names': [codex['name']]}]})
            conflict.raise_for_status()
            changed = await client.patch('/api/v2/library/insights/' + method['id'], headers=headers,
                json={'project_id': first, 'expected_revision': method['revision'],
                    'text': '验收之前核对证据，再核对适用条件。', 'conditions': ['验收之前']})
            changed.raise_for_status()
            with context():
                links = InsightLinks(records, service, source_owner=records)
                relation = links.propose(first, method['id'], opposed['id'], 'refutes', '自建周数字验证关系')
                links.review(first, relation['id'], relation['revision'], True)
                library = LibraryRead(records, service, child.state.recognition_documents, workspace)
                for name, reference in {
                    'future': datetime.now(timezone.utc) + timedelta(days=61),
                    'cross-year': datetime(2027, 1, 4, 12, tzinfo=timezone(timedelta(hours=8))),
                }.items():
                    value = WeeklySummary(library).get(first, reference=reference)
                    (root / ('numbers-' + name + '.json')).write_text(json.dumps({
                        'kind': 'production-read-model-reference', 'reference': reference.isoformat(), 'value': value}), encoding='utf-8')
            (root / 'numbers-fixture.json').write_text(json.dumps({'project_id': first, 'other_project_id': other,
                'inputs': 2, 'confirmed': 3, 'used_methods': 1, 'model_calls': 0}), encoding='utf-8')

    @application.middleware('http')
    async def record(request, call_next):
        entry = {'method': request.method, 'path': request.url.path, 'query': dict(request.query_params)}
        response = await call_next(request)
        entry['status'] = response.status_code
        with (root / 'requests.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(entry) + '\n')
        return response

    server = uvicorn.Server(uvicorn.Config(application, host='127.0.0.1', port=port,
        lifespan='off', access_log=False, log_level='info', use_colors=False))
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(('127.0.0.1', port))

    async def requested_stop():
        announced = False
        while not server.should_exit:
            if server.started and not announced:
                print(f'Y9 fixture ready at {port}', file=sys.stderr, flush=True)
                announced = True
            if (root / 'stop-requested').exists():
                server.should_exit = True
            await asyncio.sleep(.1)

    async def serve():
        async with application.router.lifespan_context(application):
            await prepare()
            async with asyncio.TaskGroup() as group:
                stopping = group.create_task(requested_stop())
                await server.serve(sockets=[listener])
                stopping.cancel()

    try:
        loop.run_until_complete(serve())
        loop.run_until_complete(loop.shutdown_asyncgens())
    finally:
        listener.close()
        loop.close()


if __name__ == '__main__':
    main()
