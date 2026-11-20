from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from uuid import UUID


CODEX_VERSIONS = {'0.156.1', '0.170.0'}
CLAUDE_VERSIONS = {'2.1.327'}
CALL_ID = re.compile(r'[A-Za-z0-9_-]{1,256}\Z')
CLAUDE_SLASH_CURSOR = 'claude-slash'
CLAUDE_SLASH_ORIGINS = {'cli': 'human', 'sdk-cli': 'sdk'}
CLAUDE_COMMAND = re.compile(r'<command-message>([a-z0-9-]{1,64})</command-message>\n'
                            r'<command-name>/\1</command-name>(?:\n<command-args>.*</command-args>)?', re.DOTALL)
CLAUDE_SKILL_DIRECTORY = 'Base directory for this skill: '


def session_id(value):
    if not isinstance(value, str):
        return None
    try:
        return str(UUID(value))
    except ValueError:
        return None


def event_time(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc).isoformat() if parsed.tzinfo is not None else None


def _json(value):
    if not isinstance(value, str):
        return None
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return None


def _root(value):
    if not isinstance(value, str) or '\x00' in value or not Path(value).is_absolute():
        return None
    return os.path.normcase(os.path.abspath(value))


def _read_root(result, producer):
    if not isinstance(result, dict) or not isinstance(result.get('resource'), str):
        return None
    if not isinstance(result.get('contents'), str) or 'next_cursor' not in result:
        return None
    if isinstance(result.get('skill_root'), str):
        if set(result) != {'resource', 'contents', 'skill_root', 'next_cursor'}:
            return None
        return _root(result['skill_root'])
    if producer != '0.170.0' or set(result) not in (
            {'resource', 'contents', 'next_cursor', 'installations'},
            {'resource', 'contents', 'next_cursor', 'installations', 'installations_truncated'}):
        return None
    locations = result.get('installations')
    if (not isinstance(locations, list) or len(locations) != 1
            or result.get('installations_truncated', False) is not False):
        return None
    location = locations[0]
    if (not isinstance(location, dict) or set(location) != {'environment_id', 'skill_root'}
            or not isinstance(location['environment_id'], str)):
        return None
    return _root(location.get('skill_root'))


def _output(value):
    if isinstance(value, list):
        if len(value) != 1 or not isinstance(value[0], dict) or value[0].get('type') != 'input_text':
            return None
        value = value[0].get('text')
    return _json(value)


def consume(target, row, cursor, managed):
    if not isinstance(row, dict):
        return (), 1
    return (_codex if target == 'codex' else _claude)(row, cursor, managed)


def _codex(row, cursor, managed):
    payload = row.get('payload')
    if event_time(row.get('timestamp')) is None:
        return (), 1
    if row.get('type') == 'session_meta':
        if not isinstance(payload, dict):
            return (), 1
        value = payload.get('cli_version')
        cursor['producer'] = value if isinstance(value, str) and value in CODEX_VERSIONS else None
        cursor['session'] = session_id(payload.get('id'))
        cursor['pending'] = {}
        return (), int(cursor['producer'] is None or cursor['session'] is None)
    if cursor.get('producer') not in CODEX_VERSIONS or cursor.get('session') is None:
        return (), 0
    if row.get('type') != 'response_item' or not isinstance(payload, dict):
        return (), 0
    metadata = row.get('metadata', {})
    if not isinstance(metadata, dict) or any(metadata.get(key) is True for key in (
            'client_authored', 'inherited_user_message', 'compaction_output')):
        return (), 1
    identity = payload.get('call_id')
    if not isinstance(identity, str) or CALL_ID.fullmatch(identity) is None:
        return (), 0
    if payload.get('type') == 'function_call':
        if payload.get('namespace') != 'skills' or payload.get('name') != 'read':
            return (), 0
        arguments = _json(payload.get('arguments'))
        if not isinstance(arguments, dict) or not isinstance(arguments.get('package'), str):
            return (), 1
        allowed = {'package', 'resource', 'cursor'} | ({'source'} if cursor['producer'] == '0.170.0' else set())
        if not set(arguments) <= allowed:
            return (), 1
        # 只支持官方明确计为调用的主文件第一页，显式资源身份不足时保持未知。
        if arguments.get('cursor') is not None:
            return (), 0
        if arguments.get('resource') is not None:
            return (), 1
        source = arguments.get('source')
        if source is not None and (not isinstance(source, dict) or source.get('kind') != 'executor'):
            return (), 1
        time = event_time(row.get('timestamp'))
        if time is None:
            return (), 1
        cursor['pending'][identity] = {'kind': 'codex', 'time': time}
        return (), 0
    if payload.get('type') != 'function_call_output':
        return (), 0
    pending = cursor['pending'].pop(identity, None)
    if pending is None:
        return (), 0
    root = _read_root(_output(payload.get('output')), cursor['producer'])
    name = managed.get(root)
    if name is None:
        return (), 1
    return ({'name': name, 'time': pending['time'], 'target': 'codex'},), 0


def _claude_slash(row, content, pending, managed):
    entrypoint = row.get('entrypoint')
    if (row.get('version') != '2.1.327' or row.get('isSidechain') is not False
            or not isinstance(entrypoint, str) or entrypoint not in CLAUDE_SLASH_ORIGINS):
        return None
    prompt = session_id(row.get('promptId'))
    identity = session_id(row.get('uuid'))
    if isinstance(content, str) and row.get('turnOrigin') == CLAUDE_SLASH_ORIGINS[entrypoint]:
        pending.pop(CLAUDE_SLASH_CURSOR, None)
        command = CLAUDE_COMMAND.fullmatch(content)
        if command is None or command[1] not in managed.values():
            return (), 0
        time = event_time(row.get('timestamp'))
        if not (prompt and identity and time) or row.get('isMeta') is True or row.get('turnCompanion') is True:
            return (), 1
        pending[CLAUDE_SLASH_CURSOR] = {'kind': CLAUDE_SLASH_CURSOR, 'time': time, 'name': command[1],
            'command': identity, 'prompt': prompt, 'entrypoint': entrypoint}
        return (), 0

    if row.get('isMeta') is not True or row.get('turnCompanion') is not True or row.get('sourceToolUseID') is not None:
        return None
    stored = pending.get(CLAUDE_SLASH_CURSOR)
    if (stored is None or identity is None or identity == stored['command'] or stored['entrypoint'] != entrypoint
            or prompt != stored['prompt'] or session_id(row.get('parentUuid')) != stored['command']):
        return (), 0
    del pending[CLAUDE_SLASH_CURSOR]
    if (not isinstance(content, list) or len(content) != 1 or not isinstance(content[0], dict)
            or content[0].get('type') != 'text' or not isinstance(content[0].get('text'), str)):
        return (), 1
    heading, separator, body = content[0]['text'].partition('\n\n')
    if not separator or not body.strip() or not heading.startswith(CLAUDE_SKILL_DIRECTORY):
        return (), 1
    root = _root(heading[len(CLAUDE_SKILL_DIRECTORY):])
    if root is None:
        return (), 1
    if managed.get(root) != stored['name']:
        return (), 0
    return ({'name': stored['name'], 'time': stored['time'], 'target': 'claude'},), 0


def _claude(row, cursor, managed):
    if row.get('type') not in ('assistant', 'user'):
        return (), 0
    if 'version' in row:
        value = row['version']
        cursor['producer'] = value if isinstance(value, str) and value in CLAUDE_VERSIONS else None
    if cursor.get('producer') not in CLAUDE_VERSIONS:
        return (), 1
    session = session_id(row.get('sessionId'))
    identity = row.get('uuid')
    if session is None or not isinstance(identity, str) or CALL_ID.fullmatch(identity) is None:
        return (), 1
    if cursor.get('session') not in (None, session):
        cursor['pending'] = {}
    cursor['session'] = session
    if any(row.get(key) is True for key in ('isReplay', 'isCompactSummary')):
        return (), 0
    message = row.get('message')
    if not isinstance(message, dict) or message.get('role') != row['type']:
        return (), 0
    content = message.get('content')
    if row['type'] == 'user':
        slash = _claude_slash(row, content, cursor['pending'], managed)
        if slash is not None:
            return slash
    if not isinstance(content, list):
        return (), 0
    uses, unknown = [], 0
    for block in content:
        if not isinstance(block, dict):
            continue
        if row['type'] == 'assistant' and block.get('type') == 'tool_use' and block.get('name') == 'Skill':
            arguments, identity = block.get('input'), block.get('id')
            if (not isinstance(arguments, dict) or not isinstance(identity, str)
                    or CALL_ID.fullmatch(identity) is None or identity == CLAUDE_SLASH_CURSOR):
                unknown += 1
                continue
            name = arguments.get('skill')
            if not isinstance(name, str):
                unknown += 1
                continue
            if name not in managed.values():
                continue
            time = event_time(row.get('timestamp'))
            if time is None:
                unknown += 1
                continue
            cursor['pending'][identity] = {'kind': 'claude', 'name': name, 'time': time}
        elif row['type'] == 'user' and block.get('type') == 'tool_result':
            identity = block.get('tool_use_id')
            pending = cursor['pending'].pop(identity, None) if isinstance(identity, str) and identity != CLAUDE_SLASH_CURSOR else None
            if pending is None or pending.get('name') not in managed.values():
                continue
            if block.get('is_error') is True:
                continue
            if (block.get('is_error') is not None and type(block['is_error']) is not bool
                    or not isinstance(block.get('content'), (str, list))):
                unknown += 1
                continue
            # 只有 Skill 调用与工具结果时，无法确认实际加载目录。
            unknown += 1
    return tuple(uses), unknown
