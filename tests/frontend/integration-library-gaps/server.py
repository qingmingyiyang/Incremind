import os
from pathlib import Path
import sys
from datetime import datetime, timedelta, timezone
from threading import Thread


repository = Path(__file__).resolve().parents[3]
root = Path(sys.argv[1]).resolve(strict=True)
if not root.is_relative_to((repository / 'work').resolve()) or Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve() != root:
    raise ValueError('library_gap_samples_require_owned_work_root')
sys.path.insert(0, str(repository))
from tests.memory_app.v2.test_server_product_composition import environment

isolated = environment(root, root)
isolated.update(CHRIPTMAS_DEPLOY='desktop', LITELLM_LOCAL_MODEL_COST_MAP='True', HF_HUB_OFFLINE='1')
for name in ('HOME', 'USERPROFILE', 'LOCALAPPDATA'):
    Path(isolated[name]).mkdir(exist_ok=True)
for name in ('APPDATA', 'CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME',
             'XDG_CACHE_HOME', 'XDG_STATE_HOME', 'HF_HOME', 'HUGGINGFACE_HUB_CACHE',
             'TRANSFORMERS_CACHE', 'TORCH_HOME', 'TEMP', 'TMP'):
    directory = root / name.lower()
    directory.mkdir(exist_ok=True)
    isolated[name] = str(directory)
(root / 'bin').mkdir(exist_ok=True)
isolated['PATH'] = str(root / 'bin')
os.environ.clear()
os.environ.update(isolated)
sys.path.insert(0, str(repository / 'src'))


def isolate(event, arguments):
    if event == 'subprocess.Popen':
        raise RuntimeError('gap_acceptance_external_process_forbidden')
    if event == 'socket.connect':
        address = arguments[1]
        if not isinstance(address, tuple) or address[0] not in {'127.0.0.1', '::1'}:
            raise RuntimeError('gap_acceptance_external_connection_forbidden')


sys.addaudithook(isolate)
import uvicorn
from backend.memory_app.app import create_app
from backend.memory_app.v2.gaps import GAPS, DISMISSALS
from backend.memory_app.v2.privacy import set_private_project
from fastapi import Request


application = create_app(runtime_root=root)
records = application.state.recognition_records
question = '怎么核对预算来源？'
stamp = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
requests = []


def seed(include_gap=True, gap_project='alpha'):
    # 只构造既有普通历史分组的读取输入，不写冻结内核或新待补生成证明。
    with records.begin() as tx:
        for collection in (GAPS, DISMISSALS, 'v2_turns'):
            for row in tx.list(collection):
                if collection == 'v2_turns' and not row.object_id.startswith('historical-gap-'):
                    continue
                tx.delete(collection, row.object_id, expected_revision=row.revision)
        for project, name, scenes in [('alpha', '甲', ['阅读']), ('beta', '乙', [])]:
            current = tx.read('v2_projects', project)
            tx.put('v2_projects', project, {'name': name, 'scenes': scenes, 'private': True, 'builtin': None},
                expected_revision=current.revision if current else 0)
        turns = []
        for index in range(3):
            identity = f'historical-gap-{index}'
            row = tx.put('v2_turns', identity, {'id': identity, 'thread_id': 'historical-gap',
                'project_id': gap_project, 'intent': 'ask', 'user_text': question, 'created_at': stamp, 'by': 'user'},
                expected_revision=0)
            turns.append(row)
        if include_gap:
            tx.put(GAPS, gap_project, {'items': [{'id': 'gap-1', 'anchor': turns[0].object_id,
                'scene': '阅读', 'turn_ids': [row.object_id for row in turns], 'last_at': stamp,
                'unresolved': True, 'anchor_guard': {'revision': turns[0].revision, 'created_at': stamp, 'by': 'user'},
                'state_at': stamp, 'state_turn_id': turns[-1].object_id}], 'policy': '@1'}, expected_revision=0)
        tx.commit()
    for project in ('alpha', 'beta'):
        current = records.read('v2_private_scopes', project)
        if current is None:
            set_private_project(records, project, True, 0)
    requests.clear()


@application.middleware('http')
async def observe(request, call_next):
    if (request.url.path.startswith('/api/v2/library/gaps')
            or request.url.path == '/api/v2/workbench/turns'):
        body = await request.json() if request.method == 'POST' else None
        response = await call_next(request)
        requests.append({'path': request.url.path, 'method': request.method, 'body': body, 'status': response.status_code})
        return response
    return await call_next(request)


@application.post('/test/gaps/reset')
async def reset(request: Request):
    body = await request.json()
    if (set(body) not in ({'include_gap'}, {'include_gap', 'project'}) or type(body['include_gap']) is not bool
            or body.get('project', 'alpha') not in {'alpha', 'beta'}):
        raise ValueError('invalid_gap_sample_reset')
    seed(body['include_gap'], body.get('project', 'alpha'))
    return {'question': question, 'stamp': stamp}


@application.post('/test/gaps/remove-group')
def remove_group():
    with records.begin() as tx:
        row = tx.read(GAPS, 'alpha')
        if row is not None:
            tx.delete(GAPS, 'alpha', expected_revision=row.revision)
        tx.commit()
    return {'removed': True}


@application.get('/test/gaps/state')
def state():
    return {'requests': requests, 'dismissals': [dict(row.payload) for row in records.list(DISMISSALS)],
            'projects': [{'id': row.object_id, **dict(row.payload)} for row in records.list('v2_projects')]}


seed()
server = uvicorn.Server(uvicorn.Config(application, host='127.0.0.1', port=int(sys.argv[2]), log_level='warning'))


def shutdown_on_eof():
    sys.stdin.buffer.read()
    server.should_exit = True


Thread(target=shutdown_on_eof, daemon=True).start()
server.run()
