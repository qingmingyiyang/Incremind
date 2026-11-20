import asyncio
import json
import os
from pathlib import Path
import socket
import sys


def main():
    repository = Path(__file__).resolve().parents[3]
    root = Path(sys.argv[1]).resolve(strict=True)
    if not root.is_relative_to((repository / 'work/r').resolve()):
        allocated = repository / 'work' / 'y7-ui'
        if allocated.resolve() != allocated.absolute() or not root.is_relative_to(allocated.resolve()):
            raise ValueError('技能导入检查必须使用任务隔离目录')
        marker = json.loads((allocated / '.y7-ui-samples.json').read_text(encoding='utf-8'))
        if marker != {'task': 'Y7-ui', 'repository': repository.as_posix(), 'purpose': 'isolated samples'}:
            raise ValueError('隔离样例所有权不匹配')
    port = int(sys.argv[2])
    seed_mode = sys.argv[3:] == ['seed']
    if sys.argv[3:] and not seed_mode:
        raise ValueError('技能导入样例模式无效')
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
    # Windows 的唤醒通道先创建，随后禁止样例服务外连和启动进程。
    loop = asyncio.new_event_loop()

    def isolate(event, arguments):
        if event in {'socket.connect', 'subprocess.Popen'}:
            raise RuntimeError('技能导入验收禁止外部连接和进程')

    sys.addaudithook(isolate)
    import httpx
    import uvicorn
    from backend.memory_app.app import create_server_app
    from backend.memory_app.v2.external_agent_settings import external_agent_settings, replace_external_agent_settings
    from backend.security.user_context import authorize_user, user_context
    from backend.shared.deployment import DeploymentLayout

    application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=port)
    registry = application.state.device_registry
    admin = registry.exchange(registry.issue_pairing(user_id='local-user', actor='install')['code'], name='技能导入验收管理员')
    actor = registry.authenticate(admin['key'])
    user = application.state.server_users.create(actor, name='技能导入独立验收', login_name='imports-ui', password='Y7-ui-test-password')
    application.state.server_users.create(actor, name='另一份独立空间', login_name='imports-other', password='Y7-other-test-password')
    seed = registry.exchange(registry.issue_pairing(user_id=user['user_id'], actor=actor.device_id)['code'], name='技能导入样例创建')
    seed_actor = registry.authenticate(seed['key'])
    headers = {'Authorization': 'Bearer ' + seed['key'], 'Origin': f'http://127.0.0.1:{port}'}

    async def prepare():
        transport = httpx.ASGITransport(app=application, client=('192.0.2.71', 40154))
        async with httpx.AsyncClient(transport=transport, base_url=f'http://127.0.0.1:{port}', trust_env=False) as client:
            settings = await client.get('/api/recognition/settings', headers=headers)
            settings.raise_for_status()
            disabled = await client.put('/api/recognition/settings', headers=headers, json={
                'purpose': 'generation', 'allow_remote': False,
                'expected_revision': settings.json()['generation']['revision']})
            disabled.raise_for_status()
        child = application.state.server_user_pool._children[user['user_id']].application
        await child.state.memory_daily_jobs.stop()
        with user_context(authorize_user(application.state.server_users, seed_actor)):
            records = child.state.recognition_records
            replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                'daily_limit': 200, 'clients': {'codex': True, 'claude': True}},
                expected_revision=external_agent_settings(records)['revision'])
        if seed_mode:
            transport = httpx.ASGITransport(app=application, client=('192.0.2.71', 40154))
            async with httpx.AsyncClient(transport=transport, base_url=f'http://127.0.0.1:{port}', trust_env=False) as client:
                for target, methods in {
                    'codex': [('common-method', '操作之前核对条件。'), ('conflict-method', '保留第一边原文。'), ('codex-only', '本次自建资料。')],
                    'claude': [('common-method', '操作之前核对条件。'), ('conflict-method', '保留第二边原文。'), ('claude-only', '另一份自建资料。')],
                }.items():
                    files = [('files', (name + '/SKILL.md',
                        f'---\nname: {name}\ndescription: 自建技能资料\n---\n\n{body}\n'.encode('utf-8'), 'text/markdown'))
                        for name, body in methods]
                    imported = await client.post('/api/v2/skill-imports', headers=headers, data={'target': target}, files=files)
                    imported.raise_for_status()
        (root / 'fixture.json').write_text(json.dumps({'user_id': user['user_id'], 'model_calls': 0}), encoding='utf-8')

    @application.middleware('http')
    async def record(request, call_next):
        entry = {'method': request.method, 'path': request.url.path}
        if request.url.path == '/api/v2/skill-imports' and request.method == 'POST':
            await request.body()
            async with request.form() as form:
                entry['fields'] = list(form.keys())
                entry['target'] = form.get('target')
                entry['files'] = [{'path': value.filename, 'size': value.size}
                    for value in form.getlist('files')]
        elif request.url.path.endswith(('/adoption', '/publication')) and request.method in {'POST', 'PUT', 'DELETE'}:
            entry['body'] = await request.json()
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
                print(f'Y7 fixture ready at {port}', file=sys.stderr, flush=True)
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
