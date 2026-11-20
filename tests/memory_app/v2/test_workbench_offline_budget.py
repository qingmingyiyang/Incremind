import asyncio
import os
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

from fastapi.testclient import TestClient


def test_desktop_ask_with_local_material_and_unconfigured_generation(monkeypatch):
    repository = Path(__file__).resolve().parents[3]
    root = (repository / 'work' / 'qa' / 'q65-offline-cases' / uuid4().hex).resolve()
    (root / 'config').mkdir(parents=True)
    copyfile(repository / 'config' / 'settings.toml.example', root / 'config' / 'settings.toml')
    monkeypatch.setenv('CHRIPTMAS_APP_ROOT', str(root))
    monkeypatch.setenv('LITELLM_LOCAL_MODEL_COST_MAP', 'True')
    monkeypatch.setenv('CHRIPTMAS_DEPLOY', 'desktop')
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    assert Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve() == root
    from backend.memory_app.app import create_app
    from backend.memory_app.runtime_restore_host import RuntimeRestoreHost

    app = RuntimeRestoreHost(root=root, factory=lambda: create_app(runtime_root=root))
    with TestClient(app, raise_server_exceptions=False) as client:
        settings = client.get('/api/v2/settings')
        assert settings.status_code == 200, settings.text
        generation = settings.json()['model']['generation']
        assert generation['configured'] is False and generation['has_api_key'] is False
        named = client.put('/api/v2/settings/model', json={
            'purpose': 'generation', 'model': 'deepseek-flash',
            'base_url': 'https://api.deepseek.com', 'allow_remote': False,
            'expected_revision': generation['revision'],
        })
        assert named.status_code == 200, named.text
        assert named.json()['model'] == 'deepseek-flash' and named.json()['configured'] is False
        project = client.post('/api/v2/projects', json={'name': f'离线问答 {uuid4().hex}'})
        assert project.status_code == 200, project.text
        project_id = project.json()['id']
        saved = client.post('/api/v2/workbench/turns', json={
            'project_id': project_id, 'text': '记住：柏木展厅的东门每周二上午九点开放。',
        }, headers={'Idempotency-Key': uuid4().hex})
        assert saved.status_code == 200, saved.text
        async def drain_remember():
            await asyncio.gather(*tuple(app.state.workbench_tasks))
        client.portal.call(drain_remember)
        thread_id = saved.json()['thread_id']
        listed = client.get('/api/v2/workbench/threads', params={'project_id': project_id})
        assert listed.status_code == 200, listed.text
        assert any(row['id'] == thread_id for row in listed.json()['items'])
        history = client.get(f'/api/v2/workbench/threads/{thread_id}', params={'project_id': project_id})
        assert history.status_code == 200, history.text
        assert history.json()['id'] == thread_id
        remembered = next(row for row in history.json()['turns'] if row['id'] == saved.json()['turn']['id'])
        assert remembered['intent'] == 'remember'
        assert remembered['receipt']['remember']['item_id'] == saved.json()['turn']['receipt']['remember']['item_id']
        excluded = client.get(f'/api/v2/workbench/threads/{thread_id}', params={'project_id': 'default'})
        assert excluded.status_code == 404 and excluded.json() == {'detail': 'workbench_not_found'}
        sources = client.get('/api/v2/library/sources', params={'project_id': project_id})
        assert sources.status_code == 200 and sources.json()['items'], sources.text
        asked = client.post('/api/v2/workbench/turns', json={
            'project_id': project_id, 'text': '柏木展厅的东门什么时候开放？',
        }, headers={'Idempotency-Key': uuid4().hex})
        assert asked.status_code == 409, asked.text
        assert asked.json() == {'detail': 'model_not_configured'}
