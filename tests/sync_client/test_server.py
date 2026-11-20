import asyncio
import filecmp
import os
from pathlib import Path
import socket
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from uuid import uuid4

from cryptography.fernet import Fernet
import uvicorn

from incremind_sync.http import Client
from tests.memory_app.v2.test_server_product_composition import environment


def test_real_server_cli_pair_empty_sync_and_settings(tmp_path, monkeypatch):
    assigned = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    repository = Path(__file__).resolve().parents[2]
    assert assigned.is_relative_to(repository / 'work')
    root = assigned / ('sv-' + uuid4().hex[:6])
    for key in tuple(os.environ):
        if not key.startswith(('CHRIPTMAS_DESKTOP_', 'CHRIPTMAS_WORKER_', 'CHRIPTMAS_RUNTIME_')):
            continue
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

    application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=8136)
    issued = application.state.device_registry.issue_pairing(user_id='local-user', actor='install')
    listener = socket.socket()
    listener.bind(('127.0.0.1', 8136))
    server = uvicorn.Server(uvicorn.Config(application, log_level='error', access_log=False, loop='asyncio'))
    thread = threading.Thread(target=lambda: asyncio.run(server.serve(sockets=[listener])), daemon=True)
    audit = {'active': True, 'external_connections': 0}

    def observe(event, arguments):
        if audit['active'] and event == 'socket.connect':
            address = arguments[1]
            if isinstance(address, tuple) and address[0] not in {'127.0.0.1', '::1', 'localhost'}:
                audit['external_connections'] += 1
                raise RuntimeError('同步验收只允许本机连接')

    sys.addaudithook(observe)
    thread.start()
    try:
        until = time.monotonic() + 30
        while not server.started and thread.is_alive() and time.monotonic() < until:
            time.sleep(.05)
        assert server.started
        child_env = {**os.environ, 'PYTHONPATH': str(repository / 'apps/sync') + os.pathsep + str(repository / 'src')}

        def command(*args, expected=0):
            completed = subprocess.run([str(Path(os.environ['SYSTEMROOT']) / 'System32/cmd.exe'), '/d', '/c',
                str(repository / 'apps/sync/incremind-sync.cmd'), *args],
                env=child_env, cwd=repository, capture_output=True, timeout=90)
            assert completed.returncode == expected
            return completed.stdout

        command('pair', '--server', 'http://127.0.0.1:8136', '--code', issued['code'])
        from incremind_sync.state import LocalState
        state = LocalState.from_environment()
        config = state.read('config.json')
        key = state.secrets().get_snapshot(config['key_ref']).value
        client = Client(config['server'], key)
        generation = client.request('/api/recognition/settings')['generation']
        client.request('/api/recognition/settings', {'purpose': 'generation', 'allow_remote': False,
            'expected_revision': generation['revision']}, method='PUT')
        seen = client.request('/api/v2/settings')['skill_sync']['devices']
        assert len(seen) == 1 and seen[0]['last_sync_at'] is None
        child = application.state.server_user_pool._children['local-user'].application
        old_identity = application.state.device_registry.authenticate(key)
        retry_code = application.state.device_registry.issue_pairing(
            user_id='local-user', actor=old_identity.device_id)['code']
        locked = sqlite3.connect(child.state.recognition_records.database_path, isolation_level=None)
        try:
            locked.execute('BEGIN EXCLUSIVE')
            pending = command('pair', '--server', config['server'], '--code', retry_code, expected=1)
            assert b'"registration": "pending"' in pending
        finally:
            locked.rollback()
            locked.close()
        config = state.read('config.json')
        key = state.secrets().get_snapshot(config['key_ref']).value
        assert config['device_id'] != old_identity.device_id
        old_device = next(device for device in application.state.device_registry.list_devices('local-user')
            if device['device_id'] == old_identity.device_id)
        application.state.device_registry.revoke('local-user', old_identity.device_id,
            expected_revision=old_device['revision'])
        client = Client(config['server'], key)
        output = command('run')
        devices = client.request('/api/v2/settings')['skill_sync']['devices']
        assert len(devices) == 1 and devices[0]['result'] == 'synced' and devices[0]['last_sync_at']
        assert state.read('last-run.json')['result'] == 'completed'
        assert b'completed' in command('status')
        from backend.memory_app.v2.external_agent_settings import replace_external_agent_settings, external_agent_settings
        from backend.recognition import WorkScope
        from backend.security.user_context import authorize_user, user_context
        child = application.state.server_user_pool._children['local-user'].application
        identity = application.state.device_registry.authenticate(key)
        own = authorize_user(application.state.server_users, identity)
        with user_context(own):
            records, service = child.state.recognition_records, child.state.recognition_service
            replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=0)
            scope = WorkScope('local-user', 'alpha')
            evidence = service.stage_experience(scope=scope, content='这是一份自建的同步测试原件。')
            proposed = service.propose(scope=scope, content='交付之前核对来源。', conditions=['交付之前'],
                source_experience_ids=[evidence])
        method = client.request('/api/v2/library/insights/' + proposed.id + '/confirm',
            {'project_id': 'alpha', 'expected_revision': proposed.revision})
        path = '/api/v2/projects/alpha/skill-exports'
        exported = client.request(path, {'sources': [{'id': method['id'], 'revision': method['revision']}], 'publish': True})
        items = client.request('/api/v2/skill-sync/manifest')['items']
        assert len(items) == 2
        for target, directory in config['roots'].items():
            manual = Path(directory) / 'handwritten'
            manual.mkdir()
            (manual / 'SKILL.md').write_bytes(b'Manual sample, immutable.\r\n')
            shutil.copytree(manual, tmp_path / ('reference-' + target))
        conflict = Path(config['roots']['codex']) / items[0]['name']
        conflict.mkdir()
        (conflict / 'SKILL.md').write_bytes(b'Unmanaged conflict sample.\r\n')
        command('run')
        assert (conflict / 'SKILL.md').read_bytes() == b'Unmanaged conflict sample.\r\n'
        assert client.request('/api/v2/settings')['skill_sync']['devices'][0]['result'] == 'conflict'
        conflict.rename(tmp_path / 'conflict-preserved')
        command('run')
        for item in items:
            directory = Path(config['roots'][item['target']]) / item['name']
            assert (directory / 'SKILL.md').read_bytes() == item['content'].encode('utf-8')
        method = client.request('/api/v2/library/insights/' + method['id'],
            {'project_id': 'alpha', 'expected_revision': method['revision'],
                'text': '交付之前核对来源和交付条件。', 'conditions': ['交付之前']}, method='PATCH')
        exported = client.request(path + '/' + exported['id'] + '/publication',
            {'expected_revision': exported['revision']}, method='PUT')
        command('run')
        updated = client.request('/api/v2/skill-sync/manifest')['items']
        assert all(item['revision'] > 1 for item in updated)
        for item in updated:
            assert (Path(config['roots'][item['target']]) / item['name'] / 'SKILL.md').read_bytes() == item['content'].encode('utf-8')
        offline = socket.socket()
        offline.bind(('127.0.0.1', 8137))
        try:
            state.write('config.json', {**config, 'server': 'http://127.0.0.1:8137'})
            failed = subprocess.run([str(repository / '.venv/Scripts/python.exe'), '-m', 'incremind_sync', 'run'],
                env=child_env, cwd=repository, capture_output=True, timeout=60)
            assert failed.returncode == 1
            assert state.read('last-run.json')['code'] == 'sync_connection_failed'
            for item in updated:
                assert (Path(config['roots'][item['target']]) / item['name'] / 'SKILL.md').read_bytes() == item['content'].encode('utf-8')
        finally:
            state.write('config.json', config)
            offline.close()
        with user_context(own):
            settings = external_agent_settings(records)
            replace_external_agent_settings(records, {**{key: settings[key] for key in
                ('allow_remote', 'include_profile', 'daily_limit')}, 'clients': {'codex': False, 'claude': True}},
                expected_revision=settings['revision'])
        command('run')
        assert not conflict.exists()
        assert (Path(config['roots']['claude']) / items[0]['name']).is_dir()
        from backend.memory_app.v2.privacy import set_private_project
        with user_context(own):
            set_private_project(records, 'alpha', True, 0)
        command('run')
        assert not (Path(config['roots']['claude']) / items[0]['name']).exists()
        with user_context(own):
            set_private_project(records, 'alpha', False, 1)
        command('run')
        assert (Path(config['roots']['claude']) / items[0]['name']).is_dir()
        client.request(path + '/' + exported['id'] + '/publication',
            {'expected_revision': exported['revision']}, method='DELETE')
        command('run')
        assert not (Path(config['roots']['claude']) / items[0]['name']).exists()
        other_user = client.request('/api/v2/server/users', {'name': '同步隔离样例账号'})['user_id']
        other_code = application.state.device_registry.issue_pairing(user_id=other_user, actor=identity.device_id)['code']
        other_pair = Client(config['server']).request('/api/v2/devices/exchange',
            {'code': other_code, 'name': '同步隔离样例设备'})
        other = Client(config['server'], other_pair['key'])
        assert other.request('/api/v2/skill-sync/manifest')['items'] == []
        assert other.request('/api/v2/skill-sync/reports', {'items': []}) == {'accepted': 0,
            'uses_received': 0, 'uses_recorded': 0, 'uses_duplicates': 0, 'uses_unknown': 0}
        other_devices = other.request('/api/v2/settings')['skill_sync']['devices']
        own_devices = client.request('/api/v2/settings')['skill_sync']['devices']
        assert len(other_devices) == len(own_devices) == 1
        assert other_devices[0]['device_id'] != own_devices[0]['device_id']
        for target, directory in config['roots'].items():
            assert filecmp.cmp(Path(directory) / 'handwritten/SKILL.md',
                tmp_path / ('reference-' + target) / 'SKILL.md', shallow=False)
        assert not any(key.encode() in path.read_bytes() for path in state.root.iterdir() if path.is_file())
        assert not (key.encode() in output or issued['code'].encode() in output)
        assert audit['external_connections'] == 0
    finally:
        audit['active'] = False
        server.should_exit = True
        thread.join(30)
        listener.close()
        assert not thread.is_alive()
