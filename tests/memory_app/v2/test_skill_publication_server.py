import asyncio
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


def test_real_server_pairing_publication_manifest_reports_and_same_origin(tmp_path, monkeypatch):
    assigned = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    assert assigned.is_relative_to(Path(__file__).resolve().parents[3] / 'work')
    root = assigned / ('sv-' + uuid4().hex[:6])
    assert not root.exists()
    for key in STARTUP_ENVIRONMENT:
        monkeypatch.delenv(key, raising=False)
    for key, value in environment(root, tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv('CHRIPTMAS_SERVER_MASTER_KEY', Fernet.generate_key().decode('ascii'))
    monkeypatch.setenv('LITELLM_LOCAL_MODEL_COST_MAP', 'True')
    binaries, authentication = tmp_path / 'bin', tmp_path / 'auth'
    binaries.mkdir()
    authentication.mkdir()
    monkeypatch.setenv('PATH', str(binaries))
    monkeypatch.setenv('CODEX_HOME', str(authentication))
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(authentication))
    loop = standard_event_loop()
    audit = {'active': True, 'connections': 0, 'spawns': 0}

    def observe(event, arguments):
        if audit['active'] and event in {'socket.connect', 'subprocess.Popen'}:
            key = 'connections' if event == 'socket.connect' else 'spawns'
            audit[key] += 1
            raise RuntimeError('离线发布验收禁止外部连接和进程')

    sys.addaudithook(observe)

    async def scenario():
        from backend.memory_app.app import create_server_app
        from backend.memory_app.v2.external_agent_settings import replace_external_agent_settings
        application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=8135)
        async with application.router.lifespan_context(application):
            transport = httpx.ASGITransport(app=application, client=('192.0.2.18', 38135))
            async with httpx.AsyncClient(transport=transport, base_url='http://127.0.0.1:8135', trust_env=False) as client:
                issued = application.state.device_registry.issue_pairing(user_id='local-user', actor='install')
                exchanged = await client.post('/api/v2/devices/exchange', json={'code': issued['code'], 'name': '本次同步验收'})
                assert exchanged.status_code == 201
                key = exchanged.json()['key']
                own = {'Authorization': 'Bearer ' + key, 'Origin': 'http://127.0.0.1:8135'}
                assert (await client.get('/api/v2/skill-sync/manifest')).status_code == 401
                response = await client.get('/api/recognition/settings', headers=own)
                assert response.status_code == 200
                child = application.state.server_user_pool._children['local-user'].application
                assert child.state.recognition_records.database_path.is_relative_to(root / 'users/local-user')
                response = await client.put('/api/recognition/settings', headers=own, json={
                    'purpose': 'generation', 'allow_remote': False,
                    'expected_revision': response.json()['generation']['revision']})
                assert response.status_code == 200
                identity = application.state.device_registry.authenticate(key)
                with user_context(authorize_user(application.state.server_users, identity)):
                    records = child.state.recognition_records
                    service = child.state.recognition_service
                    replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                        'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=0)
                    scope = WorkScope('local-user', 'alpha')
                    evidence = service.stage_experience(scope=scope, content='本次离线服务器方法依据。')
                    proposed = service.propose(scope=scope, content='交付之前核对来源。',
                        conditions=['交付之前'], source_experience_ids=[evidence])
                confirmed = await client.post('/api/v2/library/insights/' + proposed.id + '/confirm', headers=own,
                    json={'project_id': 'alpha', 'expected_revision': proposed.revision})
                assert confirmed.status_code == 200
                method = confirmed.json()
                path = '/api/v2/projects/alpha/skill-exports'
                body = {'sources': [{'id': method['id'], 'revision': method['revision']}], 'publish': True}
                missing = await client.post(path, headers={'Authorization': own['Authorization']}, json=body)
                assert missing.status_code == 403 and missing.json()['detail'] == 'same_origin_required'
                bad = await client.post(path, headers={**own, 'Origin': 'http://other.example'}, json=body)
                assert bad.status_code == 403 and bad.json()['detail'] == 'same_origin_required'
                published = await client.post(path, headers=own, json=body)
                assert published.status_code == 200
                manifest = await client.get('/api/v2/skill-sync/manifest', headers=own)
                assert manifest.status_code == 200 and len(manifest.json()['items']) == 2
                item = manifest.json()['items'][0]
                report = {'items': [{'name': item['name'], 'target': item['target'], 'revision': item['revision'],
                    'result': 'written', 'directory_names': [item['name']]}]}
                missing = await client.post('/api/v2/skill-sync/reports',
                    headers={'Authorization': own['Authorization']}, json=report)
                assert missing.status_code == 403 and missing.json()['detail'] == 'same_origin_required'
                accepted = await client.post('/api/v2/skill-sync/reports', headers=own, json=report)
                assert accepted.status_code == 200 and accepted.json()['accepted'] == 1
                receipts = await client.get('/api/v2/settings/egress-receipts', headers=own)
                assert receipts.status_code == 200
                created_user = await client.post('/api/v2/server/users', headers=own, json={'name': '本次隔离账号'})
                assert created_user.status_code == 201
                other_id = created_user.json()['user_id']
                other_pair = application.state.device_registry.issue_pairing(user_id=other_id, actor=identity.device_id)
                other_exchange = await client.post('/api/v2/devices/exchange',
                    json={'code': other_pair['code'], 'name': '隔离同步设备'})
                assert other_exchange.status_code == 201
                other = {'Authorization': 'Bearer ' + other_exchange.json()['key'], 'Origin': own['Origin']}
                other_manifest = await client.get('/api/v2/skill-sync/manifest', headers=other)
                assert other_manifest.status_code == 200 and other_manifest.json()['items'] == []
                other_report = await client.post('/api/v2/skill-sync/reports', headers=other, json=report)
                assert other_report.status_code == 200 and other_report.json()['accepted'] == 0
                with user_context(authorize_user(application.state.server_users, identity)):
                    states = [row for row in records.list('v2_skill_sync_states') if row.payload['kind'] == 'report']
                    assert len(states) == 1 and states[0].payload['device_id'] == identity.device_id
                assert str(key) not in manifest.text and str(key) not in accepted.text
        assert application.state.server_user_pool.loaded_user_ids == ()

    try:
        loop.run_until_complete(asyncio.wait_for(scenario(), 180))
        assert audit['connections'] == 0 and audit['spawns'] == 0
        assert list(authentication.iterdir()) == []
    finally:
        audit['active'] = False
        loop.close()
