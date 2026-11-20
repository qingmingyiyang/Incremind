from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from incremind_sync.errors import SyncError
from incremind_sync.files import synchronize
from incremind_sync.http import Client
from incremind_sync.protocol import parse_manifest
from incremind_sync.state import LocalState


def test_http_manifest_can_be_read_with_the_standard_library():
    package = Path(__file__).resolve().parents[2] / 'apps' / 'sync'
    program = (
        'from io import BytesIO\n'
        'from incremind_sync.manifest import read_manifest\n'
        'assert read_manifest(BytesIO(b\'{"items":[],"usage_enabled":false,"adoptions":[]}\'))["items"] == []'
    )
    subprocess.run([sys.executable, '-E', '-S', '-B', '-c', program], cwd=package, check=True)


class ResourceHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format, *args):
        pass

    def copyfile(self, source, output):
        try:
            super().copyfile(source, output)
        except (BrokenPipeError, ConnectionResetError):
            pass


@contextmanager
def http_resources(root):
    root.mkdir()
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(ResourceHandler, directory=str(root)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield Client('http://127.0.0.1:' + str(server.server_port))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)
        assert not thread.is_alive()


def resource(root, value, path='/api/v2/skill-sync/manifest'):
    location = root / path.lstrip('/')
    location.parent.mkdir(parents=True, exist_ok=True)
    raw = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    location.write_bytes(raw)
    return len(raw)


def working_set(count, *, targets=('codex',), body=None):
    items, adoptions = [], []
    for target in targets:
        for index in range(count):
            name = f'method-{index:02d}'
            header = f'---\nname: {name}\ndescription: A local sample.\n---\n\n'
            content = header + (('step ' * 24000)[:120000 - len(header)] if body is None else body)
            assert len(content.encode('utf-8')) < 128 * 1024
            item = {'export_id': f'export-{index}', 'project_id': 'alpha', 'name': name, 'target': target,
                'revision': 1, 'content': content, 'needs_update': False, 'source_import_id': f'import-source-{index}'}
            items.append(item)
            adoptions.append({'import_id': f'import-{target}-{index}', 'export_id': item['export_id'],
                'project_id': 'alpha', 'name': name, 'target': target, 'revision': 1,
                'relative_path': name + '/SKILL.md', 'original_content': content})
    return {'items': items, 'usage_enabled': False, 'adoptions': adoptions}


def test_real_http_large_adoption_manifest_still_withdraws_existing_small_skill(tmp_path):
    roots = {target: tmp_path / target for target in ('codex', 'claude')}
    state = LocalState(tmp_path / 'state')
    small = {'items': [{'export_id': 'small', 'project_id': 'alpha', 'name': 'incremind-small',
        'target': 'codex', 'revision': 1, 'content': 'Small managed example.', 'needs_update': False}],
        'usage_enabled': False, 'adoptions': []}
    synchronize(parse_manifest(small), roots, state)
    large = working_set(18)
    for item in large['items']:
        directory = roots[item['target']] / item['name']
        directory.mkdir()
        (directory / 'SKILL.md').write_bytes(item['content'].encode('utf-8'))
    with http_resources(tmp_path / 'http') as client:
        assert resource(tmp_path / 'http', large) > 4 * 1024 * 1024
        delivered = parse_manifest(client.request('/api/v2/skill-sync/manifest'))
        synchronize(delivered, roots, state)
    assert not (roots['codex'] / 'incremind-small').exists()
    for item in large['items']:
        directory = roots[item['target']] / item['name']
        assert (directory / '.incremind-managed').is_file()
        assert (directory / 'SKILL.md').read_bytes() == item['content'].encode('utf-8')


def test_real_http_accepts_thirty_per_target_with_json_escaped_content(tmp_path):
    large = working_set(30, targets=('codex', 'claude'), body='\x01' * 8000 + '\r\n')
    with http_resources(tmp_path / 'http') as client:
        assert resource(tmp_path / 'http', large) > 4 * 1024 * 1024
        result = parse_manifest(client.request('/api/v2/skill-sync/manifest'))
    assert len(result.items) == len(result.adoptions) == 60
    assert {target: sum(item.target == target for item in result.items) for target in ('codex', 'claude')} == {'codex': 30, 'claude': 30}
    assert all(item.content.endswith('\x01' * 8000 + '\r\n') for item in result.items)


@pytest.mark.parametrize('invalid', ['items', 'adoptions', 'nested', 'unknown', 'duplicate'])
def test_real_http_rejects_unrepresentable_manifest_structure(tmp_path, invalid):
    value = working_set(1, body='Small sample.')
    if invalid == 'items':
        value = working_set(31, body='Small sample.')
    elif invalid == 'adoptions':
        value['adoptions'] *= 61
    elif invalid == 'nested':
        value['items'][0]['content'] = [[[['not text']]]]
    elif invalid == 'unknown':
        value['items'][0]['extra'] = 'unknown field'
    else:
        value = b'{"items":[],"items":[],"usage_enabled":false,"adoptions":[]}'
    with http_resources(tmp_path / 'http') as client:
        resource(tmp_path / 'http', value)
        with pytest.raises(SyncError, match='^sync_manifest_invalid$'):
            client.request('/api/v2/skill-sync/manifest')


@pytest.mark.parametrize('raw', [b'{"items":[', b'{}{}', b'\xff'])
def test_real_http_rejects_invalid_json_and_utf8(tmp_path, raw):
    with http_resources(tmp_path / 'http') as client:
        resource(tmp_path / 'http', raw)
        with pytest.raises(SyncError, match='^sync_response_invalid$'):
            client.request('/api/v2/skill-sync/manifest')


def test_other_api_keeps_existing_four_mebibyte_response_limit(tmp_path):
    with http_resources(tmp_path / 'http') as client:
        resource(tmp_path / 'http', {'content': 'x' * (4 * 1024 * 1024)}, '/api/v2/other')
        with pytest.raises(SyncError, match='^sync_response_invalid$'):
            client.request('/api/v2/other')
