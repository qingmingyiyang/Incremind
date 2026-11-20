import shutil

from incremind_sync.files import synchronize
from incremind_sync.protocol import parse_manifest
from tests.memory_app.v2.test_skill_imports import sample
from tests.memory_app.v2.test_weekly_summary import weekly_env, confirm, publish
from tests.sync_client.test_adoptions import storage, handwritten, unchanged, ORIGINAL


def upload(env, target, name='review-method', raw=None):
    response = env.client.post('/api/v2/skill-imports', data={'target': target},
        files=[('files', ('nested/actual-folder/SKILL.md', raw or ORIGINAL.encode('utf-8'), 'text/markdown'))])
    assert response.status_code == 201
    return next(item for item in response.json()['items'] if item['target'] == target and item['name'] == name)


def sync(env, roots, state):
    response = env.client.get('/api/v2/skill-sync/manifest')
    assert response.status_code == 200
    manifest = parse_manifest(response.json())
    reports = synchronize(manifest, roots, state)
    acknowledged = env.client.post('/api/v2/skill-sync/reports', json={'items': reports})
    assert acknowledged.status_code == 200 and acknowledged.json()['accepted'] == len(reports)
    state.write('pending-reports.json', [])
    return manifest


def receipts(env):
    return {row.object_id: dict(row.payload) for row in env.records.list('v2_skill_publications')
        if row.payload.get('kind') == 'receipt'}


def prepare_imported_pair(env, roots, state, tmp_path):
    manual = handwritten(roots['codex'])
    reference = tmp_path / 'manual-reference'
    shutil.copytree(manual, reference)
    original = upload(env, 'codex')
    adopted = env.client.post('/api/v2/skill-imports/' + original['id'] + '/adoption',
        json={'expected_revision': original['revision']})
    assert adopted.status_code == 200
    draft = adopted.json()['export']
    path = '/api/v2/projects/' + draft['project_id'] + '/skill-exports/' + draft['id'] + '/publication'
    assert env.client.put(path, json={'expected_revision': draft['revision'], 'target': 'claude'}).status_code == 200
    manifest = sync(env, roots, state)
    assert {item.target for item in manifest.items} == {'codex', 'claude'}
    unchanged(manual, reference)
    assert (manual / '.incremind-managed').is_file()
    created = roots['claude'] / 'review-method'
    assert (created / 'SKILL.md').read_bytes() == ORIGINAL.encode('utf-8')
    return original, manual, reference, created


def test_disabling_codex_only_unmarks_that_side_and_preserves_claude(weekly_env, storage, tmp_path):
    from backend.memory_app.v2.external_agent_settings import external_agent_settings, replace_external_agent_settings
    env, (roots, state) = weekly_env, storage
    original, manual, reference, created = prepare_imported_pair(env, roots, state, tmp_path)
    retained = {path.name: path.read_bytes() for path in created.iterdir() if path.is_file()}
    actions = receipts(env)
    preferences = external_agent_settings(env.records)
    replace_external_agent_settings(env.records, {**{key: value for key, value in preferences.items() if key != 'revision'},
        'clients': {'codex': False, 'claude': True}}, expected_revision=preferences['revision'])
    manifest = sync(env, roots, state)
    assert {item.target for item in manifest.items} == {'claude'}
    assert manifest.adoptions == ()
    unchanged(manual, reference)
    assert not (manual / '.incremind-managed').exists()
    assert {path.name: path.read_bytes() for path in created.iterdir() if path.is_file()} == retained
    assert receipts(env) == actions
    assert env.records.read('v2_skill_imports', original['id']).payload['content'].encode('utf-8') == ORIGINAL.encode('utf-8')


def test_private_import_project_withdraws_managed_copy_and_only_unmarks_manual_copy(weekly_env, storage, tmp_path):
    from backend.memory_app.v2.privacy import set_private_project
    env, (roots, state) = weekly_env, storage
    original, manual, reference, created = prepare_imported_pair(env, roots, state, tmp_path)
    actions = receipts(env)
    set_private_project(env.records, original['project_id'], True, 0)
    manifest = sync(env, roots, state)
    assert manifest.items == manifest.adoptions == ()
    unchanged(manual, reference)
    assert not (manual / '.incremind-managed').exists() and not created.exists()
    assert receipts(env) == actions
    assert env.records.read('v2_skill_imports', original['id']).payload['content'].encode('utf-8') == ORIGINAL.encode('utf-8')


def test_private_cross_project_adoption_source_removes_only_its_bound_target(weekly_env, storage, tmp_path):
    from backend.memory_app.v2.privacy import set_private_project
    env, (roots, state) = weekly_env, storage
    method = confirm(env)
    exported = publish(env, method)
    manifest = env.client.get('/api/v2/skill-sync/manifest').json()
    name = manifest['items'][0]['name']
    raw = sample(name, 'Local original stays byte for byte.', crlf=True, bom=True)
    manual = handwritten(roots['claude'], content=raw.decode('utf-8'))
    reference = tmp_path / 'cross-project-reference'
    shutil.copytree(manual, reference)
    original = upload(env, 'claude', name, raw)
    assert original['project_id'] != 'alpha'
    bound = env.client.post('/api/v2/skill-imports/' + original['id'] + '/adoption', json={
        'expected_revision': original['revision'], 'export_id': exported['id'], 'expected_export_revision': exported['revision']})
    assert bound.status_code == 200 and bound.json()['export']['sources'] == exported['sources']
    before = sync(env, roots, state)
    assert {item.target for item in before.items} == {'codex', 'claude'}
    assert len(before.adoptions) == 1 and before.adoptions[0].target == 'claude'
    unchanged(manual, reference)
    codex = roots['codex'] / name
    retained = {path.name: path.read_bytes() for path in codex.iterdir() if path.is_file()}
    actions = receipts(env)
    set_private_project(env.records, original['project_id'], True, 0)
    after = sync(env, roots, state)
    assert {item.target for item in after.items} == {'codex'} and after.adoptions == ()
    unchanged(manual, reference)
    assert not (manual / '.incremind-managed').exists()
    assert {path.name: path.read_bytes() for path in codex.iterdir() if path.is_file()} == retained
    assert receipts(env) == actions
    assert env.records.read('recognitions', method['id']).revision == method['revision']
