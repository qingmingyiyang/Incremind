import asyncio
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import sys
import threading
import time
from uuid import uuid4

from cryptography.fernet import Fernet
import uvicorn

from incremind_sync.cli import pair
from incremind_sync.http import Client
from incremind_sync.state import LocalState
from tests.memory_app.v2.test_server_product_composition import environment


@contextmanager
def published_server(tmp_path, monkeypatch, *, port=8141):
    repository = Path(__file__).resolve().parents[2]
    assigned = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    assert assigned.is_relative_to(repository / 'work')
    root = assigned / ('us-' + uuid4().hex[:6])
    for key in tuple(os.environ):
        if (key.startswith(('CHRIPTMAS_DESKTOP_', 'CHRIPTMAS_WORKER_', 'CHRIPTMAS_RUNTIME_'))
                or key.endswith(('_API_KEY', '_ACCESS_TOKEN'))):
            monkeypatch.delenv(key, raising=False)
    for key, value in environment(root, tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv('CHRIPTMAS_SERVER_MASTER_KEY', Fernet.generate_key().decode('ascii'))
    monkeypatch.setenv('LITELLM_LOCAL_MODEL_COST_MAP', 'True')
    monkeypatch.setenv('APPDATA', str(tmp_path / 'appdata'))
    binaries = tmp_path / 'bin'
    binaries.mkdir()
    monkeypatch.setenv('PATH', str(binaries))
    for key, name in [('CODEX_HOME', 'codex'), ('CLAUDE_CONFIG_DIR', 'claude')]:
        monkeypatch.setenv(key, str(tmp_path / name))
    from backend.memory_app.app import create_server_app
    from backend.shared.deployment import DeploymentLayout
    app = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=port)
    listener = socket.socket()
    listener.bind(('127.0.0.1', port))
    server = uvicorn.Server(uvicorn.Config(app, log_level='error', access_log=False, loop='asyncio'))
    thread = threading.Thread(target=lambda: asyncio.run(server.serve(sockets=[listener])), daemon=True)
    audit = {'active': True, 'external': 0}

    def observe(event, arguments):
        if audit['active'] and event == 'socket.connect':
            address = arguments[1]
            if isinstance(address, tuple) and address[0] not in {'127.0.0.1', '::1', 'localhost'}:
                audit['external'] += 1
                raise RuntimeError('同步验收仅允许本机连接')

    sys.addaudithook(observe)
    thread.start()
    try:
        until = time.monotonic() + 30
        while not server.started and thread.is_alive() and time.monotonic() < until:
            time.sleep(.05)
        assert server.started
        state = LocalState(tmp_path / 'state')
        issued = app.state.device_registry.issue_pairing(user_id='local-user', actor='install')
        pair(state, f'http://127.0.0.1:{port}', issued['code'])
        config = state.read('config.json')
        secret = state.secrets().get_snapshot(config['key_ref']).value
        client = Client(config['server'], secret)
        generation = client.request('/api/recognition/settings')['generation']
        client.request('/api/recognition/settings', {'purpose': 'generation', 'allow_remote': False,
            'expected_revision': generation['revision']}, method='PUT')
        from backend.memory_app.v2.external_agent_settings import replace_external_agent_settings
        from backend.recognition import WorkScope
        from backend.security.user_context import authorize_user, user_context
        child = app.state.server_user_pool._children['local-user'].application
        identity = app.state.device_registry.authenticate(secret)
        own = authorize_user(app.state.server_users, identity)
        with user_context(own):
            records, service = child.state.recognition_records, child.state.recognition_service
            replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=0)
            scope = WorkScope('local-user', 'alpha')
            source = service.stage_experience(scope=scope, content='同步使用测试的自建原件。')
            proposed = service.propose(scope=scope, content='交付前核对来源。', conditions=['交付之前'],
                source_experience_ids=[source])
        method = client.request('/api/v2/library/insights/' + proposed.id + '/confirm',
            {'project_id': 'alpha', 'expected_revision': proposed.revision})
        client.request('/api/v2/projects/alpha/skill-exports',
            {'sources': [{'id': method['id'], 'revision': method['revision']}], 'publish': True})
        yield state, client, records, own, method
        assert audit['external'] == 0
    finally:
        audit['active'] = False
        server.should_exit = True
        thread.join(30)
        listener.close()
        assert not thread.is_alive()
