import asyncio
import json
import os
from pathlib import Path
from shutil import copyfile
import sys

import uvicorn


root = Path(sys.argv[1]).resolve()
os.environ['CHRIPTMAS_APP_ROOT'] = str(root)
(root / 'config').mkdir()
copyfile(Path(__file__).resolve().parents[2] / 'config/settings.toml.example', root / 'config/settings.toml')

from backend.memory_app.app import create_app
from backend.recognition import WorkScope


app = create_app(runtime_root=root)
store = app.state.workspace_domains.query.source_store
for identity, title, body in [('alpha-source', 'Alpha original', 'alpha beta 搜索'),
                              ('other-source', 'Other original', 'different body')]:
    store.write('sources', identity, {'id': identity, 'project_id': 'alpha', 'title': title,
        'type': 'text', 'metadata': {'content_snapshot': body}}, expected_revision=0)
store.write('sources', 'inbox-original', {'id': 'inbox-original', 'project_id': 'inbox',
    'title': '收件箱原件', 'type': 'text', 'metadata': {'content_snapshot': '收件箱独有正文'}}, expected_revision=0)

review_scope = WorkScope('local-user', 'ui-review')
recognition = app.state.recognition_service
source = recognition.stage_experience(scope=review_scope, content='项目复盘要保留原始数据。')
recognition.propose(scope=review_scope, content='复盘保留原始数据', conditions=['项目已经结束'], source_experience_ids=[source])

budget_scope = WorkScope('local-user', 'ui-budget')
for identity, content, publish in [
    ('confirmed', '间隔重复，记得更牢。', True),
    ('pending', '复习前先自测一遍。', False),
]:
    source = recognition.stage_experience(scope=budget_scope, content=content)
    candidate = recognition.propose(scope=budget_scope, content=content, candidate_id=f'budget-{identity}',
                                    source_experience_ids=[source])
    if publish:
        recognition.publish(scope=budget_scope, candidate_id=candidate.id, expected_revision=candidate.revision,
                            reviewer='user')


@app.middleware('http')
async def record_request(request, call_next):
    # 记录真实请求路径，正文和凭据不进入测试日志。
    with (root / 'requests.jsonl').open('a', encoding='utf-8') as stream:
        stream.write(json.dumps({'path': request.url.path, 'query': dict(request.query_params)}) + '\n')
    if request.url.path.endswith('/sources') and request.query_params.get('q') == 'slow':
        await asyncio.sleep(0.5)
    return await call_next(request)


uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[2]), lifespan='off', log_level='error')
