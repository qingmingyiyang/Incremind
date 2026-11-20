import os
import asyncio
from pathlib import Path
from shutil import copyfile
import sys

import uvicorn
from fastapi import FastAPI


root = Path(sys.argv[1]).resolve(strict=True)
repo = Path(__file__).resolve().parents[2]
if root.parent != (repo / 'work').resolve():
    raise ValueError('首次使用验收必须使用独立的 work 子目录')
os.environ['CHRIPTMAS_APP_ROOT'] = str(root)
(root / 'config').mkdir()
copyfile(repo / 'config/settings.toml.example', root / 'config/settings.toml')

from backend.memory_app.model_config import ModelConfiguration
from backend.memory_app.source_egress import recognition_service
from backend.memory_app.workspace import install_workspace_routes
from backend.memory_app.v2.library import install_library_routes
from backend.memory_app.v2 import install_settings_routes
from backend.memory_app.v2 import install_workbench_routes
from backend.memory_app.v2.projects import install_project_routes
from backend.memory_app.v2.skill_export_routes import install_skill_export_routes
from backend.recognition import WorkScope
from core.document_engine import DocumentDraft, SQLiteDocumentRepository
from core.storage_provider import SQLiteStructuredRecordStore


app = FastAPI()
records = SQLiteStructuredRecordStore(root / 'records.sqlite3')
documents = SQLiteDocumentRepository(records)
models = ModelConfiguration(records, root)
service = recognition_service(records)
app.state.recognition_records = records
app.state.recognition_runtime_root = root
app.state.recognition_documents = documents
app.state.recognition_models = models
app.state.recognition_service = service
workspace = install_workspace_routes(app, runtime_root=root, records=records, models=models, documents=documents, service=service)
install_project_routes(app, records=records)
install_workbench_routes(app, records=records, models=models, documents=documents, service=service, workspace=workspace)
install_library_routes(app, records=records, service=service, documents=documents, workspace=workspace, models=models)
install_skill_export_routes(app, records=records, service=service, models=models)
if len(sys.argv) > 3 and sys.argv[3] == 'media':
    from types import SimpleNamespace
    from backend.api.routes.cloud_asr_settings import router as asr_router
    from backend.memory_app.v2.provider_connections import install_provider_connection_routes
    from backend.memory_app.v2.workbench_receipts import ITEM_STATES
    from backend.memory_app.v2.privacy import set_private_project
    from backend.providers import ProviderRegistry

    app.include_router(asr_router)
    app.state.container = SimpleNamespace(root_dir=root, secret_store=models.secrets)
    registry = ProviderRegistry(root, connection_owner=models)
    models.bind_provider_connections(registry)
    install_provider_connection_routes(app, registry=registry, models=models)

    @app.middleware('http')
    async def observe_recovery(request, call_next):
        if request.method != 'GET' and request.url.path.startswith(('/api/rebuild/settings/', '/api/v2/settings/', '/api/v2/workbench/')):
            with (root / 'recovery-requests.log').open('a', encoding='utf-8') as stream:
                stream.write(request.method + ' ' + request.url.path + '\n')
        return await call_next(request)

    @app.post('/test/media/{project}/{kind}')
    def media_failure(project: str, kind: str, private: bool = False, failure: str | None = None):
        linked = kind in {'bilibili', 'xiaohongshu'}
        item = workspace.items.create(project, 'url' if linked else 'audio' if kind == 'asr' else 'file', '公开样本', '')
        item_id = item['id']
        thread_id, turn_id = 'media-thread-' + project, 'media-turn-' + project
        error = kind + '_asr_unavailable' if linked else 'asr_unavailable' if kind == 'asr' else 'vision_remote_disabled'
        if failure is not None:
            if failure not in {'media_asr_credentials_rejected', 'media_asr_access_denied',
                    'bilibili_video_transcription_failed', 'xiaohongshu_video_unavailable'}:
                raise ValueError('无效的媒体错误样例')
            error = failure
        workspace.items.update(item_id, project, {'staged'}, status='failed', error=error)
        if private:
            set_private_project(records, project, True, 0)
        receipt = {'item_id': item_id, 'title': '公开样本', 'state': 'failed', 'document_id': None,
            'progress': {'done': 1, 'total': 4}, 'insights': [], 'related': [], 'error': 'processing_failed'}
        with records.begin() as tx:
            tx.put('v2_threads', thread_id, {'project_id': project, 'title': '公开样本',
                'created_at': now, 'updated_at': now}, expected_revision=0)
            tx.put('v2_turns', turn_id, {'project_id': project, 'thread_id': thread_id, 'item_id': item_id,
                'intent': 'remember', 'user_text': '', 'created_at': now, 'updated_at': now,
                'receipt': {'remember': receipt}}, expected_revision=0)
            tx.put(ITEM_STATES, turn_id, {'project_id': project, 'item_id': item_id, 'turn_id': turn_id,
                'thread_id': thread_id, 'state': 'failed', 'error': 'processing_failed',
                'created_at': now, 'updated_at': now}, expected_revision=0)
            tx.commit()
        return {'thread_id': thread_id, 'turn_id': turn_id, 'item_id': item_id}

    @app.post('/test/acquired/{method}')
    def acquired_media(method: str):
        if method not in {'official_subtitle', 'hy_asr', 'deepseek_asr', 'local_asr'}:
            raise ValueError('无效的视频读取样例')
        item = workspace.items.create('acquired', 'audio', '已读视频', '已保存的视频正文',
            platform='bilibili', content_kind='video', acquisition_method=method)
        thread_id, turn_id = 'acquired-thread-' + method, 'acquired-turn-' + method
        receipt = {'item_id': item['id'], 'title': '已读视频', 'state': 'done', 'document_id': None,
            'progress': {'done': 2, 'total': 4}, 'insights': [], 'related': [], 'error': None}
        with records.begin() as tx:
            tx.put('v2_threads', thread_id, {'project_id': 'acquired', 'title': '已读视频',
                'created_at': now, 'updated_at': now}, expected_revision=0)
            tx.put('v2_turns', turn_id, {'project_id': 'acquired', 'thread_id': thread_id,
                'intent': 'remember', 'user_text': '', 'created_at': now, 'updated_at': now,
                'receipt': {'remember': receipt}}, expected_revision=0)
            tx.commit()
        return {'thread_id': thread_id, 'turn_id': turn_id, 'item_id': item['id']}

install_settings_routes(app, runtime_root=root, records=records, models=models, documents=documents, workspace=workspace)
scope = WorkScope('local-user', 'review')
now = '2026-11-14T00:00:00+00:00'


@app.get('/test/ready')
def ready():
    return {'ready': True}


@app.post('/test/first-review')
async def first_review():
    # 用真实资料库投影生成已保存回执中的认识，后续编辑和确认走正式端点。
    from backend.memory_app.v2.library import insight_view
    quote, item_id = '复盘时保留原始数据。', 'review-original'
    document = documents.create(DocumentDraft('复盘', 'note', '# 复盘\n\n## 关键事实\n\n- ' + quote + '\n',
        ({'source_id': item_id, 'locator': 'workspace://' + item_id},), scope.project_id))
    document_id = document['id']
    with records.begin() as tx:
        tx.put('v2_projects', 'review', {'name': '复盘', 'scenes': [], 'created_at': now, 'updated_at': now}, expected_revision=0)
        tx.put('workspace_items', item_id, {'id': item_id, 'project_id': 'review', 'input_kind': 'text',
            'title': '复盘', 'source_text': quote, 'status': 'confirmed', 'document_id': document_id,
            'draft': {'facts': [{'text': quote, 'evidence': {'start': 0, 'end': len(quote), 'quote': quote}}]},
            'created_at': now, 'updated_at': now}, expected_revision=0)
        tx.commit()
    source = service.stage_experience(scope=scope, content=quote, provenance={'kind': 'user_statement', 'actor': 'local-user',
        'source_refs': [{'type': 'document', 'id': document_id, 'revision': document['revision']}]})
    candidate = service.propose(scope=scope, content='复盘保留原始数据', conditions=['项目已经结束'], source_experience_ids=[source])
    insight = insight_view(records, scope, candidate.id, service=service)
    memory = {'item_id': item_id, 'title': '复盘', 'state': 'done', 'document_id': document_id,
              'progress': {'done': 4, 'total': 4}, 'verified': False, 'insights': [insight], 'related': [], 'error': None}
    with records.begin() as tx:
        tx.put('v2_threads', 'review-thread', {'project_id': 'review', 'title': '复盘',
            'created_at': now, 'updated_at': now}, expected_revision=0)
        tx.put('v2_turns', 'review-turn', {'project_id': 'review', 'thread_id': 'review-thread',
            'intent': 'remember', 'user_text': '复盘时保留原始数据。', 'created_at': now, 'updated_at': now,
            'receipt': {'remember': memory}}, expected_revision=0)
        tx.commit()
    return {'thread_id': 'review-thread', 'id': insight['id']}


@app.get('/test/first-review/{candidate_id}')
def review_publication(candidate_id: str):
    candidate = records.read('recognition_candidates', candidate_id)
    recognition_id = candidate.payload.get('recognition_id')
    published = records.read('recognitions', recognition_id) if recognition_id else None
    return {'candidate_state': candidate.payload['state'], 'recognition': None if published is None else {
        'state': published.payload['state'], 'text': published.payload['content'], 'by': published.payload['published_by'],
    }}


lifespan = 'on' if sys.argv[3:] == ['first-use'] else 'off'
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=int(sys.argv[2]), lifespan=lifespan, log_level='warning'))


async def main():
    async def close_with_parent():
        await asyncio.to_thread(sys.stdin.buffer.read)
        server.should_exit = True

    watcher = asyncio.create_task(close_with_parent())
    try:
        await server.serve()
    finally:
        watcher.cancel()


asyncio.run(main())
