from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat

from .errors import SyncError
from .protocol import IDENTITY, TARGETS, valid_directory, valid_name


MARKER = '.incremind-managed'


@contextmanager
def read_locked_skill(path):
    if os.name != 'nt':
        raise SyncError('sync_windows_required')
    import ctypes
    from ctypes import wintypes
    import msvcrt

    path = check_path(path)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    # 共享读取但禁止写入和删除，原文核验至标记建立期间保留同一文件。
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x00200080, None)
    if handle == wintypes.HANDLE(-1).value:
        raise SyncError('sync_adoption_busy')
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except (OSError, ValueError):
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(descriptor, 'rb') as source:
        yield source


def check_path(path):
    path = Path(os.path.abspath(path))
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            break
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise SyncError('sync_unsafe_path')
    return path


def skill_roots(values):
    if not isinstance(values, dict) or set(values) != set(TARGETS):
        raise SyncError('sync_config_invalid')
    roots = {}
    for target, value in values.items():
        if not isinstance(value, (str, Path)):
            raise SyncError('sync_config_invalid')
        path = Path(value)
        if not path.is_absolute():
            raise SyncError('sync_config_invalid')
        path = check_path(path).resolve()
        if path.exists() and not path.is_dir():
            raise SyncError('sync_unsafe_path')
        roots[target] = path
    left, right = roots.values()
    if left.is_relative_to(right) or right.is_relative_to(left):
        raise SyncError('sync_roots_conflict')
    for path in roots.values():
        path.mkdir(parents=True, exist_ok=True)
        check_path(path)
    return roots


def check_tree(directory):
    check_path(directory)
    pending = [directory]
    while pending:
        current = pending.pop()
        for entry in current.iterdir():
            check_path(entry)
            if entry.is_dir():
                pending.append(entry)


def read_marker(directory):
    check_path(directory)
    path = directory / MARKER
    try:
        check_path(path)
        if not path.is_file() or path.stat().st_size > 8192:
            return None
        value = json.loads(path.read_text(encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError, UnicodeError):
        return None
    return value if valid_marker(value) else None


def valid_marker(value, target=None):
    base = {'export_id', 'target', 'revision', 'adopted'}
    extended = base | {'name', 'directory', 'source_import_id', 'import_id', 'project_id'}
    if (not isinstance(value, dict) or set(value) not in (base, extended)
            or not isinstance(value['export_id'], str) or IDENTITY.fullmatch(value['export_id']) is None
            or not isinstance(value['target'], str) or value['target'] not in TARGETS
            or type(value['revision']) is not int or value['revision'] < 1 or type(value['adopted']) is not bool):
        return False
    if set(value) == extended and (not valid_name(value['name']) or not valid_directory(value['directory'])
            or not isinstance(value['project_id'], str) or IDENTITY.fullmatch(value['project_id']) is None
            or any(item is not None and (not isinstance(item, str) or IDENTITY.fullmatch(item) is None)
                for item in (value['source_import_id'], value['import_id']))
            or value['adopted'] and value['import_id'] is None
            or not value['adopted'] and value['source_import_id'] is None):
        return False
    return target is None or value['target'] == target


def owns(directory, marker, target):
    return (valid_marker(marker, target) and (directory.name.startswith('incremind-')
        or marker['adopted'] or marker.get('source_import_id') is not None))


def marker_name(directory, marker):
    return marker.get('name', directory.name)


def managed_directories(root, target):
    result, pending = [], [root]
    while pending:
        parent = pending.pop()
        for directory in sorted(parent.iterdir()):
            if directory.name.startswith('.incremind-sync-'):
                continue
            try:
                check_path(directory)
                if not directory.is_dir():
                    continue
                marker = read_marker(directory)
                if owns(directory, marker, target):
                    if ('directory' in marker and directory.relative_to(root) != Path(marker['directory'])):
                        raise SyncError('sync_managed_path_changed')
                    result.append((directory, marker))
                pending.append(directory)
            except SyncError as error:
                if error.code != 'sync_unsafe_path':
                    raise
    return result
