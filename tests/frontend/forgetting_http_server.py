import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from shutil import copyfile
import socket
import sys


repo = Path(__file__).resolve().parents[2]
root = Path(sys.argv[1]).resolve(strict=True)
if root.parent != (repo / 'work').resolve() or not root.name.startswith('forget-ui-'):
    raise ValueError('forget_ui_root_invalid')
sys.path.insert(0, str(repo))
from tests.memory_app.v2.test_server_product_composition import environment
isolated = environment(root, root)
isolated.update(CHRIPTMAS_DEPLOY='desktop', APPDATA=str(root / 'appdata'),
    CODEX_HOME=str(root / 'codex'), CLAUDE_CONFIG_DIR=str(root / 'claude'),
    LITELLM_LOCAL_MODEL_COST_MAP='True', PATH=str(root / 'bin'))
(root / 'bin').mkdir()
os.environ.clear()
os.environ.update(isolated)
(root / 'config').mkdir()
copyfile(repo / 'config/settings.toml.example', root / 'config/settings.toml')
loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)


def observe(event, arguments):
    if event == 'socket.connect':
        address = arguments[1]
        if not isinstance(address, tuple) or address[0] not in {'127.0.0.1', '::1', 'localhost'}:
            raise RuntimeError('forget_ui_external_connection_refused')
    if event == 'subprocess.Popen':
        raise RuntimeError('forget_ui_subprocess_refused')


sys.addaudithook(observe)
import httpx
import uvicorn
from backend.memory_app.app import create_app
from backend.memory_app.document_recognition import ensure_document_experience
from backend.memory_app.v2.auto_forget import AutoForget
from backend.memory_app.v2.privacy import set_private_project
from backend.recognition import WorkScope

app = create_app(runtime_root=root)
domains = app.state.workspace_domains
records = app.state.recognition_records
documents = app.state.recognition_documents
service = app.state.recognition_service
for project in ('forget-ui', 'draft-ui'):
    set_private_project(records, project, True, 0)


def source_document(project, title):
    item = domains.items.create(project, 'text', title, title + '的自建历史来源资料。')
    ready = domains.items.update(item['id'], project, {'staged'}, status='ready',
        draft={'title': title, 'summary': item['source_text'], 'facts': [], 'todos': []})
    saved = domains.confirmations.confirm(item['id'], project, ready['revision'],
        lambda draft: '# ' + draft['title'] + '\n\n' + draft['summary'])
    return saved['document_id']


async def seed():
    transport = httpx.ASGITransport(app=app, client=('127.0.0.1', 40321))
    ids = {}
    now = datetime.now(timezone.utc)
    async with httpx.AsyncClient(transport=transport, base_url='http://127.0.0.1', trust_env=False) as client:
        for name, title in [('auto', '自动认识'), ('manual', '手动认识'), ('legacy', '历史认识'), ('cooled', '淡忘认识')]:
            document_id = source_document('forget-ui', title)
            experience, _ = ensure_document_experience(documents, service, 'forget-ui', document_id)
            candidate = service.propose(scope=WorkScope('local-user', 'forget-ui'), content=title,
                source_experience_ids=[experience])
            response = await client.post(f'/api/v2/library/insights/{candidate.id}/confirm',
                json={'project_id': 'forget-ui', 'expected_revision': candidate.revision})
            if response.status_code != 200:
                raise RuntimeError('forget_ui_confirm_failed:' + response.text)
            ids[name] = response.json()['id']
        # 自建历史输入使用过去的日期，生产策略始终读取真实当前 UTC。
        with records.begin() as tx:
            for name, days in [('auto', 400), ('cooled', 140)]:
                at = (now - timedelta(days=days)).isoformat()
                row = tx.read('recognitions', ids[name])
                tx.put('recognitions', row.object_id, {**row.payload, 'created_at': at}, expected_revision=row.revision)
                usage = tx.read('v2_usage_insight', ids[name])
                tx.put(usage.collection, usage.object_id, {**usage.payload, 'updated_at': at}, expected_revision=usage.revision)
            tx.commit()
        originals = {name: records.read('recognitions', identity) for name, identity in ids.items()}
        for name in ('manual', 'legacy'):
            response = await client.post(f'/api/v2/library/insights/{ids[name]}/forget',
                json={'project_id': 'forget-ui', 'forgotten': True})
            if response.status_code != 200:
                raise RuntimeError('forget_ui_manual_forget_failed:' + response.text)
        with records.begin() as tx:
            legacy = tx.read('recognition_recall_preferences', ids['legacy'])
            # 历史版本没有 by 字段；保留其余真实手动遗忘记录作为迁移输入。
            tx.put(legacy.collection, legacy.object_id,
                {key: value for key, value in legacy.payload.items() if key != 'by'}, expected_revision=legacy.revision)
            tx.commit()
        AutoForget(records).run()
        assert all(records.read('recognitions', ids[name]) == row for name, row in originals.items())
        document_id = source_document('draft-ui', '整理稿正文')
        document = documents.read(document_id)
        response = await client.post(f'/api/rebuild/documents/{document_id}/archive',
            json={'project_id': 'draft-ui', 'expected_revision': document['revision']})
        if response.status_code != 200:
            raise RuntimeError('forget_ui_archive_failed:' + response.text)
    return {'ids': ids, 'draft_id': document_id, 'observed_at': datetime.now(timezone.utc).isoformat(),
        'preferences': {name: dict(records.read('recognition_recall_preferences', identity).payload)
                        for name, identity in ids.items()},
        'recognition_bodies_unchanged': True, 'archived_document': documents.read(document_id)['status']}


async def main():
    samples = await seed()
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(128)
    listener.setblocking(False)
    origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
    server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
    task = asyncio.create_task(server.serve(sockets=[listener]))
    while not server.started:
        if task.done():
            await task
            raise RuntimeError('forget_ui_server_exited')
        await asyncio.sleep(.05)
    print('READY:' + json.dumps({'origin': origin, 'root': str(root), 'samples': samples}), flush=True)
    await asyncio.to_thread(sys.stdin.buffer.read)
    server.should_exit = True
    await task


loop.run_until_complete(main())
loop.close()
