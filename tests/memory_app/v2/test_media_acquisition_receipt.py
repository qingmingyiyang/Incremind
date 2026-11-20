from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.memory_app.model_config import ModelConfiguration
from backend.memory_app.source_egress import recognition_service
from backend.memory_app.workspace import install_workspace_routes
from backend.memory_app.v2 import install_workbench_routes
from core.document_engine import SQLiteDocumentRepository
from core.storage_provider import SQLiteStructuredRecordStore


@pytest.fixture
def receipt_reader(tmp_path, monkeypatch):
    monkeypatch.setenv('CHRIPTMAS_APP_ROOT', str(tmp_path))
    records = SQLiteStructuredRecordStore(tmp_path / 'records.sqlite3')
    documents, service = SQLiteDocumentRepository(records), recognition_service(records)
    models = ModelConfiguration(records, tmp_path)
    app = FastAPI()
    app.state.recognition_records, app.state.recognition_documents = records, documents
    app.state.recognition_models, app.state.recognition_service = models, service
    app.state.recognition_runtime_root = tmp_path
    workspace = install_workspace_routes(app, runtime_root=tmp_path, records=records,
        documents=documents, models=models, service=service)
    install_workbench_routes(app, records=records,
        documents=documents, models=models, service=service, workspace=workspace)
    with TestClient(app) as client:
        yield client, records, workspace


def saved_receipt(reader, platform, method, *, body='已保存的视频正文', content_kind='video', spoofed=None):
    client, records, workspace = reader
    identity = uuid4().hex
    item = workspace.items.create('default', 'audio', '视频样例', body,
        platform=platform, acquisition_method=method, content_kind=content_kind)
    memory = {'item_id': item['id'], 'title': '视频样例', 'state': 'done', 'document_id': None,
        'progress': {'done': 2, 'total': 4}, 'insights': [], 'related': [], 'error': None}
    if spoofed:
        memory['acquisition_method'] = spoofed
    with records.begin() as tx:
        tx.put('v2_threads', 'thread-' + identity, {'project_id': 'default', 'title': '视频样例',
            'created_at': '2026-11-19T00:00:00+00:00', 'updated_at': '2026-11-19T00:00:00+00:00'}, expected_revision=0)
        tx.put('v2_turns', 'turn-' + identity, {'project_id': 'default', 'thread_id': 'thread-' + identity,
            'intent': 'remember', 'user_text': '', 'created_at': '2026-11-19T00:00:00+00:00',
            'updated_at': '2026-11-19T00:00:00+00:00', 'receipt': {'remember': memory}}, expected_revision=0)
        tx.commit()
    response = client.get('/api/v2/workbench/threads/thread-' + identity, params={'project_id': 'default'})
    assert response.status_code == 200, response.text
    return response.json()['turns'][0]['receipt']['remember']


@pytest.mark.parametrize(('platform', 'method'), [
    ('bilibili', 'official_subtitle'), ('bilibili', 'hy_asr'), ('bilibili', 'deepseek_asr'), ('bilibili', 'local_asr'),
    ('xiaohongshu', 'public_html_video_hy_asr'), ('xiaohongshu', 'public_html_video_deepseek_asr'),
    ('xiaohongshu', 'public_html_video_local_asr'),
])
def test_projects_the_saved_link_acquisition_method(receipt_reader, platform, method):
    receipt = saved_receipt(receipt_reader, platform, method)
    assert receipt['acquisition_method'] == method
    assert receipt['state'] == 'done' and receipt['document_id'] is None


@pytest.mark.parametrize(('platform', 'method', 'body', 'kind'), [
    ('bilibili', 'deepseek_asr', '', 'video'), ('bilibili', 'deepseek_asr', '  ', 'video'),
    ('bilibili', 'unknown-provider', '正文', 'video'), ('upload', 'deepseek_asr', '正文', 'video'),
    ('bilibili', 'public_html_video_deepseek_asr', '正文', 'video'),
    ('xiaohongshu', 'public_html_video_deepseek_asr', '正文', 'note'),
    (None, 'unknown-provider', '正文', 'video'),
])
def test_omits_unqualified_and_stale_receipt_methods(receipt_reader, platform, method, body, kind):
    receipt = saved_receipt(receipt_reader, platform, method, body=body, content_kind=kind, spoofed='deepseek_asr')
    assert 'acquisition_method' not in receipt
