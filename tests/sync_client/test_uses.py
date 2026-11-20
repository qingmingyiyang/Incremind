import json
from datetime import datetime, timedelta
from pathlib import Path
import sys

import pytest

from incremind_sync.files import synchronize
from incremind_sync.protocol import Manifest, Skill
from incremind_sync.state import LocalState
from incremind_sync.uses import scan


TIME = '2026-11-18T12:00:00+00:00'
SESSION = '11111111-1111-4111-8111-111111111111'
ROLLOUT = 'rollout-2026-11-18T12-00-00-' + SESSION + '.jsonl'


def installed(tmp_path, *, enabled=True):
    roots = {target: str(tmp_path / target / 'skills') for target in ('codex', 'claude')}
    manifest = Manifest(tuple(Skill('export-one', 'alpha', 'incremind-method', target, 1,
        '---\nname: incremind-method\n---\n核对来源。\n') for target in roots), enabled, ())
    state = LocalState(tmp_path / 'state')
    synchronize(manifest, roots, state)
    state.write('pending-reports.json', [])
    return manifest, roots, state


def codex_call():
    return {'timestamp': TIME, 'type': 'response_item', 'payload': {'type': 'function_call',
        'namespace': 'skills', 'name': 'read', 'call_id': 'call-one',
        'arguments': json.dumps({'package': 'example-package'})}}


def codex_result(roots):
    return {'timestamp': TIME, 'type': 'response_item', 'payload': {'type': 'function_call_output',
        'call_id': 'call-one', 'output': json.dumps({'resource': 'skill://example/SKILL.md',
            'contents': 'private sample body must never be saved',
            'skill_root': str(Path(roots['codex']) / 'incremind-method'), 'next_cursor': None})}}


def claude_call():
    return {'version': '2.1.327', 'timestamp': TIME, 'type': 'assistant', 'uuid': 'message-one',
        'sessionId': SESSION, 'message': {'role': 'assistant', 'content': [
            {'type': 'tool_use', 'id': 'tool-one', 'name': 'Skill',
                'input': {'skill': 'incremind-method', 'args': 'private arguments must not be saved'}}]}}


def claude_result(*, error=False):
    return {'version': '2.1.327', 'timestamp': TIME, 'type': 'user', 'uuid': 'message-two',
        'parentUuid': 'message-one', 'sessionId': SESSION, 'message': {'role': 'user',
            'content': [{'type': 'tool_result', 'tool_use_id': 'tool-one', 'is_error': error,
                'content': 'private tool output must never be saved'}]}}


def claude_slash(roots, entrypoint='sdk-cli'):
    name = 'incremind-method'
    folder = Path(roots['claude']) / name
    command = '22222222-2222-4222-8222-222222222222'
    shared = {'version': '2.1.327', 'timestamp': TIME, 'type': 'user', 'sessionId': SESSION,
        'promptId': '33333333-3333-4333-8333-333333333333', 'entrypoint': entrypoint, 'isSidechain': False}
    origin = 'human' if entrypoint == 'cli' else 'sdk'
    return (
        {**shared, 'uuid': command, 'parentUuid': None, 'turnOrigin': origin,
            'turnPosition': {'promptIndex': 0, 'turnIndex': 1}, 'message': {'role': 'user',
                'content': f'<command-message>{name}</command-message>\n<command-name>/{name}</command-name>\n'
                    '<command-args>private argument</command-args>'}},
        {**shared, 'uuid': '44444444-4444-4444-8444-444444444444', 'parentUuid': command,
            'isMeta': True, 'turnCompanion': True, 'message': {'role': 'user', 'content': [
                {'type': 'text', 'text': f'Base directory for this skill: {folder}\n\nprivate loaded body'}]}},
    )


def transcript(roots, target, rows):
    relative = 'sessions/2026/11/18/' + ROLLOUT if target == 'codex' else 'projects/sample/' + SESSION + '.jsonl'
    path = Path(roots[target]).parent / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b''.join(json.dumps(row, ensure_ascii=False).encode() + b'\n' for row in rows))
    return path


def meta(version='0.156.1'):
    return {'timestamp': TIME, 'type': 'session_meta', 'payload': {'id': SESSION, 'cli_version': version}}


def test_both_native_formats_only_emit_three_fields_and_do_not_advance_before_ack(tmp_path):
    manifest, roots, state = installed(tmp_path)
    transcript(roots, 'codex', [meta(), codex_call(), codex_result(roots)])
    transcript(roots, 'claude', [claude_call(), claude_result()])
    batch = scan(manifest, roots, state)
    assert batch.uses == ({'name': 'incremind-method', 'time': TIME, 'target': 'codex'},)
    assert batch.unknown == 1
    assert not (state.root / 'cursors.json').exists()
    assert scan(manifest, roots, state).uses == batch.uses
    batch.commit(state)
    assert scan(manifest, roots, state).uses == ()
    cursor = (state.root / 'cursors.json').read_text(encoding='utf-8')
    assert 'private' not in cursor
    assert 'contents' not in cursor and 'arguments' not in cursor and 'input' not in cursor


def test_disabled_never_opens_session_roots_or_creates_a_cursor(tmp_path):
    manifest, roots, state = installed(tmp_path, enabled=False)
    session_root = Path(roots['codex']).parent / 'sessions'
    session_root.write_bytes(b'not a directory')
    batch = scan(manifest, roots, state)
    assert batch.uses == () and batch.unknown == 0
    batch.commit(state)
    assert not (state.root / 'cursors.json').exists()


def test_official_archives_and_subagents_are_scanned_other_files_are_untouched(tmp_path):
    manifest, roots, state = installed(tmp_path)
    path = transcript(roots, 'codex', [meta(), codex_call(), codex_result(roots)])
    archive = Path(roots['codex']).parent / 'archived_sessions' / ROLLOUT
    archive.parent.mkdir()
    path.replace(archive)
    path = transcript(roots, 'claude', [claude_call(), claude_result()])
    subagent = path.parent / SESSION / 'subagents/agent-abcd1234.jsonl'
    subagent.parent.mkdir(parents=True)
    path.replace(subagent)
    arbitrary = archive.parent / 'private-not-a-session.jsonl'
    arbitrary.write_bytes(b'not session json')
    batch = scan(manifest, roots, state)
    assert {row['target'] for row in batch.uses} == {'codex'}
    assert batch.unknown == 1
    batch.commit(state)
    assert len(state.read('cursors.json')['files']) == 2
    assert arbitrary.read_bytes() == b'not session json'


def test_claude_skill_name_and_success_cannot_identify_actual_skill_origin(tmp_path):
    manifest, roots, state = installed(tmp_path)
    transcript(roots, 'claude', [claude_call(), claude_result()])
    batch = scan(manifest, roots, state)
    assert batch.uses == ()
    assert batch.unknown == 1
    batch.commit(state)
    assert scan(manifest, roots, state).uses == ()


@pytest.mark.parametrize('entrypoint', ['sdk-cli', 'cli'])
def test_native_claude_slash_matches_managed_directory_across_cursor_checkpoints(tmp_path, entrypoint):
    manifest, roots, state = installed(tmp_path)
    command, loaded = claude_slash(roots, entrypoint)
    path = transcript(roots, 'claude', [command])
    first = scan(manifest, roots, state)
    assert first.uses == ()
    first.commit(state)
    saved = (state.root / 'cursors.json').read_text(encoding='utf-8')
    assert 'private' not in saved and str(Path(roots['claude'])).replace('\\', '\\\\') not in saved
    with path.open('ab') as output:
        output.write(json.dumps(loaded).encode() + b'\n')
    complete = scan(manifest, roots, state)
    assert complete.uses == ({'name': 'incremind-method', 'time': TIME, 'target': 'claude'},)
    assert complete.unknown == 0
    complete.commit(state)
    with path.open('ab') as output:
        output.write(json.dumps(loaded).encode() + b'\n')
    assert scan(manifest, roots, state).uses == ()
    assert 'private' not in (state.root / 'cursors.json').read_text(encoding='utf-8')


@pytest.mark.parametrize('condition', ['project_origin', 'plain_paste', 'other_prompt', 'other_parent',
    'tool_result', 'compacted', 'new_version'])
def test_claude_slash_requires_matching_native_companion_and_owned_origin(tmp_path, condition):
    manifest, roots, state = installed(tmp_path)
    command, loaded = claude_slash(roots)
    if condition == 'project_origin':
        directory = tmp_path / 'other/.claude/skills/incremind-method'
        directory.mkdir(parents=True)
        handcrafted = b'Local author method.\r\n'
        (directory / 'SKILL.md').write_bytes(handcrafted)
        loaded['message']['content'][0]['text'] = f'Base directory for this skill: {directory}\n\nLocal author method.'
    elif condition == 'plain_paste':
        loaded.pop('isMeta')
        loaded.pop('turnCompanion')
    elif condition == 'other_prompt':
        loaded['promptId'] = SESSION
    elif condition == 'other_parent':
        loaded['parentUuid'] = SESSION
    elif condition == 'tool_result':
        loaded['sourceToolUseID'] = 'other-tool'
    elif condition == 'compacted':
        loaded['isCompactSummary'] = True
    else:
        loaded['version'] = '2.1.999'
    transcript(roots, 'claude', [command, loaded])
    assert scan(manifest, roots, state).uses == ()
    if condition == 'project_origin':
        assert (directory / 'SKILL.md').read_bytes() == handcrafted


def test_unrecognized_compressed_file_is_local_unknown_and_does_not_block_valid_file(tmp_path):
    manifest, roots, state = installed(tmp_path)
    path = transcript(roots, 'codex', [meta(), codex_call(), codex_result(roots)])
    compressed = path.with_name(ROLLOUT.replace(SESSION, '22222222-2222-4222-8222-222222222222') + '.zst')
    compressed.write_bytes(b'not a zstandard stream; private sample text')
    batch = scan(manifest, roots, state)
    assert batch.uses == ({'name': 'incremind-method', 'time': TIME, 'target': 'codex'},)
    assert batch.unknown == 1
    batch.commit(state)
    assert 'private' not in (state.root / 'cursors.json').read_text()
    assert scan(manifest, roots, state).uses == ()


@pytest.mark.parametrize('target', ['codex', 'claude'])
def test_partial_line_and_cross_run_result_keep_only_minimal_pending_metadata(tmp_path, target):
    manifest, roots, state = installed(tmp_path)
    rows = [meta(), codex_call()] if target == 'codex' else [claude_call()]
    path = transcript(roots, target, rows)
    first = scan(manifest, roots, state)
    assert first.uses == ()
    first.commit(state)
    assert 'private' not in (state.root / 'cursors.json').read_text(encoding='utf-8')
    result = codex_result(roots) if target == 'codex' else claude_result()
    data = json.dumps(result).encode()
    with path.open('ab') as output:
        output.write(data[:30])
    partial = scan(manifest, roots, state)
    assert partial.uses == ()
    partial.commit(state)
    with path.open('ab') as output:
        output.write(data[30:] + b'\n')
    complete = scan(manifest, roots, state)
    if target == 'codex':
        assert complete.uses == ({'name': 'incremind-method', 'time': TIME, 'target': target},)
        assert complete.unknown == 0
    else:
        assert complete.uses == () and complete.unknown == 1
    assert complete.cursor['files'][next(iter(complete.cursor['files']))]['pending'] == {}


def test_chat_mentions_file_reads_failures_unknown_versions_and_other_skills_do_not_count(tmp_path):
    manifest, roots, state = installed(tmp_path)
    command = {'timestamp': TIME, 'type': 'response_item', 'payload': {'type': 'function_call',
        'name': 'exec_command', 'call_id': 'shell-one', 'arguments': json.dumps({'cmd': 'cat SKILL.md'})}}
    transcript(roots, 'codex', [meta('99.0.0'), codex_call(), codex_result(roots),
        meta(), command, {'timestamp': TIME, 'type': 'event_msg',
            'payload': {'type': 'user_message', 'message': '$incremind-method'}}])
    other = claude_call()
    other['message']['content'][0]['input']['skill'] = 'handwritten'
    transcript(roots, 'claude', [claude_call(), claude_result(error=True), other, claude_result(),
        {'version': '2.1.327', 'type': 'user', 'timestamp': TIME, 'sessionId': SESSION,
            'uuid': 'plain', 'message': {'role': 'user', 'content': '/incremind-method'}}])
    batch = scan(manifest, roots, state)
    assert batch.uses == () and batch.unknown > 0


def test_handwritten_same_name_directory_is_byte_for_byte_unchanged_and_not_eligible(tmp_path):
    manifest, roots, state = installed(tmp_path)
    directory = Path(roots['claude']) / 'incremind-method'
    (directory / '.incremind-managed').unlink()
    original = b'Handwritten method.\r\n'
    (directory / 'SKILL.md').write_bytes(original)
    transcript(roots, 'claude', [claude_call(), claude_result()])
    assert scan(manifest, roots, state).uses == ()
    assert (directory / 'SKILL.md').read_bytes() == original


def test_truncation_restarts_without_trusting_old_pending_calls(tmp_path):
    manifest, roots, state = installed(tmp_path)
    path = transcript(roots, 'claude', [claude_call()])
    scan(manifest, roots, state).commit(state)
    path.write_bytes(b'{}\n')
    scan(manifest, roots, state).commit(state)
    with path.open('ab') as output:
        output.write(json.dumps(claude_result()).encode() + b'\n')
    assert scan(manifest, roots, state).uses == ()


def test_codex_170_untagged_installation_requires_one_unambiguous_executor_location(tmp_path):
    manifest, roots, state = installed(tmp_path)
    result = codex_result(roots)
    body = json.loads(result['payload']['output'])
    root = body.pop('skill_root')
    body['installations'] = [{'environment_id': 'local', 'skill_root': root}]
    result['payload']['output'] = json.dumps(body)
    transcript(roots, 'codex', [meta('0.170.0'), codex_call(), result])
    assert len(scan(manifest, roots, state).uses) == 1
    body['installations'].append({'package': 'other', 'resource': 'skill://cloud/SKILL.md'})
    result['payload']['output'] = json.dumps(body)
    transcript(roots, 'codex', [meta('0.170.0'), codex_call(), result])
    assert scan(manifest, roots, state).uses == ()


def test_compressed_multiframe_log_resumes_at_a_decompressed_position(tmp_path):
    import zstandard

    manifest, roots, state = installed(tmp_path)
    path = Path(roots['codex']).parent / 'sessions/2026/11/18' / (ROLLOUT + '.zst')
    path.parent.mkdir(parents=True)
    prefix = b''.join(json.dumps(row).encode() + b'\n' for row in [meta(), codex_call()])
    path.write_bytes(zstandard.ZstdCompressor().compress(prefix))
    first = scan(manifest, roots, state)
    assert first.uses == ()
    first.commit(state)
    with path.open('ab') as output:
        output.write(zstandard.ZstdCompressor().compress(json.dumps(codex_result(roots)).encode() + b'\n'))
    assert len(scan(manifest, roots, state).uses) == 1


def test_unknown_metadata_is_not_copied_to_cursor_storage(tmp_path):
    manifest, roots, state = installed(tmp_path)
    bad = meta()
    bad['payload']['cli_version'] = {'private': 'private conversation text'}
    bad['payload']['id'] = {'private': 'private conversation text'}
    transcript(roots, 'codex', [bad, codex_call(), codex_result(roots)])
    batch = scan(manifest, roots, state)
    assert batch.uses == () and batch.unknown > 0
    batch.commit(state)
    assert 'private' not in (state.root / 'cursors.json').read_text(encoding='utf-8')


def test_future_use_is_retained_as_three_fields_and_does_not_block_due_events(tmp_path):
    manifest, roots, state = installed(tmp_path)
    future = codex_call()
    future['timestamp'] = (datetime.fromisoformat(TIME) + timedelta(days=1)).isoformat()
    future['payload']['call_id'] = 'tool-future'
    result = codex_result(roots)
    result['payload']['call_id'] = 'tool-future'
    transcript(roots, 'codex', [meta(), future, result, codex_call(), codex_result(roots)])
    due = scan(manifest, roots, state).ready(datetime.fromisoformat(TIME))
    assert due.uses == ({'name': 'incremind-method', 'time': TIME, 'target': 'codex'},)
    assert len(due.cursor['deferred']) == 1
    assert set(due.cursor['deferred'][0]) == {'name', 'time', 'target'}
    due.commit(state)
    waiting = scan(manifest, roots, state).ready(datetime.fromisoformat(TIME))
    assert waiting.uses == ()
    waiting.commit(state)
    later = scan(manifest, roots, state).ready(datetime.fromisoformat(TIME) + timedelta(days=2))
    assert len(later.uses) == 1 and later.cursor['deferred'] == []


def test_unchanged_compressed_log_is_not_reopened_but_growth_is_read(tmp_path):
    import zstandard

    manifest, roots, state = installed(tmp_path)
    path = Path(roots['codex']).parent / 'sessions/2026/11/18' / (ROLLOUT + '.zst')
    path.parent.mkdir(parents=True)
    data = b''.join(json.dumps(row).encode() + b'\n' for row in [meta(), codex_call()])
    path.write_bytes(zstandard.ZstdCompressor().compress(data))
    scan(manifest, roots, state).commit(state)
    audit = {'active': True, 'opens': 0}

    def observe(event, arguments):
        if audit['active'] and event == 'open' and isinstance(arguments[0], str) and Path(arguments[0]) == path:
            audit['opens'] += 1

    sys.addaudithook(observe)
    try:
        assert scan(manifest, roots, state).uses == ()
        assert audit['opens'] == 0
        with path.open('ab') as output:
            output.write(zstandard.ZstdCompressor().compress(json.dumps(codex_result(roots)).encode() + b'\n'))
        audit['opens'] = 0
        assert len(scan(manifest, roots, state).uses) == 1
        assert audit['opens'] == 1
    finally:
        audit['active'] = False
