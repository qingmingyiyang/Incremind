import os
import sys
import json
from pathlib import Path
from threading import Thread

import uvicorn

root = Path(sys.argv[1]).resolve(strict=True)
if not root.is_relative_to(Path(__file__).resolve().parents[2] / 'work'):
    raise ValueError('未完成资料验收必须使用本工作树 work 目录')
os.environ['CHRIPTMAS_APP_ROOT'] = str(root)

from tests.memory_app.v2.test_library_unfinished import build_app, prepare_ready, seed_original

app = build_app(root)
records = app.state.recognition_records
prepare_ready(records)
seed_original(records, identity='processing-original', turn_id='processing-turn', state='processing',
    instance=app.state.workbench_instance)
item = records.read('workspace_items', 'processing-original')
app.state.workspace_domains.items.processing_lease.claim(item.object_id, 'alpha', item.revision,
    'seed-run', None, {'title': '处理中原件'})


@app.get('/test/unfinished/observed')
def observed():
    turn = records.read('v2_turns', 'processing-turn')
    item = records.read('workspace_items', 'processing-original')
    memory = app.state.workbench_remember_observer(turn)
    return {'same_instance': turn.payload['instance'] == app.state.workbench_instance,
        'item_status': item.payload['status'], 'observed_state': memory['state'],
        'observed_error': memory['error']}


@app.get('/test/unfinished/identity')
def identity():
    return {'root': str(root), 'pid': os.getpid()}


@app.middleware('http')
async def record_retry(request, call_next):
    if request.url.path.endswith('/retry'):
        with (root / 'retries.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps({'path': request.url.path}) + '\n')
    return await call_next(request)


server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=int(sys.argv[2]), lifespan='off', log_level='error'))


def stop():
    sys.stdin.buffer.read()
    server.should_exit = True


Thread(target=stop, daemon=True).start()
server.run()
