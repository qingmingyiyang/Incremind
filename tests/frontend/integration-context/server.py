import asyncio
import os
from pathlib import Path
from shutil import copyfile
import sys
from threading import Thread


repository = Path(__file__).resolve().parents[3]
root = Path(sys.argv[1]).resolve(strict=True)
if not root.is_relative_to(repository / 'work') or Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve() != root:
    raise ValueError('上下文验收必须使用本工作树的隔离目录')
(root / 'config').mkdir()
copyfile(repository / 'config/settings.toml.example', root / 'config/settings.toml')

from backend.memory_app.app import create_app
import uvicorn


application = create_app(runtime_root=root)
records = application.state.recognition_records
requests = []
released = asyncio.Event()


def receipt(turn, project, identity):
    return {'answer': '样例历史回答', 'context': {'entries': [{
        'id': identity, 'layer': 'insight', 'title': '留出换货余地', 'tokens': 32,
        'supplemented': True, 'object_revision': 2}],
        'feedback': {'turn_id': turn, 'project_id': project}}}


# 自建历史会话只用于验证既有记录的显示与用户操作，不生成模型回答。
with records.begin() as transaction:
    for turn, project, identity in [('turn-ask', 'alpha', 'method-ask'),
                                    ('turn-do', 'alpha', 'method-do'),
                                    ('turn-reopen', 'alpha', 'method-reopen'),
                                    ('turn-late', 'alpha', 'method-late'),
                                    ('turn-next', 'beta', 'next-method')]:
        transaction.put('v2_turns', turn, {'project_id': project,
            'receipt': {'ask': receipt(turn, project, identity)}}, expected_revision=0)
    transaction.commit()


@application.middleware('http')
async def observe(request, call_next):
    if request.url.path.endswith('/context-feedback'):
        body = await request.json() if request.method == 'POST' else None
        requests.append({'path': request.url.path, 'method': request.method, 'body': body})
        if request.method == 'POST' and '/turn-late/' in request.url.path:
            # 暂停真实请求的调度，恢复后仍由未修改的生产处理函数写入。
            await released.wait()
    return await call_next(request)


@application.get('/test/state/{turn}')
def state(turn: str):
    row = records.read('v2_turns', turn)
    return {'receipt': row.payload['receipt']['ask'], 'requests': requests,
        'feedback': [dict(item.payload) for item in records.list('v2_context_feedback')]}


@application.post('/test/release')
async def release():
    released.set()
    return {'released': released.is_set()}


server = uvicorn.Server(uvicorn.Config(application, host='127.0.0.1', port=int(sys.argv[2]),
    access_log=False, log_level='warning', use_colors=False))


def stop():
    sys.stdin.buffer.read()
    server.should_exit = True


Thread(target=stop, daemon=True).start()
server.run()
