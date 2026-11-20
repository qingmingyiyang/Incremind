import filecmp
import json
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

from incremind_sync.errors import SyncError
from incremind_sync.files import synchronize
from incremind_sync.protocol import parse_manifest
from incremind_sync.state import LocalState


def item(*, target='codex', name='incremind-method', revision=1, export_id='export-one', text='样例方法'):
    return {'export_id': export_id, 'project_id': 'alpha', 'name': name, 'target': target,
        'revision': revision, 'content': f'---\nname: {name}\ndescription: 样例条件\n---\n\n{text}\n',
        'needs_update': False}


def manifest(items):
    return parse_manifest({'items': items, 'usage_enabled': False, 'adoptions': []})


@pytest.fixture
def storage(tmp_path):
    roots = {target: tmp_path / target / 'skills' for target in ('codex', 'claude')}
    for root in roots.values():
        root.mkdir(parents=True)
    return roots, LocalState(tmp_path / 'state')


def manual(root, name='handwritten'):
    directory = root / name
    directory.mkdir()
    (directory / 'SKILL.md').write_bytes(b'---\nname: handwritten\n---\n\nOriginal handwritten bytes.\r\n')
    (directory / 'notes.txt').write_bytes(bytes(range(128)))
    return directory


def unchanged(original, reference):
    assert sorted(path.name for path in original.iterdir()) == sorted(path.name for path in reference.iterdir())
    for path in reference.iterdir():
        assert filecmp.cmp(path, original / path.name, shallow=False)


def test_create_update_republish_withdraw_preserve_handwritten_skills(storage, tmp_path):
    roots, state = storage
    handwritten = manual(roots['codex'])
    reference = tmp_path / 'handwritten-reference'
    shutil.copytree(handwritten, reference)
    first = [item(target=target) for target in roots]
    reports = synchronize(manifest(first), roots, state)
    assert {(row['target'], row['result']) for row in reports} == {('codex', 'written'), ('claude', 'written')}
    for target in roots:
        directory = roots[target] / 'incremind-method'
        marker = json.loads((directory / '.incremind-managed').read_text(encoding='utf-8'))
        assert marker == {'export_id': 'export-one', 'target': target, 'revision': 1, 'adopted': False}
        assert (directory / 'SKILL.md').read_text(encoding='utf-8') == first[0]['content']
    updated = [item(target=target, revision=2, text='更新后的样例方法') for target in roots]
    synchronize(manifest(updated), roots, state)
    for target in roots:
        directory = roots[target] / 'incremind-method'
        assert json.loads((directory / '.incremind-managed').read_text(encoding='utf-8'))['revision'] == 2
        assert (directory / 'SKILL.md').read_text(encoding='utf-8') == updated[0]['content']
    replacement = [item(target=target, export_id='export-two', text='另一个导出的样例') for target in roots]
    synchronize(manifest(replacement), roots, state)
    for target in roots:
        directory = roots[target] / 'incremind-method'
        assert json.loads((directory / '.incremind-managed').read_text(encoding='utf-8'))['export_id'] == 'export-two'
        assert (directory / 'SKILL.md').read_text(encoding='utf-8') == replacement[0]['content']
    synchronize(manifest([]), roots, state)
    assert all(not (root / 'incremind-method').exists() for root in roots.values())
    unchanged(handwritten, reference)


def test_unmarked_collision_and_nonprefixed_name_stay_untouched(storage, tmp_path):
    roots, state = storage
    collision = manual(roots['codex'], 'incremind-method')
    reference = tmp_path / 'collision-reference'
    shutil.copytree(collision, reference)
    reports = synchronize(manifest([item(), item(target='claude', name='custom-method')]), roots, state)
    assert {row['result'] for row in reports} == {'conflict'}
    assert not (roots['claude'] / 'custom-method').exists()
    unchanged(collision, reference)


def test_withdrawing_adopted_directory_removes_only_marker(storage, tmp_path):
    roots, state = storage
    directory = manual(roots['codex'])
    reference = tmp_path / 'adopted-reference'
    shutil.copytree(directory, reference)
    (directory / '.incremind-managed').write_text(json.dumps({
        'export_id': 'export-one', 'target': 'codex', 'revision': 1, 'adopted': True}), encoding='utf-8')
    reports = synchronize(manifest([]), roots, state)
    assert reports[0]['result'] == 'removed'
    assert not (directory / '.incremind-managed').exists()
    unchanged(directory, reference)


@pytest.mark.parametrize('change', ['missing', 'target', 'name', 'revision', 'duplicate', 'content'])
def test_invalid_manifest_is_rejected_before_filesystem_changes(change):
    value = {'items': [item()], 'usage_enabled': False, 'adoptions': []}
    if change == 'missing':
        del value['items']
    elif change == 'target':
        value['items'][0]['target'] = 'unknown'
    elif change == 'name':
        value['items'][0]['name'] = '../handwritten'
    elif change == 'revision':
        value['items'][0]['revision'] = True
    elif change == 'duplicate':
        value['items'].append(dict(value['items'][0]))
    else:
        value['items'][0]['content'] = None
    with pytest.raises(SyncError, match='^sync_manifest_invalid$'):
        parse_manifest(value)


def test_invalid_marker_is_protected(storage, tmp_path):
    roots, state = storage
    directory = manual(roots['codex'], 'incremind-method')
    (directory / '.incremind-managed').write_text('{invalid', encoding='utf-8')
    reference = tmp_path / 'invalid-reference'
    shutil.copytree(directory, reference)
    reports = synchronize(manifest([item()]), roots, state)
    assert reports[0]['result'] == 'conflict'
    unchanged(directory, reference)


def test_real_windows_file_lock_keeps_complete_old_skill(storage, tmp_path):
    import ctypes
    from ctypes import wintypes

    roots, state = storage
    synchronize(manifest([item()]), roots, state)
    directory = roots['codex'] / 'incremind-method'
    reference = tmp_path / 'locked-reference'
    shutil.copytree(directory, reference)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.CreateFileW(str(directory / 'SKILL.md'), 0x80000000, 1, None, 3, 0x80, None)
    assert handle != wintypes.HANDLE(-1).value
    try:
        with pytest.raises(SyncError):
            synchronize(manifest([item(revision=2, text='新内容')]), roots, state)
        unchanged(directory, reference)
    finally:
        assert kernel.CloseHandle(handle)
    synchronize(manifest([item(revision=2, text='新内容')]), roots, state)
    assert json.loads((directory / '.incremind-managed').read_text(encoding='utf-8'))['revision'] == 2


def test_real_junction_root_is_rejected_and_target_is_preserved(tmp_path):
    import os
    import subprocess

    base = tmp_path
    root = base / ('reparse-' + uuid4().hex)
    target, link = root / 'target', root / 'junction'
    target.mkdir(parents=True)
    marker = target / 'preserved.txt'
    marker.write_bytes(b'Only this self-built target is used.')
    result = subprocess.run(['cmd.exe', '/c', 'mklink', '/J', str(link), str(target)],
        capture_output=True, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0
    try:
        roots = {'codex': link, 'claude': tmp_path / 'claude'}
        with pytest.raises(SyncError, match='^sync_unsafe_path$'):
            synchronize(manifest([item()]), roots, LocalState(tmp_path / 'state'))
        assert marker.read_bytes() == b'Only this self-built target is used.'
        assert list(target.iterdir()) == [marker]
    finally:
        assert root.is_relative_to(base) and root != base
        assert link.is_junction()
        os.rmdir(link)
        assert marker.is_file()
        shutil.rmtree(root)


@pytest.mark.parametrize('action', ['replace', 'remove', 'unmark'])
def test_damaged_journal_preserves_unmarked_residual_directories(storage, tmp_path, action):
    roots, state = storage
    token = uuid4().hex
    names = [f'.incremind-sync-{token}-stage', f'.incremind-sync-{token}-backup']
    for name in names:
        manual(roots['codex'], name)
    state.write('transaction.json', {'action': action, 'target': 'codex', 'name': 'incremind-method',
        'stage': names[0], 'backup': names[1], 'old_marker': None, 'new_marker': None})
    references = []
    for index, name in enumerate(names):
        reference = tmp_path / ('reference-' + str(index))
        shutil.copytree(roots['codex'] / name, reference)
        references.append(reference)
    with pytest.raises(SyncError, match='^sync_state_invalid$'):
        synchronize(manifest([]), roots, state)
    for name, reference in zip(names, references):
        unchanged(roots['codex'] / name, reference)


def test_valid_journal_cannot_clean_unmarked_stage(storage, tmp_path):
    roots, state = storage
    token = uuid4().hex
    name = f'.incremind-sync-{token}-stage'
    directory = manual(roots['codex'], name)
    reference = tmp_path / 'reference'
    shutil.copytree(directory, reference)
    state.write('transaction.json', {'action': 'replace', 'target': 'codex', 'name': 'incremind-method',
        'stage': name, 'backup': f'.incremind-sync-{token}-backup', 'old_marker': None,
        'new_marker': {'export_id': 'one', 'target': 'codex', 'revision': 1, 'adopted': False}})
    with pytest.raises(SyncError, match='^sync_recovery_conflict$'):
        synchronize(manifest([]), roots, state)
    unchanged(directory, reference)


@pytest.mark.parametrize('committed', [False, True])
def test_interrupted_directory_swap_recovers_complete_skill(storage, committed):
    roots, state = storage
    synchronize(manifest([item()]), roots, state)
    root, name = roots['codex'], 'incremind-method'
    directory = root / name
    old = json.loads((directory / '.incremind-managed').read_text(encoding='utf-8'))
    new = {**old, 'revision': 2}
    token = uuid4().hex
    stage, backup = root / f'.incremind-sync-{token}-stage', root / f'.incremind-sync-{token}-backup'
    stage.mkdir()
    (stage / '.incremind-managed').write_text(json.dumps(new), encoding='utf-8')
    current = item(revision=2, text='恢复后的完整方法')
    (stage / 'SKILL.md').write_bytes(current['content'].encode('utf-8'))
    state.write('transaction.json', {'action': 'replace', 'target': 'codex', 'name': name,
        'stage': stage.name, 'backup': backup.name, 'old_marker': old, 'new_marker': new})
    directory.rename(backup)
    if committed:
        stage.rename(directory)
    synchronize(manifest([current]), roots, state)
    assert (directory / 'SKILL.md').read_bytes() == current['content'].encode('utf-8')
    assert not stage.exists() and not backup.exists()
    assert state.read('transaction.json') is None
