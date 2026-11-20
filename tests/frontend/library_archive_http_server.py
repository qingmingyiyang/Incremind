import asyncio
import json
import os
from pathlib import Path
from shutil import copyfile
import socket
import sys


repo = Path(__file__).resolve().parents[2]
root = Path(sys.argv[1]).resolve(strict=True)
if root.parent != (repo / 'work').resolve() or not root.name.startswith('library-api-'):
    raise ValueError('library_api_test_root_invalid')
os.environ['CHRIPTMAS_APP_ROOT'] = str(root)
(root / 'config').mkdir()
copyfile(repo / 'config/settings.toml.example', root / 'config/settings.toml')

from backend.memory_app.app import create_app
from backend.api.routes.product import repositories
from core.document_engine import DocumentDraft
import uvicorn


app = create_app(runtime_root=root)
source_store = app.state.workspace_domains.query.source_store
source_store.write('sources', 'library-api-original', {'id': 'library-api-original',
    'project_id': 'library-api-project', 'title': '资料库隔离原件', 'type': 'text',
    'metadata': {'content_snapshot': '真实资料库交付和归档验证。'}}, expected_revision=0)
store, settings = repositories._object_store(root)
documents = repositories._document_repository(root, store, settings)
created = {}
for name in ('archive', 'delivery'):
    document = documents.create(DocumentDraft(title=f'资料库隔离整理稿 {name}', document_type='note',
        markdown='# 隔离整理稿\n\n真实资料库交付和归档验证。\n',
        source_refs=({'source_id': 'library-api-original',
            'locator': 'crp://default/sources/library-api-original'},), project_id='library-api-project'))
    created[name] = document['id']
listener = socket.socket()
listener.bind(('127.0.0.1', 0))
listener.listen(128)
listener.setblocking(False)
port = listener.getsockname()[1]
server = uvicorn.Server(uvicorn.Config(app, lifespan='off', log_level='error', access_log=False))


async def main():
    running = asyncio.create_task(server.serve(sockets=[listener]))
    while not server.started:
        if running.done():
            await running
            raise RuntimeError('library_api_server_stopped_before_ready')
        await asyncio.sleep(.05)
    print('LIBRARY_READY=' + json.dumps({'base': f'http://127.0.0.1:{port}',
        'documents': created}), flush=True)
    await asyncio.to_thread(sys.stdin.buffer.read)
    server.should_exit = True
    await running


asyncio.run(main())
