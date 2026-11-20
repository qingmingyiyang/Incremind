from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from incremind_sync.cli import device_time, report_uses, run
from incremind_sync.errors import SyncError
from tests.sync_client.test_uses import ROLLOUT, SESSION
from tests.sync_client.usage_network import disconnect_after_first_batch
from tests.sync_client.usage_server import published_server
from incremind_sync.uses import UseBatch


def append_calls(path, name, times, root):
    rows = []
    for index, time in enumerate(times):
        identity = str(index) + '-' + ''.join(character for character in time if character.isdigit())
        rows.extend([
            {'timestamp': time, 'type': 'response_item', 'payload': {'type': 'function_call',
                'namespace': 'skills', 'name': 'read', 'call_id': 'tool-' + identity,
                'arguments': json.dumps({'package': 'example-package'})}},
            {'timestamp': time, 'type': 'response_item', 'payload': {'type': 'function_call_output',
                'call_id': 'tool-' + identity, 'output': json.dumps({'resource': 'skill://sample/SKILL.md',
                    'contents': 'private sample tool result', 'skill_root': str(Path(root) / name),
                    'next_cursor': None})}}])
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        rows.insert(0, {'timestamp': times[0], 'type': 'session_meta',
            'payload': {'id': SESSION, 'cli_version': '0.156.1'}})
    with path.open('ab') as stream:
        for row in rows:
            stream.write(json.dumps(row).encode() + b'\n')


def test_real_client_batches_retry_only_commits_after_all_ack_and_defers_future(tmp_path, monkeypatch):
    from backend.security.user_context import user_context
    with published_server(tmp_path, monkeypatch) as (state, client, records, own, method):
        path = '/api/v2/skill-sync/preferences'
        assert client.request(path) == {'revision': 0, 'usage_enabled': False}
        config = state.read('config.json')
        run(state)
        previous = device_time(client, config['device_id'])
        with pytest.raises(SyncError, match='sync_server_time_unknown'):
            report_uses(client, UseBatch((), {'version': 1, 'files': {}, 'deferred': []}, 0),
                state, config['device_id'], previous)
        with pytest.raises(SyncError, match='sync_server_time_unknown'):
            device_time(client, 'not-the-paired-device')
        assert not (state.root / 'cursors.json').exists()
        manifest = client.request('/api/v2/skill-sync/manifest')
        name = next(item['name'] for item in manifest['items'] if item['target'] == 'codex')
        manual = Path(config['roots']['claude']) / 'handwritten/SKILL.md'
        manual.parent.mkdir()
        manual.write_bytes(b'Handwritten immutable bytes.\r\n')
        transcript = Path(config['roots']['codex']).parent / 'sessions/2026/11/18' / ROLLOUT
        now = datetime.now(timezone.utc)
        times = [(now + timedelta(microseconds=index)).isoformat() for index in range(1001)]
        append_calls(transcript, name, times, config['roots']['codex'])
        run(state)
        assert not (state.root / 'cursors.json').exists()
        client.request(path, {'expected_revision': 0, 'usage_enabled': True}, method='PUT')
        state.write('config.json', {**config, 'server': 'http://127.0.0.1:8142'})
        with disconnect_after_first_batch() as observations:
            with pytest.raises(SyncError, match='sync_connection_failed'):
                run(state)
            assert len(observations) == 1
            assert observations[0]['ack']['uses_recorded'] == 120
            assert len(observations[0]['uses']) == 120
            assert all(set(use) == {'name', 'time', 'target'} for use in observations[0]['uses'])
            assert not (state.root / 'cursors.json').exists()
        state.write('config.json', config)
        completed = run(state)
        assert completed['uses_received'] == 1001
        assert completed['uses_duplicates'] == 120
        assert completed['uses_recorded'] == 881 and completed['uses_unknown'] == 0
        assert run(state)['uses_received'] == 0
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        append_calls(transcript, name, [datetime.now(timezone.utc).isoformat(), future], config['roots']['codex'])
        next_run = run(state)
        assert next_run['uses_recorded'] == 1 and next_run['uses_deferred'] == 1, next_run
        assert run(state)['uses_received'] == 0
        assert state.read('cursors.json')['deferred'] == [{'name': name, 'time': future, 'target': 'codex'}]
        saved = (state.root / 'cursors.json').read_text()
        assert 'private' not in saved and 'arguments' not in saved and 'content' not in saved
        with user_context(own):
            facts = records.list('v2_agent_skill_uses')
            assert len(facts) == 1002
            assert all(set(row.payload) == {'name', 'time', 'target'} for row in facts)
            assert records.read('v2_usage_insight', method['id']).payload['agent_count'] == 1002
        weekly = client.request('/api/v2/weekly/summary')
        published = next(row for row in weekly['groups']['published'] if row['id'] == method['id'])
        assert weekly['usage_enabled'] is True
        assert published['usage_counts'] == {'codex': 1002, 'claude': 0}
        client.request(path, {'expected_revision': 1, 'usage_enabled': False}, method='PUT')
        previous = (state.root / 'cursors.json').read_bytes()
        append_calls(transcript, name, [datetime.now(timezone.utc).isoformat()], config['roots']['codex'])
        run(state)
        assert (state.root / 'cursors.json').read_bytes() == previous
        closed = client.request('/api/v2/weekly/summary')
        assert closed['usage_enabled'] is False and closed['groups']['unused'] == []
        assert all(row['usage_counts'] == {'codex': None, 'claude': None} for row in closed['groups']['published'])
        client.request(path, {'expected_revision': 2, 'usage_enabled': True}, method='PUT')
        assert run(state)['uses_recorded'] == 1
        assert manual.read_bytes() == b'Handwritten immutable bytes.\r\n'
