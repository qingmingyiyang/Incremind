import os
from pathlib import Path
import socket
import sys
from uuid import uuid4

from cryptography.fernet import Fernet
import httpx

from tests.memory_app.v2.test_server_product_composition import environment
from tests.memory_app.v2.test_skill_exports_full_factory import original_lifespan, standard_event_loop


def test_real_http_import_usage_and_conflict_read_model(tmp_path, monkeypatch):
    isolation = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    assert 'work' in isolation.parts
    assert tmp_path.resolve(strict=True).is_relative_to(isolation)
    root = isolation / ('h-' + uuid4().hex[:6])
    assert root.is_relative_to(isolation)
    for key, value in environment(root, tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv('CHRIPTMAS_SERVER_MASTER_KEY', Fernet.generate_key().decode('ascii'))
    monkeypatch.setenv('LITELLM_LOCAL_MODEL_COST_MAP', 'True')
    auth, binaries = tmp_path / 'auth', tmp_path / 'bin'
    auth.mkdir()
    binaries.mkdir()
    for key in ('CODEX_HOME', 'CLAUDE_CONFIG_DIR'):
        monkeypatch.setenv(key, str(auth))
    monkeypatch.setenv('PATH', str(binaries))
    from backend.memory_app.app import create_server_app
    from backend.shared.deployment import DeploymentLayout
    from backend.security.user_context import authorize_user, user_context
    from backend.memory_app.v2.external_agent_settings import replace_external_agent_settings
    audit = {'active': True, 'external': 0}

    def observe(event, arguments):
        if audit['active'] and (event == 'subprocess.Popen' or event == 'socket.connect'
                and (not isinstance(arguments[1], tuple) or arguments[1][0] != '127.0.0.1')):
            audit['external'] += 1
            raise RuntimeError('导入历史验收只允许本机HTTP连接')

    listener, loop = socket.socket(), standard_event_loop()
    listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    sys.addaudithook(observe)
    try:
        app = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=port)
        with original_lifespan(app, listener, loop) as endpoint:
            with httpx.Client(base_url=endpoint, headers={'Origin': endpoint}, trust_env=False, timeout=60) as client:
                registry = app.state.device_registry
                pair = registry.issue_pairing(user_id='local-user', actor='install')
                response = client.post('/api/v2/devices/exchange', json={'code': pair['code'], 'name': '历史样例设备'})
                assert response.status_code == 201
                identity = registry.authenticate(response.json()['key'])
                client.headers['Authorization'] = 'Bearer ' + response.json()['key']
                assert client.get('/api/v2/settings').status_code == 200
                child = app.state.server_user_pool._children['local-user'].application
                with user_context(authorize_user(app.state.server_users, identity)):
                    records = child.state.recognition_records
                    replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                        'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=0)
                raw = b'---\nname: history-method\ndescription: Verify history\n---\n\nRetain the original.\n'
                uploaded = client.post('/api/v2/skill-imports', data={'target': 'codex'},
                    files=[('files', ('nested/handwritten/SKILL.md', raw, 'text/markdown'))])
                assert uploaded.status_code == 201
                original = uploaded.json()['items'][0]
                adopted = client.post('/api/v2/skill-imports/' + original['id'] + '/adoption',
                    json={'expected_revision': original['revision']})
                assert adopted.status_code == 200
                assert client.put('/api/v2/skill-sync/preferences',
                    json={'expected_revision': 0, 'usage_enabled': True}).status_code == 200
                item = client.get('/api/v2/skill-sync/manifest').json()['items'][0]
                with user_context(authorize_user(app.state.server_users, identity)):
                    receipt = next(row.payload for row in records.list('v2_skill_publications')
                        if row.payload.get('kind') == 'receipt')
                use = {'name': item['name'], 'time': receipt['at'], 'target': 'codex'}
                reported = client.post('/api/v2/skill-sync/reports', json={'uses': [use], 'items': [{
                    'name': item['name'], 'target': 'codex', 'revision': item['revision'],
                    'result': 'conflict', 'directory_names': ['nested/handwritten']}]})
                assert reported.status_code == 200 and reported.json()['uses_recorded'] == 1
                for params in ({}, {'project_id': original['project_id']}):
                    summary = client.get('/api/v2/weekly/summary', params=params)
                    assert summary.status_code == 200 and summary.json()['counts']['conflicts'] == 1
                    association = summary.json()['groups']['conflicts'][0]['publications'][0]
                    assert association['export_id'] == adopted.json()['export']['id']
                    assert association['source_import_id'] == original['id']
                with user_context(authorize_user(app.state.server_users, identity)):
                    assert not records.list('recognitions') and not records.list('v2_usage_insight')
        assert audit['external'] == 0 and not tuple(auth.iterdir())
    finally:
        audit['active'] = False
        listener.close()
        loop.close()
