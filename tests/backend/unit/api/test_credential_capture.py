from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from secrets import token_urlsafe
from shutil import copyfile
import sys
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


PATH = '/api/rebuild/security/credentials/capture'


@pytest.fixture(scope='module')
def desktop():
    repository = Path(__file__).resolve().parents[4]
    assigned = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    assert assigned.is_relative_to(repository / 'work')
    root = assigned / ('c-' + uuid4().hex[:6])
    root.mkdir()
    previous = dict(os.environ)
    session = token_urlsafe(32)
    audit = {'active': True, 'external': 0, 'processes': 0}

    def observe(event, arguments):
        if not audit['active']:
            return
        if event == 'socket.connect':
            address = arguments[1]
            if not isinstance(address, tuple) or address[0] not in {'127.0.0.1', '::1', 'localhost'}:
                audit['external'] += 1
                raise RuntimeError('credential_test_external_connection_refused')
        elif event == 'subprocess.Popen':
            audit['processes'] += 1
            raise RuntimeError('credential_test_process_refused')

    try:
        kept = {key: os.environ[key] for key in ('SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT') if key in os.environ}
        os.environ.clear()
        os.environ.update(kept)
        os.environ.update(CHRIPTMAS_APP_ROOT=str(root), CHRIPTMAS_DEPLOY='server',
            HOME=str(root / 'profile'), USERPROFILE=str(root / 'profile'),
            LOCALAPPDATA=str(root / 'local'), APPDATA=str(root / 'appdata'), PATH=str(root / 'bin'),
            TEMP=str(root / 'temp'), TMP=str(root / 'temp'),
            CODEX_HOME=str(root / 'codex'), CLAUDE_CONFIG_DIR=str(root / 'claude'),
            CHRIPTMAS_COMPANION_MODE='development', LITELLM_LOCAL_MODEL_COST_MAP='True',
            CHRIPTMAS_DESKTOP_SESSION_MODE='desktop_production', CHRIPTMAS_DESKTOP_SESSION_SECRET=session,
            CHRIPTMAS_DESKTOP_INSTANCE_ID='credential-fixture', CHRIPTMAS_DESKTOP_NONCE=token_urlsafe(32),
            CHRIPTMAS_DESKTOP_PROTOCOL_VERSION='desktop-loopback/1',
            CHRIPTMAS_DESKTOP_SESSION_EXPIRES_AT=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            CHRIPTMAS_DESKTOP_ALLOWED_ORIGIN='http://127.0.0.1:1234')
        (root / 'config').mkdir()
        (root / 'temp').mkdir()
        copyfile(repository / 'config/settings.toml.example', root / 'config/settings.toml')
        sys.addaudithook(observe)
        # server 形态先保证导入不会创建全局应用，再用真实桌面配置创建当前应用。
        from backend.api.app import create_app
        from backend.api.bootstrap import build_api_container
        os.environ['CHRIPTMAS_DEPLOY'] = 'desktop'
        container = build_api_container(root)
        app = create_app(container)
        client = TestClient(app, base_url='http://127.0.0.1:1234',
            headers={'X-Chriptmas-Desktop-Session': session})
        try:
            yield client, container
        finally:
            client.close()
        assert audit['external'] == 0 and audit['processes'] == 0
    finally:
        audit['active'] = False
        os.environ.clear()
        os.environ.update(previous)


def capture(client, kind, subject, value, command):
    return client.post(PATH, json={'credential_kind': kind, 'credential_subject': subject,
        'value': value, 'command_id': command})


def test_capture_writes_secret_finalizes_provider_and_never_echoes_value(desktop):
    client, container = desktop
    response = capture(client, 'provider_api_key', 'openai', 'sensitive-provider-value', 'cmd-credential-0001')
    assert response.status_code == 201
    assert response.json() == {'stored': True, 'secret_ref': 'provider:openai', 'generation': 1, 'authorization_revision': 1}
    assert 'sensitive-provider-value' not in response.text
    saved = container.secret_store.get_snapshot('provider:openai').value == 'sensitive-provider-value'
    assert saved
    providers = client.get('/api/providers').json()
    assert any(provider['provider_id'] == 'openai' and provider['has_api_key'] for provider in providers)


def test_capture_rejects_untrusted_expanded_and_replayed_requests(desktop):
    client, _ = desktop
    payload = {'credential_kind': 'xiaohongshu_cookie', 'credential_subject': 'account-1',
        'value': 'cookie-data', 'command_id': 'cmd-credential-0002'}
    assert client.post(PATH, json=payload, headers={'X-Chriptmas-Desktop-Session': 'wrong'}).status_code == 403
    assert client.post(PATH, json={**payload, 'extra': True}).status_code == 400
    assert client.post(PATH, json=payload).status_code == 201
    assert client.post(PATH, json=payload).status_code == 409


def test_capture_stores_tokenhub_asr_key_without_registering_an_llm_provider(desktop):
    client, container = desktop
    before = client.get('/api/providers').json()
    response = capture(client, 'tokenhub_asr_api_key', 'tokenhub-hy-asr', 'tokenhub-secret', 'cmd-tokenhub-asr-0001')
    assert response.status_code == 201
    assert response.json()['secret_ref'] == 'asr:tokenhub-hy-asr'
    assert response.json()['generation'] == response.json()['authorization_revision'] == 1
    assert 'tokenhub-secret' not in response.text
    saved = container.secret_store.get_snapshot('asr:tokenhub-hy-asr').value == 'tokenhub-secret'
    assert saved
    assert client.get('/api/providers').json() == before


def test_capture_stores_qwen_realtime_asr_key_in_dedicated_ref(desktop):
    client, container = desktop
    response = capture(client, 'qwen_realtime_asr_api_key', 'qwen-realtime', 'qwen-secret', 'cmd-qwen-realtime-0001')
    assert response.status_code == 201
    assert response.json()['secret_ref'] == 'asr:qwen-realtime'
    assert response.json()['generation'] == response.json()['authorization_revision'] == 1
    assert 'qwen-secret' not in response.text
    saved = container.secret_store.get_snapshot('asr:qwen-realtime').value == 'qwen-secret'
    assert saved


def test_legacy_provider_secret_endpoint_fails_closed_in_desktop_production(desktop):
    client, _ = desktop
    response = client.post('/api/providers/openai/secret', json={'api_key': 'not-stored'})
    assert response.status_code == 403
    assert response.json()['detail'] == 'provider_secret_desktop_ipc_required'


def test_capture_rejects_unknown_provider_before_leaving_a_secret(desktop):
    client, container = desktop
    response = capture(client, 'provider_api_key', 'unknown-provider', 'must-not-persist', 'cmd-credential-unknown-provider')
    assert response.status_code == 400
    assert container.secret_store.has_secret('provider:unknown-provider') is False


def test_active_other_provider_updates_its_reference_and_legacy_alias_once(desktop):
    client, container = desktop
    created = client.post('/api/providers', json={'provider_id': 'fixture-local', 'name': '隔离供应商',
        'base_url': 'http://127.0.0.1:9/v1', 'model': 'fixture-offline'})
    assert created.status_code == 201
    activated = client.post('/api/providers/fixture-local/activate')
    assert activated.status_code == 200 and activated.json()['is_active'] is True
    alias_before = container.secret_store.get_generation('provider:openai')
    for generation, value in enumerate(('alternate-provider-value', 'alternate-provider-rotated'), 1):
        response = capture(client, 'provider_api_key', 'fixture-local', value, 'cmd-other-provider-' + str(generation))
        assert response.status_code == 201
        assert response.json() == {'stored': True, 'secret_ref': 'provider:fixture-local',
            'generation': generation, 'authorization_revision': generation}
        assert value not in response.text
        own = container.secret_store.get_snapshot('provider:fixture-local').value == value
        alias = container.secret_store.get_snapshot('provider:openai').value == value
        assert own and alias
        assert container.secret_store.get_generation('provider:openai') == alias_before + generation
