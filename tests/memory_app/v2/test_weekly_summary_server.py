import asyncio
from datetime import datetime, timedelta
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


def test_real_server_weekly_summary_is_read_only_and_bound_to_authenticated_user(tmp_path, monkeypatch):
    assigned = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    assert assigned.is_relative_to(Path(__file__).resolve().parents[3] / 'work')
    root = assigned / ('ws-' + uuid4().hex[:6])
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
            audit['connections' if event == 'socket.connect' else 'spawns'] += 1
            raise RuntimeError('每周汇总验收禁止外部连接和进程')

    sys.addaudithook(observe)

    async def scenario():
        from backend.memory_app.app import create_server_app
        application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=8140)
        async with application.router.lifespan_context(application):
            transport = httpx.ASGITransport(app=application, client=('192.0.2.19', 38140))
            async with httpx.AsyncClient(transport=transport, base_url='http://127.0.0.1:8140', trust_env=False) as client:
                registry = application.state.device_registry
                issued = registry.issue_pairing(user_id='local-user', actor='install')
                exchange = await client.post('/api/v2/devices/exchange', json={'code': issued['code'], 'name': '本次每周汇总验收'})
                assert exchange.status_code == 201
                key = exchange.json()['key']
                own = {'Authorization': 'Bearer ' + key, 'Origin': 'http://127.0.0.1:8140'}
                assert (await client.get('/api/v2/weekly/summary')).status_code == 401
                settings = await client.get('/api/recognition/settings', headers=own)
                assert settings.status_code == 200
                disabled = await client.put('/api/recognition/settings', headers=own, json={
                    'purpose': 'generation', 'allow_remote': False,
                    'expected_revision': settings.json()['generation']['revision']})
                assert disabled.status_code == 200
                child = application.state.server_user_pool._children['local-user'].application
                identity = registry.authenticate(key)
                with user_context(authorize_user(application.state.server_users, identity)):
                    service, records = child.state.recognition_service, child.state.recognition_records
                    scope = WorkScope('local-user', 'alpha')
                    evidence = service.stage_experience(scope=scope, content='本次真实领域依据')
                    candidate = service.propose(scope=scope, content='交付前核对来源', conditions=['交付之前'],
                        source_experience_ids=[evidence])
                await child.state.memory_daily_jobs.stop()
                before = records.change_stamp()
                result = await client.get('/api/v2/weekly/summary', headers=own, params={'project_id': 'alpha'})
                assert result.status_code == 200
                assert result.json()['counts']['pending'] == result.json()['overall_counts']['pending'] == 1
                assert result.json()['groups']['pending'][0]['id'] == candidate.id
                assert result.json()['groups']['pending'][0]['namespace'] == 'personal/local-user/default'
                assert records.change_stamp() == before
                assert len(records.list('v2_skill_sync_states')) == 0
                assert len(records.list('v2_skill_publications')) == 0
                assert records.read('recognition_candidates', candidate.id).payload['state'] == 'pending'
                confirmed = await client.post('/api/v2/library/insights/' + candidate.id + '/confirm',
                    headers=own, json={'project_id': 'alpha', 'expected_revision': candidate.revision})
                assert confirmed.status_code == 200
                stamp = records.change_stamp()
                summary = (await client.get('/api/v2/weekly/summary', headers=own)).raise_for_status().json()
                filtered = (await client.get('/api/v2/weekly/summary', headers=own,
                    params={'project_id': 'alpha', 'q': '仅用于验证筛选边界'})).raise_for_status().json()
                assert summary['metrics']['confirmed'] == 1
                assert summary['metrics']['used_methods'] is None
                assert summary['metrics']['median_days_to_first_use'] is None
                assert filtered['metrics'] == summary['metrics'] == summary['weeks'][0]['metrics']
                assert filtered['weeks'] == summary['weeks'] and len(summary['weeks']) == 5
                starts = [datetime.fromisoformat(row['week_start']) for row in summary['weeks']]
                assert all(start.weekday() == 0 and start.hour == start.minute == start.second == 0
                    and start.utcoffset() == timedelta(hours=8) for start in starts)
                assert all(newer - older == timedelta(days=7) for newer, older in zip(starts, starts[1:]))
                assert all(row['metrics']['confirmed'] == 0 for row in summary['weeks'][1:])
                assert records.change_stamp() == stamp
                created = await client.post('/api/v2/server/users', headers=own, json={'name': '本次汇总隔离账号'})
                assert created.status_code == 201
                other_id = created.json()['user_id']
                pair = registry.issue_pairing(user_id=other_id, actor=identity.device_id)
                other_exchange = await client.post('/api/v2/devices/exchange', json={'code': pair['code'], 'name': '隔离设备'})
                assert other_exchange.status_code == 201
                other = {'Authorization': 'Bearer ' + other_exchange.json()['key'], 'Origin': own['Origin']}
                isolated = await client.get('/api/v2/weekly/summary', headers=other)
                assert isolated.status_code == 200 and isolated.json()['counts']['pending'] == 0
                assert isolated.json()['groups']['pending'] == [] and candidate.id not in isolated.text
                assert isolated.json()['metrics']['confirmed'] == 0
                assert all(row['metrics']['confirmed'] == 0 for row in isolated.json()['weeks'])
                assert str(key) not in result.text
        assert application.state.server_user_pool.loaded_user_ids == ()

    try:
        loop.run_until_complete(asyncio.wait_for(scenario(), 180))
        assert audit['connections'] == audit['spawns'] == 0
        assert list(authentication.iterdir()) == []
    finally:
        audit['active'] = False
        loop.close()
