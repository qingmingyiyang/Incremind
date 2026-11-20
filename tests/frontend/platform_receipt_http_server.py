import json
import os
from pathlib import Path
import sys


def main():
    repo = Path(__file__).resolve().parents[2]
    root = Path(sys.argv[1]).resolve(strict=True)
    if root.parent != (repo / 'work').resolve():
        raise ValueError('网站回执验收必须使用工作树的 work 子目录')
    os.environ['CHRIPTMAS_APP_ROOT'] = str(root)
    sys.path.insert(0, str(repo))
    from tests.memory_app.v2.test_server_product_composition import environment

    isolated = environment(root, root)
    isolated.update(PYTHONPATH=str(repo / 'src'), APPDATA=str(root / 'appdata'),
        CODEX_HOME=str(root / 'codex'), CLAUDE_CONFIG_DIR=str(root / 'claude'), LITELLM_LOCAL_MODEL_COST_MAP='True')
    os.environ.clear()
    os.environ.update(isolated)
    sys.path.insert(0, str(repo / 'src'))
    from cryptography.fernet import Fernet
    os.environ['CHRIPTMAS_SERVER_MASTER_KEY'] = Fernet.generate_key().decode('ascii')
    from backend.memory_app.app import create_server_app
    from backend.memory_app.v2.workbench_receipts import ITEM_STATES
    from backend.shared.deployment import DeploymentLayout
    import uvicorn

    def restrict_network(event, args):
        host = args[0] if event == 'socket.getaddrinfo' else args[1][0] if event == 'socket.connect' else None
        if host is not None and host not in {'localhost', '127.0.0.1', '::1'}:
            raise PermissionError('sample_external_network_disabled')
    sys.addaudithook(restrict_network)
    app = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=int(sys.argv[2]))
    registry = app.state.device_registry
    bootstrap = registry.exchange(registry.issue_pairing(user_id='local-user', actor='install')['code'], name='网站回执验收管理员')
    actor = registry.authenticate(bootstrap['key'])
    users = {name: app.state.server_users.create(actor, name=name, login_name=name,
        password='Platform-receipt-test-2026') for name in ('site-missing', 'site-saved')}
    saved_user = users['site-saved']['user_id']
    original_factory = app.state.server_user_pool.factory

    async def factory(user_root, user_id):
        child = await original_factory(user_root, user_id)
        items, records = child.state.workspace_domains.items, child.state.recognition_records
        cases = [
            ('bilibili', 'bilibili_metadata_unavailable', 'https://www.bilibili.com/video/BV1xx411c7mD'),
            ('xiaohongshu', 'xiaohongshu_page_unavailable', 'https://www.xiaohongshu.com/explore/abcdef0123456789abcdef01'),
            ('asr', 'bilibili_asr_unavailable', 'https://www.bilibili.com/video/BV1xx411c7mD'),
            ('invalid', 'unsupported_media_url', 'https://example.com/sample'),
        ]
        now = '2026-11-19T10:00:00+00:00'
        for name, error, url in cases:
            thread, turn = 'site-thread-' + name, 'site-turn-' + name
            item = items.create('inbox', 'link', '网站验收样本', '', url=url,
                platform='bilibili' if name in {'bilibili', 'asr'} else 'xiaohongshu', content_kind='video', media_request_url=url)
            items.update(item['id'], 'inbox', {'staged'}, status='failed', error=error)
            memory = dict(item_id=item['id'], title='网站验收样本', state='failed', document_id=None,
                progress={'done': 1, 'total': 4}, insights=[], related=[], error='processing_failed')
            with records.begin() as tx:
                tx.put('v2_threads', thread, dict(project_id='inbox', title='网站验收样本', created_at=now, updated_at=now), expected_revision=0)
                tx.put('v2_turns', turn, dict(project_id='inbox', thread_id=thread, item_id=item['id'],
                    intent='remember', user_text='', receipt={'remember': memory}, created_at=now, updated_at=now), expected_revision=0)
                tx.put(ITEM_STATES, turn, dict(project_id='inbox', thread_id=thread, turn_id=turn,
                    item_id=item['id'], state='failed', error='processing_failed', created_at=now, updated_at=now), expected_revision=0)
                tx.commit()
        if user_id == saved_user:
            child.state.platform_sessions.replace('bilibili', 'SESSDATA=synthetic-site-session', 0)
            child.state.platform_sessions.replace('xiaohongshu', 'web_session=synthetic-site-session', 0)

        @child.get('/api/v2/testing/site-cases')
        def evidence():
            return {'user_id': user_id, 'items': [items.public_row(row) for row in records.list('workspace_items')],
                'turns': [{'turn_id': row.object_id, 'item_id': row.payload['item_id'], 'thread_id': row.payload['thread_id']}
                          for row in records.list('v2_turns')]}

        @child.post('/api/v2/testing/platform-status-failure')
        def damaged_sample_state():
            reference = 'platform-status-regression'
            child.state.platform_sessions.secrets.set(reference, 'damaged-sample-json')
            with records.begin() as tx:
                row = tx.read('v2_platform_sessions', 'xiaohongshu')
                tx.put('v2_platform_sessions', 'xiaohongshu', {'secret_ref': reference, 'saved_at': None},
                    expected_revision=row.revision if row else 0)
                tx.commit()
            return {'sample_state': 'damaged'}

        @child.middleware('http')
        async def observe_retry(request, call_next):
            response = await call_next(request)
            if request.method == 'POST' and request.url.path.endswith('/retry') and '/workbench/turns/' in request.url.path:
                turn_id = request.url.path.split('/')[-2]
                row = records.read('v2_turns', turn_id)
                with (root / 'retry-evidence.jsonl').open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps({'user_id': user_id, 'turn_id': turn_id,
                        'item_id': row.payload['item_id'], 'status': response.status_code,
                        'original_count': len(records.list('workspace_items'))}) + '\n')
            return response
        return child

    app.state.server_user_pool.factory = factory
    uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[2]), access_log=False, log_level='warning', use_colors=False)


if __name__ == '__main__':
    main()
