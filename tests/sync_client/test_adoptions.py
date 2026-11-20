import filecmp
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4

import pytest

from incremind_sync.errors import SyncError
from incremind_sync.files import synchronize
from incremind_sync.protocol import parse_manifest
from incremind_sync.state import LocalState
from incremind_sync.uses import _managed


ORIGINAL = '\ufeff---\r\nname: review-method\r\ndescription: 本地样例\r\n---\r\n\r\n保留这份手写内容。  \r\n'
PUBLISHED = '---\nname: review-method\ndescription: 已审阅的样例\n---\n\n明确接管后的发布内容。\n'


def item(*, target='codex', revision=1, imported=True):
    result = {'export_id': 'export-one', 'project_id': 'alpha', 'name': 'review-method',
        'target': target, 'revision': revision, 'content': PUBLISHED, 'needs_update': False}
    if imported:
        result['source_import_id'] = 'import-source'
    return result


def adoption(*, target='codex', revision=1, path='nested/actual-folder/SKILL.md', content=ORIGINAL):
    return {'import_id': 'import-' + target, 'export_id': 'export-one', 'project_id': 'alpha',
        'name': 'review-method', 'target': target, 'revision': revision,
        'relative_path': path, 'original_content': content}


def manifest(items=(), adoptions=()):
    return parse_manifest({'items': list(items), 'usage_enabled': False, 'adoptions': list(adoptions)})


@pytest.fixture
def storage(tmp_path):
    roots = {target: tmp_path / target / 'skills' for target in ('codex', 'claude')}
    for root in roots.values():
        root.mkdir(parents=True)
    return roots, LocalState(tmp_path / 'state')


def handwritten(root, path='nested/actual-folder', content=ORIGINAL):
    directory = root / path
    directory.mkdir(parents=True)
    (directory / 'SKILL.md').write_bytes(content.encode('utf-8'))
    (directory / 'notes.txt').write_bytes(b'Keep notes byte for byte.\r\n')
    (directory / 'references').mkdir()
    (directory / 'references' / 'example.txt').write_bytes(bytes(range(128)))
    return directory


def unchanged(directory, reference):
    files = {path.relative_to(reference) for path in reference.rglob('*') if path.is_file()}
    assert {path.relative_to(directory) for path in directory.rglob('*')
        if path.is_file() and path.name != '.incremind-managed'} == files
    for relative in files:
        assert filecmp.cmp(directory / relative, reference / relative, shallow=False)


def test_first_adoption_preserves_raw_bytes_and_only_adds_marker(storage, tmp_path):
    roots, state = storage
    directory = handwritten(roots['codex'])
    reference = tmp_path / 'original-reference'
    shutil.copytree(directory, reference)
    reports = synchronize(manifest([item()], [adoption()]), roots, state)
    unchanged(directory, reference)
    marker = json.loads((directory / '.incremind-managed').read_text(encoding='utf-8'))
    assert marker['adopted'] is True and marker['export_id'] == 'export-one'
    assert reports == [{'name': 'review-method', 'target': 'codex', 'revision': 1,
        'result': 'written', 'directory_names': ['nested/actual-folder']}]
    assert not (roots['codex'] / 'review-method').exists()


def test_subsequent_update_and_withdraw_use_actual_directory(storage, tmp_path):
    roots, state = storage
    directory = handwritten(roots['codex'])
    source = manifest([item()], [adoption()])
    synchronize(source, roots, state)
    synchronize(source, roots, state)
    assert (directory / 'SKILL.md').read_bytes() == PUBLISHED.encode('utf-8')
    reference = tmp_path / 'updated-reference'
    shutil.copytree(directory, reference, ignore=shutil.ignore_patterns('.incremind-managed'))
    assert _managed(source, roots, 'codex') == {os.path.normcase(os.path.abspath(directory)): 'review-method'}
    reports = synchronize(manifest(), roots, state)
    unchanged(directory, reference)
    assert not (directory / '.incremind-managed').exists()
    assert reports == [{'name': 'review-method', 'target': 'codex', 'revision': 1,
        'result': 'removed', 'directory_names': ['nested/actual-folder']}]


def test_cross_target_creation_and_adopted_withdraw_have_separate_lifetimes(storage, tmp_path):
    roots, state = storage
    original = handwritten(roots['codex'])
    reference = tmp_path / 'reference'
    shutil.copytree(original, reference)
    source = manifest([item(), item(target='claude')], [adoption()])
    synchronize(source, roots, state)
    created = roots['claude'] / 'review-method'
    assert (created / 'SKILL.md').read_bytes() == PUBLISHED.encode('utf-8')
    assert json.loads((created / '.incremind-managed').read_text(encoding='utf-8'))['adopted'] is False
    synchronize(manifest(), roots, state)
    unchanged(original, reference)
    assert not created.exists() and not (original / '.incremind-managed').exists()


def test_existing_other_target_requires_its_own_explicit_adoption(storage, tmp_path):
    roots, state = storage
    directory = handwritten(roots['claude'], 'review-method')
    reference = tmp_path / 'reference'
    shutil.copytree(directory, reference)
    reports = synchronize(manifest([item(target='claude')]), roots, state)
    assert reports[0]['result'] == 'conflict'
    unchanged(directory, reference)
    assert not (directory / '.incremind-managed').exists()
    synchronize(manifest([item(target='claude')], [adoption(target='claude', path='review-method/SKILL.md')]), roots, state)
    unchanged(directory, reference)
    assert (directory / '.incremind-managed').is_file()


def test_changed_import_proof_and_invalid_marker_preserve_handwritten_directory(storage, tmp_path):
    roots, state = storage
    directory = handwritten(roots['codex'], content=ORIGINAL + '本机修改')
    reference = tmp_path / 'reference'
    shutil.copytree(directory, reference)
    reports = synchronize(manifest([item()], [adoption()]), roots, state)
    assert reports[0]['result'] == 'conflict'
    unchanged(directory, reference)
    assert not (directory / '.incremind-managed').exists()
    (directory / '.incremind-managed').write_bytes(b'{invalid')
    reports = synchronize(manifest([item()], [adoption(content=ORIGINAL + '本机修改')]), roots, state)
    assert reports[0]['result'] == 'conflict'
    assert (directory / '.incremind-managed').read_bytes() == b'{invalid'
    unchanged(directory, reference)


def test_adopted_directory_rejects_other_export_even_with_identical_name(storage, tmp_path):
    roots, state = storage
    directory = handwritten(roots['codex'])
    synchronize(manifest([item()], [adoption()]), roots, state)
    before = (directory / '.incremind-managed').read_bytes()
    other, directive = item(), adoption()
    other['export_id'] = directive['export_id'] = 'export-other'
    reports = synchronize(manifest([other], [directive]), roots, state)
    assert reports[0]['result'] == 'conflict'
    assert (directory / '.incremind-managed').read_bytes() == before
    assert (directory / 'SKILL.md').read_bytes() == ORIGINAL.encode('utf-8')


@pytest.mark.parametrize('path', ['SKILL.md', '../outside/SKILL.md', 'folder/../other/SKILL.md',
    '/absolute/SKILL.md', 'D:/outside/SKILL.md', 'folder\\SKILL.md', 'CON/SKILL.md',
    'folder./SKILL.md', 'folder:stream/SKILL.md', 'folder/AGENTS.md', 'folder-\ud800/SKILL.md',
    'nested/.INCREMIND-MANAGED/SKILL.md', '.INCREMIND-SYNC-example/SKILL.md'])
def test_manifest_rejects_unsafe_adoption_paths(path):
    with pytest.raises(SyncError, match='^sync_manifest_invalid$'):
        manifest([item()], [adoption(path=path)])


@pytest.mark.parametrize('change', ['duplicate', 'owner', 'revision', 'encoding', 'unknown'])
def test_manifest_validates_complete_adoption_contract(change):
    directives = [adoption()]
    if change == 'duplicate':
        directives.append(adoption())
    elif change == 'owner':
        directives[0]['project_id'] = 'other-project'
    elif change == 'revision':
        directives[0]['revision'] = 2
    elif change == 'encoding':
        directives[0]['original_content'] = '\ud800'
    else:
        directives[0]['extra'] = 'unknown'
    with pytest.raises(SyncError, match='^sync_manifest_invalid$'):
        manifest([item()], directives)


def test_case_alias_and_ancestor_destinations_are_rejected_before_writes(storage):
    roots, state = storage
    left, right = item(), item()
    right['name'], right['export_id'] = 'other-method', 'export-other'
    first, second = adoption(path='Folder/SKILL.md'), adoption(path='folder/SKILL.md')
    second['name'], second['export_id'] = right['name'], right['export_id']
    with pytest.raises(SyncError, match='^sync_manifest_invalid$'):
        synchronize(manifest([left, right], [first, second]), roots, state)
    second['relative_path'] = 'Folder/child/SKILL.md'
    with pytest.raises(SyncError, match='^sync_manifest_invalid$'):
        synchronize(manifest([left, right], [first, second]), roots, state)
    assert not state.root.exists()
    assert all(list(root.iterdir()) == [] for root in roots.values())


def test_junction_adoption_never_writes_target(storage, tmp_path):
    roots, state = storage
    directory = handwritten(tmp_path, 'outside')
    link = roots['codex'] / 'linked'
    result = subprocess.run(['cmd.exe', '/c', 'mklink', '/J', str(link), str(directory)],
        capture_output=True, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0
    try:
        reports = synchronize(manifest([item()], [adoption(path='linked/SKILL.md')]), roots, state)
        assert reports[0]['result'] == 'conflict'
        assert not (directory / '.incremind-managed').exists()
        assert (directory / 'SKILL.md').read_bytes() == ORIGINAL.encode('utf-8')
    finally:
        assert link.is_junction() and link.parent == roots['codex']
        os.rmdir(link)


def test_nested_interrupted_update_recovers_actual_owned_path(storage):
    roots, state = storage
    directory = handwritten(roots['codex'])
    synchronize(manifest([item()], [adoption()]), roots, state)
    old = json.loads((directory / '.incremind-managed').read_text(encoding='utf-8'))
    new = {**old, 'revision': 2}
    token = uuid4().hex
    stage = directory.parent / f'.incremind-sync-{token}-stage'
    backup = directory.parent / f'.incremind-sync-{token}-backup'
    shutil.copytree(directory, stage)
    (stage / '.incremind-managed').write_text(json.dumps(new), encoding='utf-8')
    (stage / 'SKILL.md').write_bytes(PUBLISHED.encode('utf-8'))
    state.write('transaction.json', {'action': 'replace', 'target': 'codex', 'name': 'review-method',
        'directory': 'nested/actual-folder', 'stage': stage.name, 'backup': backup.name,
        'old_marker': old, 'new_marker': new})
    directory.rename(backup)
    synchronize(manifest([item(revision=2)], [adoption(revision=2)]), roots, state)
    assert (directory / 'SKILL.md').read_bytes() == PUBLISHED.encode('utf-8')
    assert (directory / 'notes.txt').read_bytes() == b'Keep notes byte for byte.\r\n'
    assert not stage.exists() and not backup.exists()
    assert state.read('transaction.json') is None


def test_legacy_adopted_marker_remains_compatible_with_imported_publication(storage):
    roots, state = storage
    directory = handwritten(roots['codex'], 'review-method')
    marker = {'export_id': 'export-one', 'target': 'codex', 'revision': 1, 'adopted': True}
    (directory / '.incremind-managed').write_text(json.dumps(marker), encoding='utf-8')
    synchronize(manifest([item()]), roots, state)
    assert (directory / 'SKILL.md').read_bytes() == PUBLISHED.encode('utf-8')
    assert json.loads((directory / '.incremind-managed').read_text(encoding='utf-8')) == marker
    synchronize(manifest(), roots, state)
    assert directory.is_dir() and not (directory / '.incremind-managed').exists()


def test_nested_managed_owners_are_rejected_before_any_withdrawal(storage):
    roots, state = storage
    parent = handwritten(roots['codex'], 'incremind-parent')
    child = handwritten(parent, 'incremind-child')
    for directory in (parent, child):
        (directory / '.incremind-managed').write_text(json.dumps({'export_id': directory.name,
            'target': 'codex', 'revision': 1, 'adopted': False}), encoding='utf-8')
    with pytest.raises(SyncError, match='^sync_managed_path_conflict$'):
        synchronize(manifest(), roots, state)
    assert (parent / 'SKILL.md').read_bytes() == ORIGINAL.encode('utf-8')
    assert (child / 'SKILL.md').read_bytes() == ORIGINAL.encode('utf-8')


def test_duplicate_managed_name_is_preserved_and_reported_as_conflict(storage):
    roots, state = storage
    first = handwritten(roots['codex'])
    synchronize(manifest([item()], [adoption()]), roots, state)
    second = roots['codex'] / 'another-folder'
    shutil.copytree(first, second)
    marker = json.loads((second / '.incremind-managed').read_text(encoding='utf-8'))
    marker['directory'] = 'another-folder'
    (second / '.incremind-managed').write_text(json.dumps(marker), encoding='utf-8')
    reports = synchronize(manifest([item()]), roots, state)
    assert reports[0]['result'] == 'conflict'
    assert (first / 'SKILL.md').read_bytes() == (second / 'SKILL.md').read_bytes() == ORIGINAL.encode('utf-8')


def test_adoption_read_lease_blocks_real_concurrent_file_changes(storage):
    from incremind_sync.paths import read_locked_skill

    roots, _state = storage
    path = handwritten(roots['codex']) / 'SKILL.md'
    command = [sys.executable, '-c', 'from pathlib import Path; import sys; Path(sys.argv[1]).write_bytes(b"changed")', str(path)]
    with read_locked_skill(path) as source:
        assert source.read() == ORIGINAL.encode('utf-8')
        result = subprocess.run(command, capture_output=True, timeout=15)
        assert result.returncode != 0 and b'PermissionError' in result.stderr
        assert path.read_bytes() == ORIGINAL.encode('utf-8')
    result = subprocess.run(command, capture_output=True, timeout=15)
    assert result.returncode == 0 and path.read_bytes() == b'changed'


def test_case_variant_adoption_records_actual_directory(storage):
    roots, state = storage
    directory = handwritten(roots['codex'])
    synchronize(manifest([item()], [adoption(path='NeStEd/ACTUAL-FOLDER/SKILL.md')]), roots, state)
    marker = json.loads((directory / '.incremind-managed').read_text(encoding='utf-8'))
    assert marker['directory'] == 'nested/actual-folder'
    synchronize(manifest([item()]), roots, state)
    assert (directory / 'SKILL.md').read_bytes() == PUBLISHED.encode('utf-8')


def test_interrupted_unmark_rejects_changed_marker(storage):
    roots, state = storage
    directory = handwritten(roots['codex'])
    synchronize(manifest([item()], [adoption()]), roots, state)
    marker_path = directory / '.incremind-managed'
    marker = json.loads(marker_path.read_text(encoding='utf-8'))
    state.write('transaction.json', {'action': 'unmark', 'target': 'codex', 'name': 'review-method',
        'directory': 'nested/actual-folder', 'stage': None, 'backup': None, 'old_marker': marker, 'new_marker': None})
    marker_path.write_bytes(b'{changed-marker')
    with pytest.raises(SyncError, match='^sync_recovery_conflict$'):
        synchronize(manifest(), roots, state)
    assert marker_path.read_bytes() == b'{changed-marker'
    assert state.read('transaction.json') is not None


def test_new_adoption_path_cannot_create_second_owner_for_same_publication(storage):
    roots, state = storage
    original = handwritten(roots['codex'])
    synchronize(manifest([item()], [adoption()]), roots, state)
    other = handwritten(roots['codex'], 'other-folder')
    reports = synchronize(manifest([item()], [adoption(path='other-folder/SKILL.md')]), roots, state)
    assert reports[0]['result'] == 'conflict'
    assert not (other / '.incremind-managed').exists()
    assert (original / 'SKILL.md').read_bytes() == (other / 'SKILL.md').read_bytes() == ORIGINAL.encode('utf-8')


def test_extended_marker_keeps_valid_multibyte_directory_metadata(storage):
    from incremind_sync.paths import read_marker

    roots, state = storage
    directory = handwritten(roots['codex'])
    synchronize(manifest([item()], [adoption()]), roots, state)
    path = directory / '.incremind-managed'
    marker = json.loads(path.read_text(encoding='utf-8'))
    marker['directory'] = '/'.join(['\U0001f43b' * 127] * 7)
    for key in ('export_id', 'project_id', 'import_id', 'source_import_id'):
        marker[key] = 'a' * 128
    path.write_text(json.dumps(marker, ensure_ascii=False), encoding='utf-8')
    assert path.stat().st_size > 4096
    assert read_marker(directory) == marker
