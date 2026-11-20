import asyncio
import gc
import os
from pathlib import Path
import sys
from uuid import uuid4

from cryptography.fernet import Fernet
import httpx

from backend.recognition import WorkScope
from backend.security.user_context import authorize_user, user_context
from backend.shared.deployment import DeploymentLayout
from tests.memory_app.v2.test_server_product_composition import environment
from tests.memory_app.v2.test_skill_exports_full_factory import STARTUP_ENVIRONMENT, standard_event_loop


def test_real_server_preferences_and_event_writes_use_device_owner_and_origin(tmp_path, monkeypatch):
    isolation = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    root = isolation / ('au-' + uuid4().hex[:6])
    assert 'work' in isolation.parts and root.is_relative_to(isolation)
    assert tmp_path.resolve(strict=True).is_relative_to(isolation)
    for key in STARTUP_ENVIRONMENT:
        monkeypatch.delenv(key, raising=False)
    for key, value in environment(root, tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv('CHRIPTMAS_SERVER_MASTER_KEY', Fernet.generate_key().decode('ascii'))
    monkeypatch.setenv('LITELLM_LOCAL_MODEL_COST_MAP', 'True')
    binaries, auth = tmp_path / 'bin', tmp_path / 'auth'
    binaries.mkdir()
    auth.mkdir()
    monkeypatch.setenv('PATH', str(binaries))
    monkeypatch.setenv('CODEX_HOME', str(auth))
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(auth))
    # 先回收此前领域 HTTP 测试的旧循环，场景内仍禁止所有连接和进程。
    gc.collect()
    loop = standard_event_loop()
    audit = {'active': True, 'calls': 0, 'events': []}

    def observe(event, arguments):
        if audit['active'] and event in {'socket.connect', 'subprocess.Popen'}:
            audit['calls'] += 1
            frame = sys._getframe(1)
            callers = []
            for _ in range(8):
                if frame is None:
                    break
                callers.append((Path(frame.f_code.co_filename).name, frame.f_code.co_name, frame.f_lineno))
                frame = frame.f_back
            audit['events'].append({'event': event, 'callers': callers})
            raise RuntimeError('使用记录验收禁止外部连接及进程')

    sys.addaudithook(observe)

    async def scenario():
        from backend.memory_app.app import create_server_app
        from backend.memory_app.v2.external_agent_settings import replace_external_agent_settings
        app = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=8143)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(base_url='http://127.0.0.1:8143', trust_env=False,
                    transport=httpx.ASGITransport(app=app, client=('192.0.2.21', 38143))) as client:
                registry = app.state.device_registry
                pair = registry.issue_pairing(user_id='local-user', actor='install')
                exchanged = await client.post('/api/v2/devices/exchange', json={'code': pair['code'], 'name': '本次使用验收'})
                assert exchanged.status_code == 201
                key = exchanged.json()['key']
                own = {'Authorization': 'Bearer ' + key, 'Origin': 'http://127.0.0.1:8143'}
                path = '/api/v2/skill-sync/preferences'
                assert (await client.get(path)).status_code == 401
                initial = await client.get(path, headers=own)
                assert initial.status_code == 200 and initial.json()['usage_enabled'] is False
                assert (await client.put(path, headers={'Authorization': own['Authorization']},
                    json={'expected_revision': 0, 'usage_enabled': True})).status_code == 403
                enabled = await client.put(path, headers=own, json={'expected_revision': 0, 'usage_enabled': True})
                assert enabled.status_code == 200
                child = app.state.server_user_pool._children['local-user'].application
                settings = await client.get('/api/recognition/settings', headers=own)
                assert (await client.put('/api/recognition/settings', headers=own, json={'purpose': 'generation',
                    'allow_remote': False, 'expected_revision': settings.json()['generation']['revision']})).status_code == 200
                identity = registry.authenticate(key)
                with user_context(authorize_user(app.state.server_users, identity)):
                    records, service = child.state.recognition_records, child.state.recognition_service
                    replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                        'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=0)
                    scope = WorkScope('local-user', 'alpha')
                    source = service.stage_experience(scope=scope, content='本次真实方法依据')
                    candidate = service.propose(scope=scope, content='交付前检查条件', conditions=['交付之前'], source_experience_ids=[source])
                confirmed = await client.post('/api/v2/library/insights/' + candidate.id + '/confirm', headers=own,
                    json={'project_id': 'alpha', 'expected_revision': candidate.revision})
                assert confirmed.status_code == 200
                method = confirmed.json()
                published = await client.post('/api/v2/projects/alpha/skill-exports', headers=own,
                    json={'sources': [{'id': method['id'], 'revision': method['revision']}], 'publish': True})
                assert published.status_code == 200
                manifest = await client.get('/api/v2/skill-sync/manifest', headers=own)
                assert manifest.status_code == 200 and manifest.json()['usage_enabled'] is True
                with user_context(authorize_user(app.state.server_users, identity)):
                    receipt = next(row.payload for row in records.list('v2_skill_publications') if row.payload['kind'] == 'receipt')
                use = {'name': manifest.json()['items'][0]['name'], 'time': receipt['at'], 'target': 'codex'}
                result = await client.post('/api/v2/skill-sync/reports', headers=own, json={'items': [], 'uses': [use]})
                assert result.status_code == 200 and result.json()['uses_recorded'] == 1
                with user_context(authorize_user(app.state.server_users, identity)):
                    assert dict(records.list('v2_agent_skill_uses')[0].payload) == use
                    assert records.read('v2_usage_insight', method['id']).payload['agent_count'] == 1
                created = await client.post('/api/v2/server/users', headers=own, json={'name': '本次隔离账号'})
                assert created.status_code == 201
                other_id = created.json()['user_id']
                other_pair = registry.issue_pairing(user_id=other_id, actor=identity.device_id)
                other_exchange = await client.post('/api/v2/devices/exchange', json={'code': other_pair['code'], 'name': '隔离设备'})
                other = {'Authorization': 'Bearer ' + other_exchange.json()['key'], 'Origin': own['Origin']}
                assert (await client.get(path, headers=other)).json()['usage_enabled'] is False
                assert (await client.put(path, headers=other, json={'expected_revision': 0, 'usage_enabled': True})).status_code == 200
                denied = await client.post('/api/v2/skill-sync/reports', headers=other, json={'items': [], 'uses': [use]})
                assert denied.status_code == 200 and denied.json()['uses_unknown'] == 1
                assert key not in manifest.text and key not in result.text
        assert app.state.server_user_pool.loaded_user_ids == ()

    try:
        loop.run_until_complete(asyncio.wait_for(scenario(), 180))
        assert audit['calls'] == 0, audit['events']
        assert list(auth.iterdir()) == []
    finally:
        audit['active'] = False
        loop.close()
