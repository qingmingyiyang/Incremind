from copy import deepcopy
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re

from .errors import SyncError
from .paths import check_path, managed_directories, marker_name
from .protocol import TARGETS, valid_name
from .session_formats import (
    CALL_ID, CLAUDE_SLASH_CURSOR, CLAUDE_SLASH_ORIGINS, CLAUDE_VERSIONS, CODEX_VERSIONS, consume, event_time, session_id,
)


@dataclass(frozen=True)
class UseBatch:
    uses: tuple
    cursor: dict | None
    unknown: int

    def ready(self, reference):
        if reference.tzinfo is None:
            raise SyncError('sync_server_time_unknown')
        if self.cursor is None:
            return self
        cursor = deepcopy(self.cursor)
        due, future = [], []
        for use in self.uses:
            (due if datetime.fromisoformat(use['time']) <= reference else future).append(use)
        cursor['deferred'] = future
        return UseBatch(tuple(due), cursor, self.unknown)

    def commit(self, state):
        if self.cursor is not None:
            state.write('cursors.json', self.cursor)


def _managed(manifest, roots, target):
    result = {}
    managed = managed_directories(Path(roots[target]), target)
    for skill in manifest.items:
        if skill.target != target:
            continue
        candidates = [(directory, marker) for directory, marker in managed if marker_name(directory, marker) == skill.name]
        if len(candidates) == 1:
            directory, marker = candidates[0]
            if (marker['export_id'] == skill.export_id and marker['revision'] == skill.revision
                    and marker.get('project_id', skill.project_id) == skill.project_id):
                result[os.path.normcase(os.path.abspath(directory))] = skill.name
    return result


def _cursors(state):
    value = state.read('cursors.json', {'version': 1, 'files': {}, 'deferred': []})
    if (not isinstance(value, dict) or set(value) != {'version', 'files', 'deferred'}
            or type(value['version']) is not int or value['version'] != 1 or not isinstance(value['files'], dict)
            or not isinstance(value['deferred'], list)):
        raise SyncError('sync_usage_cursor_invalid')
    for use in value['deferred']:
        if (not isinstance(use, dict) or set(use) != {'name', 'time', 'target'}
                or not valid_name(use['name']) or use['target'] not in TARGETS
                or not isinstance(use['time'], str) or event_time(use['time']) != use['time']):
            raise SyncError('sync_usage_cursor_invalid')
    for key, cursor in value['files'].items():
        if (not isinstance(cursor, dict) or set(cursor) != {'identity', 'offset', 'size', 'mtime_ns', 'unknown', 'producer', 'session', 'pending'}
                or not isinstance(key, str) or not key.startswith(('codex:', 'claude:'))
                or not isinstance(cursor['identity'], list) or len(cursor['identity']) != 2
                or any(type(number) is not int or number < 0 for number in (*cursor['identity'], cursor['offset'], cursor['size'], cursor['mtime_ns'], cursor['unknown']))
                or cursor['producer'] is not None and (not isinstance(cursor['producer'], str) or cursor['producer'] not in CODEX_VERSIONS | CLAUDE_VERSIONS)
                or cursor['session'] is not None and session_id(cursor['session']) != cursor['session']
                or not isinstance(cursor['pending'], dict)):
            raise SyncError('sync_usage_cursor_invalid')
        for identity, pending in cursor['pending'].items():
            if (not isinstance(identity, str) or CALL_ID.fullmatch(identity) is None or not isinstance(pending, dict)
                    or not isinstance(pending.get('time'), str) or event_time(pending['time']) != pending['time']):
                raise SyncError('sync_usage_cursor_invalid')
            if identity == CLAUDE_SLASH_CURSOR:
                if (set(pending) != {'kind', 'time', 'name', 'command', 'prompt', 'entrypoint'}
                        or pending['kind'] != CLAUDE_SLASH_CURSOR or not valid_name(pending['name'])
                        or session_id(pending['command']) is None or session_id(pending['prompt']) is None
                        or not isinstance(pending['entrypoint'], str) or pending['entrypoint'] not in CLAUDE_SLASH_ORIGINS):
                    raise SyncError('sync_usage_cursor_invalid')
            elif not ((set(pending) == {'kind', 'time'} and pending['kind'] == 'codex')
                      or (set(pending) == {'kind', 'time', 'name'} and pending['kind'] == 'claude'
                          and valid_name(pending['name']))):
                raise SyncError('sync_usage_cursor_invalid')
    return deepcopy(value)


@contextmanager
def _read(path, offset):
    if path.name.endswith('.zst'):
        import zstandard
        try:
            with path.open('rb') as source, zstandard.ZstdDecompressor().stream_reader(source, read_across_frames=True) as reader:
                reader.seek(offset)
                with io.BufferedReader(reader) as stream:
                    yield stream
        except zstandard.ZstdError:
            raise SyncError('sync_usage_format_unknown') from None
    else:
        with path.open('rb') as stream:
            stream.seek(offset)
            yield stream


def _session_paths(root, target):
    names = ('sessions', 'archived_sessions') if target == 'codex' else ('projects',)
    for name in names:
        base = check_path(root / name)
        if not base.exists():
            continue
        if not base.is_dir():
            raise SyncError('sync_usage_root_invalid')
        for directory, children, files in os.walk(base, followlinks=False):
            # 在递归进入前检查链接，避免扫描根以外的个人目录。
            for child in children:
                check_path(Path(directory) / child)
            for filename in sorted(files):
                if target == 'codex':
                    match = re.fullmatch(r'rollout-\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-([0-9a-f-]{36})(?:_([0-9a-f-]{36}))?\.jsonl(?:\.zst)?', filename)
                    valid = match is not None and session_id(match[1]) is not None and (match[2] is None or session_id(match[2]) is not None)
                else:
                    valid = (filename.endswith('.jsonl') and session_id(filename[:-6]) is not None
                        or Path(directory).name == 'subagents' and re.fullmatch(r'agent-[A-Za-z0-9_-]+\.jsonl', filename) is not None)
                if valid:
                    path = check_path(Path(directory) / filename)
                    yield name + '/' + path.relative_to(base).as_posix(), path


def scan(manifest, roots, state):
    if not manifest.usage_enabled:
        return UseBatch((), None, 0)
    cursors = _cursors(state)
    uses, unknown = list(cursors['deferred']), 0
    for target in ('codex', 'claude'):
        managed = _managed(manifest, roots, target)
        if not managed:
            continue
        for relative, path in _session_paths(Path(roots[target]).parent, target):
            metadata = path.stat()
            key = target + ':' + relative
            identity = [metadata.st_dev, metadata.st_ino]
            previous = cursors['files'].get(key)
            if (previous is None or previous['identity'] != identity or metadata.st_size < previous['size']
                    or metadata.st_size == previous['size'] and metadata.st_mtime_ns != previous['mtime_ns']):
                previous = {'identity': identity, 'offset': 0, 'size': 0, 'mtime_ns': 0, 'unknown': 0,
                    'producer': None, 'session': None, 'pending': {}}
            elif metadata.st_size == previous['size'] and metadata.st_mtime_ns == previous['mtime_ns']:
                unknown += previous['unknown']
                continue
            cursor = deepcopy(previous)
            file_uses = []
            try:
                with _read(path, cursor['offset']) as stream:
                    while True:
                        start = stream.tell()
                        line = stream.readline()
                        if not line or not line.endswith(b'\n'):
                            cursor['offset'] = start
                            break
                        try:
                            row = json.loads(line)
                        except (ValueError, UnicodeError):
                            cursor['unknown'] += 1
                        else:
                            events, missing = consume(target, row, cursor, managed)
                            file_uses.extend(events)
                            cursor['unknown'] += missing
                        cursor['offset'] = stream.tell()
            except SyncError as error:
                if error.code != 'sync_usage_format_unknown':
                    raise
                # 未识别压缩内容保留已确认位置，文件变化后再读，原文始终不保存。
                cursor = deepcopy(previous)
                cursor['unknown'] += 1
            else:
                uses.extend(file_uses)
            cursor['size'] = metadata.st_size
            cursor['mtime_ns'] = metadata.st_mtime_ns
            unknown += cursor['unknown']
            cursors['files'][key] = cursor
    unique = {tuple(row[key] for key in ('name', 'time', 'target')): row for row in uses}
    return UseBatch(tuple(unique.values()), cursors, unknown)
