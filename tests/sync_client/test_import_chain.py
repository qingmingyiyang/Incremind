from pathlib import Path

import httpx

from incremind_sync.cli import run
from incremind_sync.paths import MARKER
from tests.sync_client.usage_server import published_server


def skill_file(root, folder, name, body):
    directory = root / folder
    directory.mkdir(parents=True)
    content = f'\ufeff---\r\nname: {name}\r\ndescription: 交付前核对来源\r\n---\r\n{body}\r\n'.encode()
    path = directory / 'SKILL.md'
    path.write_bytes(content)
    return path, content


def import_side(client, root, target, samples):
    files = [('files', (path.relative_to(root).as_posix(), content, 'text/markdown')) for path, content in samples]
    with httpx.Client(trust_env=False) as uploader:
        response = uploader.post(client.server + '/api/v2/skill-imports', data={'target': target}, files=files,
            headers={'Authorization': 'Bearer ' + client.key, 'Origin': client.server})
    assert response.status_code == 201, response.status_code
    return response.json()


def test_import_adopt_cross_publish_and_withdraw_through_server_and_sync(tmp_path, monkeypatch):
    with published_server(tmp_path, monkeypatch, port=8156) as (state, client, records, own, method):
        from backend.security.user_context import user_context
        roots = {k: Path(v) for k, v in state.read('config.json')['roots'].items()}
        files = {target: [skill_file(root, 'same', 'same', '相同正文。'),
            skill_file(root, 'variant', 'variant', target),
            skill_file(root, target + '-only', target + '-only', '单边正文。')] for target, root in roots.items()}
        protected = roots['claude'] / 'variant' / 'AGENTS.md'
        protected.write_bytes(b'Handwritten project instructions.\r\n')
        with user_context(own):
            before = {name: len(records.list(name)) for name in ('workspace_items', 'recognitions', 'v2_skill_publications')}
        for target in ('codex', 'claude'):
            result = import_side(client, roots[target], target, files[target])
        assert result['counts'] == {'total': 4, 'duplicates': 1, 'conflicts': 1, 'single_side': 2}
        assert result['counts'] == client.request('/api/v2/skill-imports')['counts']
        with user_context(own):
            assert {name: len(records.list(name)) for name in before} == before
        source = next(row for row in result['items'] if row['name'] == 'codex-only')
        original, content = files['codex'][2]
        adopted = client.request('/api/v2/skill-imports/' + source['id'] + '/adoption', {'expected_revision': source['revision']})['export']
        run(state)
        assert original.read_bytes() == content
        assert {p.name for p in original.parent.iterdir()} == {'SKILL.md', MARKER}
        other = roots['claude'] / 'codex-only'
        assert not other.exists()
        publication = f"/api/v2/projects/{adopted['project_id']}/skill-exports/{adopted['id']}/publication"
        updated = client.request(publication, {'expected_revision': adopted['revision'], 'target': 'claude'}, method='PUT')
        run(state)
        assert (other / MARKER).is_file()
        assert (other / 'SKILL.md').read_bytes() == content
        client.request(publication, {'expected_revision': updated['revision']}, method='DELETE')
        run(state)
        assert {p.name for p in original.parent.iterdir()} == {'SKILL.md'}
        assert not other.exists()
        assert protected.read_bytes() == b'Handwritten project instructions.\r\n'
        for samples in files.values():
            for path, expected in samples:
                assert path.read_bytes() == expected

        variants = {row['target']: row for row in result['items'] if row['name'] == 'variant'}
        source, destination = variants['codex'], variants['claude']
        origin_path, origin_bytes = files['codex'][1]
        other_path, other_bytes = files['claude'][1]
        saved = client.request('/api/v2/skill-imports/' + source['id'] + '/adoption',
            {'expected_revision': source['revision']})['export']
        run(state)
        assert origin_path.read_bytes() == origin_bytes and other_path.read_bytes() == other_bytes
        publication = f"/api/v2/projects/{saved['project_id']}/skill-exports/{saved['id']}/publication"
        requested = client.request(publication, {'expected_revision': saved['revision'], 'target': 'claude'}, method='PUT')
        run(state)
        assert not (other_path.parent / MARKER).exists()
        assert other_path.read_bytes() == other_bytes
        weekly = client.request('/api/v2/weekly/summary')
        assert any(row['name'] == 'variant' and row['target'] == 'claude' for row in weekly['groups']['conflicts'])
        adopted = client.request('/api/v2/skill-imports/' + destination['id'] + '/adoption', {
            'expected_revision': destination['revision'], 'export_id': saved['id'],
            'expected_export_revision': requested['revision']})['export']
        assert adopted['id'] == saved['id']
        run(state)
        assert (other_path.parent / MARKER).is_file()
        assert other_path.read_bytes() == other_bytes
        run(state)
        assert other_path.read_bytes() == origin_bytes
        saved_imports = client.request('/api/v2/skill-imports')['items']
        assert next(row for row in saved_imports if row['id'] == destination['id'])['content'].encode() == other_bytes
        client.request(publication, {'expected_revision': adopted['revision']}, method='DELETE')
        run(state)
        assert not (origin_path.parent / MARKER).exists() and not (other_path.parent / MARKER).exists()
        assert protected.read_bytes() == b'Handwritten project instructions.\r\n'
