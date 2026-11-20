import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
from uuid import uuid4

from .errors import SyncError
from .paths import (MARKER, check_path, check_tree, managed_directories, marker_name,
    owns, read_locked_skill, read_marker, skill_roots, valid_marker)
from .protocol import TARGETS, valid_directory, valid_name
from .state import atomic_json


TEMPORARY = re.compile(r'\.incremind-sync-[a-f0-9]{32}-(?:stage|backup)\Z')
JOURNAL = 'transaction.json'


def _report(marker, name, result, *, exists=False, directory=None):
    return {'name': name, 'target': marker['target'], 'revision': marker['revision'],
        'result': result, 'directory_names': [directory or name] if exists else []}


def _remove_directory(directory, marker):
    check_path(directory)
    if not valid_marker(marker) or read_marker(directory) != marker:
        raise SyncError('sync_recovery_conflict')
    check_tree(directory)
    # 清理失败时保留标记，下一次恢复仍可核验目录归属。
    for entry in directory.iterdir():
        if entry.name == MARKER:
            continue
        check_path(entry)
        if entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    if read_marker(directory) != marker:
        raise SyncError('sync_recovery_conflict')
    (directory / MARKER).unlink()
    directory.rmdir()


def _discard_stage(directory, marker):
    if directory is None or not directory.exists():
        return
    check_path(directory)
    _remove_directory(directory, marker)


def _recover(roots, state):
    record = state.read(JOURNAL)
    if record is None:
        return
    fields = {'action', 'target', 'name', 'stage', 'backup', 'old_marker', 'new_marker'}
    if (not isinstance(record, dict) or set(record) not in (fields, fields | {'directory'})
            or not isinstance(record['action'], str) or record['action'] not in {'replace', 'remove', 'unmark'}
            or record['target'] not in TARGETS or not valid_name(record['name'])
            or not valid_directory(record.get('directory', record['name']))
            or any(value is not None and (not isinstance(value, str) or TEMPORARY.fullmatch(value) is None)
                for value in (record['stage'], record['backup']))):
        raise SyncError('sync_state_invalid')
    action, old, new = record['action'], record['old_marker'], record['new_marker']
    target = record['target']
    if (old is not None and not valid_marker(old, target)
            or new is not None and not valid_marker(new, target)
            or action == 'replace' and (new is None or record['stage'] is None or record['backup'] is None)
            or action != 'replace' and (old is None or new is not None or record['stage'] is not None)
            or action == 'remove' and (old['adopted'] or record['backup'] is None)
            or action == 'unmark' and (not old['adopted'] or record['backup'] is not None)
            or record['stage'] is not None and not record['stage'].endswith('-stage')
            or record['backup'] is not None and not record['backup'].endswith('-backup')
            or action == 'replace' and record['stage'][:-5] != record['backup'][:-6]):
        raise SyncError('sync_state_invalid')
    if (not record['name'].startswith('incremind-') and not (old and old['adopted'])
            and not any(marker and marker.get('source_import_id') for marker in (old, new))):
        raise SyncError('sync_state_invalid')
    root = roots[record['target']]
    relative = record.get('directory', record['name'])
    if any(marker and 'directory' in marker and (marker['directory'] != relative or marker['name'] != record['name'])
            for marker in (old, new)):
        raise SyncError('sync_state_invalid')
    destination = check_path(root / relative)
    stage = check_path(destination.parent / record['stage']) if record['stage'] else None
    backup = check_path(destination.parent / record['backup']) if record['backup'] else None
    old, new = record['old_marker'], record['new_marker']
    if record['action'] == 'unmark':
        if (destination / MARKER).exists() and read_marker(destination) != old:
            raise SyncError('sync_recovery_conflict')
        if not (destination / MARKER).exists():
            state.enqueue(_report(old, record['name'], 'removed', exists=destination.is_dir(), directory=relative))
    elif backup is not None and backup.exists():
        if not valid_marker(old, target) or read_marker(backup) != old:
            raise SyncError('sync_recovery_conflict')
        if not destination.exists():
            check_tree(backup)
            os.rename(backup, destination)
        elif record['action'] == 'replace' and read_marker(destination) == new:
            state.enqueue(_report(new, record['name'], 'written', exists=True, directory=relative))
            _remove_directory(backup, old)
        else:
            raise SyncError('sync_recovery_conflict')
    elif record['action'] == 'remove' and not destination.exists():
        state.enqueue(_report(old, record['name'], 'removed'))
    elif record['action'] == 'replace' and read_marker(destination) == new:
        state.enqueue(_report(new, record['name'], 'written', exists=True, directory=relative))
    _discard_stage(stage, new)
    state.delete(JOURNAL)


def _transaction(name, *, action, old=None, new=None, directory=None):
    token = uuid4().hex
    record = {'action': action, 'target': (new or old)['target'], 'name': name,
        'stage': f'.incremind-sync-{token}-stage' if action == 'replace' else None,
        'backup': f'.incremind-sync-{token}-backup' if action != 'unmark' else None,
        'old_marker': old, 'new_marker': new}
    if directory is not None:
        record['directory'] = directory
    return record


def _install(skill, roots, old, state, directory=None):
    root = roots[skill.target]
    destination = directory if directory is not None else root / skill.name
    relative = destination.relative_to(root).as_posix()
    marker = {'export_id': skill.export_id, 'target': skill.target, 'revision': skill.revision,
        'adopted': old['adopted'] if old is not None else False}
    if old is not None and 'directory' in old:
        marker = {**old, **marker}
    elif skill.source_import_id is not None and not (old and old['adopted']):
        marker.update(name=skill.name, directory=relative, project_id=skill.project_id,
            source_import_id=skill.source_import_id, import_id=None)
    expected = skill.content.encode('utf-8')
    if old == marker:
        check_path(destination / 'SKILL.md')
        if (destination / 'SKILL.md').is_file() and (destination / 'SKILL.md').read_bytes() == expected:
            state.enqueue(_report(marker, skill.name, 'written', exists=True, directory=relative))
            return
    record = _transaction(skill.name, action='replace', old=old, new=marker,
        directory=relative if 'directory' in marker else None)
    state.write(JOURNAL, record)
    stage, backup = destination.parent / record['stage'], destination.parent / record['backup']
    try:
        stage.mkdir()
        atomic_json(stage / MARKER, marker)
        if old is not None and old['adopted']:
            check_tree(destination)
            for entry in destination.iterdir():
                if entry.name in {MARKER, 'SKILL.md'}:
                    continue
                if entry.is_dir():
                    shutil.copytree(entry, stage / entry.name, symlinks=True)
                else:
                    shutil.copy2(entry, stage / entry.name, follow_symlinks=False)
        with (stage / 'SKILL.md').open('xb') as output:
            output.write(expected)
            output.flush()
            os.fsync(output.fileno())
        check_tree(stage)
        check_path(destination)
        if old is not None:
            if read_marker(destination) != old:
                raise SyncError('sync_recovery_conflict')
            check_tree(destination)
            os.rename(destination, backup)
        elif destination.exists():
            raise SyncError('sync_recovery_conflict')
        os.rename(stage, destination)
        state.enqueue(_report(marker, skill.name, 'written', exists=True, directory=relative))
        if backup.exists():
            _remove_directory(backup, old)
        state.delete(JOURNAL)
    except (OSError, SyncError):
        _recover(roots, state)
        raise SyncError('sync_filesystem_error') from None


def _withdraw(directory, marker, roots, state):
    root = roots[marker['target']]
    name, relative = marker_name(directory, marker), directory.relative_to(root).as_posix()
    action = 'unmark' if marker['adopted'] else 'remove'
    record = _transaction(name, action=action, old=marker, directory=relative if 'directory' in marker else None)
    state.write(JOURNAL, record)
    try:
        check_tree(directory)
        if read_marker(directory) != marker:
            raise SyncError('sync_recovery_conflict')
        if marker['adopted']:
            (directory / MARKER).unlink()
            state.enqueue(_report(marker, name, 'removed', exists=True, directory=relative))
        else:
            backup = directory.parent / record['backup']
            os.rename(directory, backup)
            state.enqueue(_report(marker, name, 'removed'))
            _remove_directory(backup, marker)
        state.delete(JOURNAL)
    except (OSError, SyncError):
        _recover(roots, state)
        raise SyncError('sync_filesystem_error') from None


def _plans(manifest, roots):
    managed = {target: managed_directories(root, target) for target, root in roots.items()}
    owned_paths = [directory.resolve() for rows in managed.values() for directory, _marker in rows]
    for index, directory in enumerate(owned_paths):
        if any(directory.is_relative_to(other) or other.is_relative_to(directory) for other in owned_paths[index + 1:]):
            raise SyncError('sync_managed_path_conflict')
    directives = {(directive.target, directive.name): directive for directive in manifest.adoptions}
    plans = []
    for skill in manifest.items:
        directive = directives.get((skill.target, skill.name))
        candidates = [directory for directory, marker in managed[skill.target]
            if marker_name(directory, marker) == skill.name]
        directory = (roots[skill.target] / Path(directive.relative_path).parent if directive else
            candidates[0] if len(candidates) == 1 else roots[skill.target] / skill.name)
        try:
            directory = check_path(directory).resolve()
        except SyncError as error:
            if error.code != 'sync_unsafe_path':
                raise
        ambiguous = len(candidates) > 1 or bool(candidates and directory != candidates[0].resolve())
        plans.append((skill, directory, directive, ambiguous))
    physical = []
    for _skill, directory, _directive, _ambiguous in plans:
        try:
            resolved = check_path(directory).resolve()
        except SyncError as error:
            if error.code != 'sync_unsafe_path':
                raise
            resolved = directory
        if any(resolved.is_relative_to(other) or other.is_relative_to(resolved) for other in physical):
            raise SyncError('sync_manifest_invalid')
        physical.append(resolved)
    for (_skill, directory, _directive, _ambiguous), resolved in zip(plans, physical):
        for rows in managed.values():
            if any(directory != owned and (resolved.is_relative_to(owned.resolve()) or owned.resolve().is_relative_to(resolved))
                    for owned, _marker in rows):
                raise SyncError('sync_manifest_invalid')
    return plans, managed


def _adopt(skill, directive, directory, state, root):
    path = check_path(directory / 'SKILL.md')
    if not directory.is_dir() or not path.is_file() or (directory / MARKER).exists():
        return False
    check_tree(directory)
    marker = {'export_id': skill.export_id, 'target': skill.target, 'revision': skill.revision,
        'adopted': True, 'name': skill.name, 'directory': directory.relative_to(root).as_posix(),
        'project_id': skill.project_id, 'source_import_id': skill.source_import_id, 'import_id': directive.import_id}
    with read_locked_skill(path) as source:
        if source.read() != directive.original_content.encode('utf-8'):
            return False
        # 独占创建标记，现存文件和其他进程写入的标记均不覆盖。
        with check_path(directory / MARKER).open('x', encoding='utf-8', newline='\n') as output:
            json.dump(marker, output, ensure_ascii=False, allow_nan=False)
            output.write('\n')
            output.flush()
            os.fsync(output.fileno())
    state.enqueue(_report(marker, skill.name, 'written', exists=True, directory=marker['directory']))
    return True


def synchronize(manifest, values, state):
    roots = skill_roots(values)
    state.pending()
    # 清单目标先核对，拒绝本次清单时不执行旧事务的目录变更。
    _plans(manifest, roots)
    _recover(roots, state)
    plans, _managed = _plans(manifest, roots)
    wanted = {(skill.target, skill.name) for skill in manifest.items}
    for skill, directory, directive, ambiguous in plans:
        expected = {'target': skill.target, 'revision': skill.revision}
        relative = directory.relative_to(roots[skill.target]).as_posix()
        try:
            check_path(directory)
            marker = read_marker(directory) if directory.is_dir() else None
            if not ambiguous and directive is not None and marker is None and not (directory / MARKER).exists():
                if _adopt(skill, directive, directory, state, roots[skill.target]):
                    continue
                state.enqueue(_report(expected, skill.name, 'conflict', exists=directory.is_dir(), directory=relative))
                continue
            protected = directory.exists() and not owns(directory, marker, skill.target)
            adopted_conflict = marker is not None and (marker['adopted'] or 'directory' in marker) and (
                marker['export_id'] != skill.export_id or marker_name(directory, marker) != skill.name
                or marker.get('project_id', skill.project_id) != skill.project_id
                or marker.get('source_import_id') not in (None, skill.source_import_id))
            if (ambiguous or protected or adopted_conflict or PureWindowsPath(skill.name).is_reserved()
                    or not skill.name.startswith('incremind-') and not skill.source_import_id
                    and not (marker and marker['adopted'])):
                state.enqueue(_report(expected, skill.name, 'conflict', exists=directory.is_dir(), directory=relative))
                continue
            if marker is not None:
                check_tree(directory)
        except SyncError as error:
            if error.code not in {'sync_unsafe_path', 'sync_adoption_busy'}:
                raise
            state.enqueue(_report(expected, skill.name, 'conflict', exists=True, directory=relative))
            continue
        _install(skill, roots, marker, state, directory)
    for target, root in roots.items():
        for directory, marker in managed_directories(root, target):
            if (target, marker_name(directory, marker)) in wanted:
                continue
            try:
                check_path(directory)
                if not directory.is_dir():
                    continue
                marker = read_marker(directory)
                if not owns(directory, marker, target):
                    continue
                check_tree(directory)
            except SyncError as error:
                if error.code != 'sync_unsafe_path':
                    raise
                continue
            _withdraw(directory, marker, roots, state)
    return state.pending()
