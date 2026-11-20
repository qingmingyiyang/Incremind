import asyncio
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import sys
from threading import Thread
import time
from uuid import uuid4

from cryptography.fernet import Fernet
import httpx
import pytest
import uvicorn

from tests.memory_app.v2.test_server_product_composition import environment


def sample(name='review-method', body='Check sources before delivery.', *, crlf=False, bom=False):
    text = f'---\nname: {name}\ndescription: Before delivery\n---\n\n{body}\n'
    if crlf:
        text = text.replace('\n', '\r\n')
    return (b'\xef\xbb\xbf' if bom else b'') + text.encode('utf-8')


@pytest.fixture(scope='module')
def server(tmp_path_factory):
    root = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve() / ('i-' + uuid4().hex[:5])
    repository = Path(__file__).resolve().parents[3]
    assert root.is_relative_to(repository / 'work')
    with pytest.MonkeyPatch.context() as patch:
        for key in tuple(os.environ):
            if key.startswith(('CHRIPTMAS_DESKTOP_', 'CHRIPTMAS_WORKER_', 'CHRIPTMAS_RUNTIME_')):
                patch.delenv(key, raising=False)
        for key, value in environment(root, root).items():
            patch.setenv(key, value)
        for key, value in {'APPDATA': root / 'appdata', 'CODEX_HOME': root / 'codex',
                'CLAUDE_CONFIG_DIR': root / 'claude', 'PATH': root / 'bin'}.items():
            patch.setenv(key, str(value))
        patch.setenv('CHRIPTMAS_SERVER_MASTER_KEY', Fernet.generate_key().decode('ascii'))
        patch.setenv('LITELLM_LOCAL_MODEL_COST_MAP', 'True')
        from backend.memory_app.app import create_server_app
        from backend.shared.deployment import DeploymentLayout
        application = create_server_app(layout=DeploymentLayout('server', root / 'users/local-user', root), port=8151)
        audit = {'active': True, 'external': 0}

        def observe(event, arguments):
            if audit['active'] and event == 'socket.connect' and isinstance(arguments[1], tuple):
                if arguments[1][0] not in {'127.0.0.1', '::1', 'localhost'}:
                    audit['external'] += 1
                    raise RuntimeError('技能导入验收只允许本机连接')

        sys.addaudithook(observe)
        listener = socket.socket()
        listener.bind(('127.0.0.1', 8151))
        running = uvicorn.Server(uvicorn.Config(application, log_level='error', access_log=False, loop='asyncio'))
        thread = Thread(target=lambda: asyncio.run(running.serve(sockets=[listener])), daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 30
            while not running.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.05)
            assert running.started
            with httpx.Client(base_url='http://127.0.0.1:8151', headers={'Origin': 'http://127.0.0.1:8151'},
                    trust_env=False, timeout=60) as admin:
                issued = application.state.device_registry.issue_pairing(user_id='local-user', actor='install')
                paired = admin.post('/api/v2/devices/exchange', json={'code': issued['code'], 'name': '导入验收管理员'})
                assert paired.status_code == 201
                admin.headers['Authorization'] = 'Bearer ' + paired.json()['key']
                yield application, admin, application.state.device_registry.authenticate(paired.json()['key'])
        finally:
            running.should_exit = True
            thread.join(30)
            listener.close()
            audit['active'] = False
            assert not thread.is_alive() and audit['external'] == 0


@pytest.fixture
def user(server):
    from backend.memory_app.v2.external_agent_settings import replace_external_agent_settings
    from backend.security.user_context import authorize_user, user_context
    application, admin, actor = server
    created = admin.post('/api/v2/server/users', json={'name': '导入样例-' + uuid4().hex[:5]})
    assert created.status_code == 201
    user_id = created.json()['user_id']
    issued = application.state.device_registry.issue_pairing(user_id=user_id, actor=actor.device_id)
    with httpx.Client(base_url='http://127.0.0.1:8151', headers={'Origin': 'http://127.0.0.1:8151'},
            trust_env=False, timeout=60) as client:
        paired = client.post('/api/v2/devices/exchange', json={'code': issued['code'], 'name': '导入样例电脑'})
        assert paired.status_code == 201
        client.headers['Authorization'] = 'Bearer ' + paired.json()['key']
        assert client.get('/api/v2/settings').status_code == 200
        generation = client.get('/api/recognition/settings').json()['generation']
        assert client.put('/api/recognition/settings', json={'purpose': 'generation', 'allow_remote': False,
            'expected_revision': generation['revision']}).status_code == 200
        child = application.state.server_user_pool._children[user_id].application
        identity = application.state.device_registry.authenticate(paired.json()['key'])
        access = authorize_user(application.state.server_users, identity)

        @contextmanager
        def context():
            with user_context(access):
                yield child.state.recognition_records

        with context() as records:
            replace_external_agent_settings(records, {'allow_remote': True, 'include_profile': False,
                'daily_limit': 200, 'clients': {'codex': True, 'claude': True}}, expected_revision=0)
        yield client, context, child


def upload(client, target='codex', files=None):
    return client.post('/api/v2/skill-imports', data={'target': target},
        files=[('files', (path, raw, 'text/markdown')) for path, raw in (files or [('review-method/SKILL.md', sample())])])


def test_import_inventory_groups_and_original_bytes_without_intake_or_egress(user):
    client, context, _ = user
    with context() as records:
        before = {name: len(records.list(name)) for name in ('documents', 'workspace_items', 'recognitions',
            'recognition_candidates', 'v2_skill_publications')}
    response = upload(client, files=[('shared-method/SKILL.md', sample('shared-method', ' Same ')),
        ('different-method/SKILL.md', sample('different-method', 'First')),
        ('codex-only/SKILL.md', sample('codex-only', crlf=True, bom=True))])
    assert response.status_code == 201
    response = upload(client, 'claude', [('shared-method/SKILL.md', sample('shared-method', '\nSame\n')),
        ('different-method/SKILL.md', sample('different-method', 'Second')),
        ('claude-only/SKILL.md', sample('claude-only'))])
    assert response.status_code == 201
    listing = response.json()
    assert listing['counts'] == {'total': 4, 'duplicates': 1, 'conflicts': 1, 'single_side': 2}
    assert len(listing['items']) == 6
    raw = next(item for item in listing['items'] if item['name'] == 'codex-only')
    assert raw['content'].encode('utf-8') == sample('codex-only', crlf=True, bom=True)
    assert raw['size'] == len(sample('codex-only', crlf=True, bom=True))
    with context() as records:
        assert {name: len(records.list(name)) for name in before} == before
        assert records.read('v2_projects', listing['project_id']).payload['name'] == '工作方法'


def test_adoption_single_target_cross_publish_and_withdraw(user):
    client, _, _ = user
    imported = upload(client).json()['items'][0]
    adopted = client.post('/api/v2/skill-imports/' + imported['id'] + '/adoption',
        json={'expected_revision': imported['revision']})
    assert adopted.status_code == 200
    exported = adopted.json()['export']
    manifest = client.get('/api/v2/skill-sync/manifest').json()
    assert [item['target'] for item in manifest['items']] == ['codex']
    assert manifest['items'][0]['source_import_id'] == imported['id']
    assert manifest['items'][0]['content'] == imported['content']
    assert manifest['adoptions'] == [{'import_id': imported['id'], 'export_id': exported['id'], 'target': 'codex',
        'name': imported['name'], 'project_id': imported['project_id'], 'revision': 1,
        'relative_path': imported['relative_path'], 'original_content': imported['content']}]
    path = '/api/v2/projects/' + exported['project_id'] + '/skill-exports/' + exported['id'] + '/publication'
    cross = client.put(path, json={'expected_revision': exported['revision'], 'target': 'claude'})
    assert cross.status_code == 200
    manifest = client.get('/api/v2/skill-sync/manifest').json()
    assert {item['target'] for item in manifest['items']} == {'codex', 'claude'}
    other = upload(client, 'claude', [('actual-folder/SKILL.md', sample(body='Other original.'))]).json()
    other = next(item for item in other['items'] if item['target'] == 'claude')
    bound = client.post('/api/v2/skill-imports/' + other['id'] + '/adoption', json={
        'expected_revision': other['revision'], 'export_id': exported['id'], 'expected_export_revision': cross.json()['revision']})
    assert bound.status_code == 200 and bound.json()['export']['id'] == exported['id']
    manifest = client.get('/api/v2/skill-sync/manifest').json()
    instruction = next(item for item in manifest['adoptions'] if item['target'] == 'claude')
    assert instruction['original_content'] == other['content'] and instruction['relative_path'] == 'actual-folder/SKILL.md'
    assert client.request('DELETE', path, json={'expected_revision': bound.json()['export']['revision']}).status_code == 200
    assert client.get('/api/v2/skill-sync/manifest').json()['adoptions'] == []


@pytest.mark.parametrize('path,raw', [('../SKILL.md', sample()), ('folder/AGENTS.md', sample()),
    ('folder/CLAUDE.md', sample()), ('SKILL.md', sample()), ('folder/SKILL.md', b'\xff'),
    ('folder/SKILL.md', b'---\nname: sample\ndescription: !!python/object/apply:os.system [sample]\n---\nBody')],
    ids=['traversal', 'global_agents', 'global_claude', 'skill_root', 'invalid_utf8', 'unsafe_yaml'])
def test_invalid_upload_has_no_partial_import_or_publication(user, path, raw):
    client, context, _ = user
    response = upload(client, files=[(path, raw)])
    assert response.status_code == 400
    assert client.get('/api/v2/skill-imports').json()['items'] == []
    with context() as records:
        assert len(records.list('v2_skill_publications')) == 0


def test_windows_case_aliases_are_rejected_but_exact_path_can_be_reimported(user):
    client, context, _ = user
    response = upload(client, files=[('Foo/SKILL.md', sample()), ('foo/SKILL.md', sample())])
    assert response.status_code == 400
    assert client.get('/api/v2/skill-imports').json()['items'] == []
    first = upload(client, files=[('Foo/SKILL.md', sample(body='First snapshot.'))]).json()['items'][0]
    second = upload(client, files=[('Foo/SKILL.md', sample(body='Second snapshot.'))])
    assert second.status_code == 201 and second.json()['items'][0]['id'] != first['id']
    assert upload(client, files=[('foo/SKILL.md', sample())]).status_code == 400
    with context() as records:
        assert records.read('v2_skill_imports', first['id']).payload['content'] == first['content']


def test_write_origin_revision_and_private_import_project_are_checked(user):
    from backend.memory_app.v2.privacy import set_private_project
    client, context, _ = user
    request = client.build_request('POST', '/api/v2/skill-imports', data={'target': 'codex'},
        files=[('files', ('review-method/SKILL.md', sample(), 'text/markdown'))])
    del request.headers['Origin']
    assert client.send(request).status_code == 403
    imported = upload(client).json()['items'][0]
    path = '/api/v2/skill-imports/' + imported['id'] + '/adoption'
    assert client.post(path, json={'expected_revision': imported['revision'] + 1}).status_code == 409
    with context() as records:
        set_private_project(records, imported['project_id'], True, 0)
    assert client.post(path, json={'expected_revision': imported['revision']}).status_code == 409
    with context() as records:
        assert len(records.list('v2_skill_exports')) == 0
        assert len(records.list('v2_skill_publications')) == 0
        assert not any(row.payload.get('kind') in {'adoption', 'adoption_receipt'} for row in records.list('v2_skill_imports'))


def test_explicit_cross_project_binding_retains_recognition_sources_and_alias_report(user):
    from backend.memory_app.v2.projects import create_named_project
    from backend.recognition import WorkScope
    client, context, child = user
    with context() as records:
        project = create_named_project(records, '普通项目')
        scope = WorkScope('local-user', project)
        evidence = child.state.recognition_service.stage_experience(scope=scope, content='自行构造的方法依据。')
        proposed = child.state.recognition_service.propose(scope=scope, content='交付之前核对来源。',
            conditions=['交付之前'], source_experience_ids=[evidence])
    confirmed = client.post('/api/v2/library/insights/' + proposed.id + '/confirm',
        json={'project_id': project, 'expected_revision': proposed.revision})
    assert confirmed.status_code == 200
    method = confirmed.json()
    published = client.post('/api/v2/projects/' + project + '/skill-exports',
        json={'sources': [{'id': method['id'], 'revision': method['revision']}], 'publish': True})
    assert published.status_code == 200
    exported = published.json()
    manifest = client.get('/api/v2/skill-sync/manifest').json()
    name = manifest['items'][0]['name']
    imported = upload(client, 'claude', [('nested/Actual-folder/SKILL.md', sample(name, 'Original local method.'))]).json()['items'][0]
    assert imported['project_id'] != project
    candidate = imported['publications'][0]
    assert candidate['relation'] == 'candidate' and candidate['can_adopt'] and not candidate['can_revoke']
    assert candidate['publish_targets'] == [] and candidate['project_label'] == '普通项目'
    assert candidate['source_label'] == method['text']
    bound = client.post('/api/v2/skill-imports/' + imported['id'] + '/adoption', json={
        'expected_revision': imported['revision'], 'export_id': exported['id'], 'expected_export_revision': exported['revision']})
    assert bound.status_code == 200
    assert bound.json()['export']['sources'] == exported['sources']
    manifest = client.get('/api/v2/skill-sync/manifest').json()
    instruction = manifest['adoptions'][0]
    assert instruction['project_id'] == project and instruction['original_content'] == imported['content']
    assert all('source_import_id' not in item for item in manifest['items'])
    report = client.post('/api/v2/skill-sync/reports', json={'items': [{'name': name, 'target': 'claude',
        'revision': instruction['revision'], 'result': 'conflict', 'directory_names': ['nested/Actual-folder', 'unrelated']}]})
    assert report.status_code == 200 and report.json()['accepted'] == 1
    with context() as records:
        states = [row.payload for row in records.list('v2_skill_sync_states') if row.payload.get('kind') == 'report']
        assert states[0]['directory_names'] == ['nested/Actual-folder']
        receipts = [row.payload for row in records.list('v2_skill_publications') if row.payload.get('kind') == 'receipt']
        assert len(receipts) == 2 and all('source_type' not in receipt for receipt in receipts)
        assert all(receipt['sources'] == [{'id': method['id'], 'revision': method['revision']}] for receipt in receipts)
        proofs = [row.payload for row in records.list('v2_skill_imports') if row.payload.get('kind') == 'adoption_receipt']
        assert len(proofs) == 1 and proofs[0]['publication_receipt_id'] in {row.object_id for row in records.list('v2_skill_publications')}
    listing = client.get('/api/v2/skill-imports').json()['items'][0]
    assert {row['relation'] for row in listing['publications']} == {'adoption'}
    assert all(row['can_revoke'] for row in listing['publications'])


@pytest.mark.parametrize('first_dir,second_dir', [('actual', 'actual'), ('actual', 'actual/nested'),
    ('actual/nested', 'actual')], ids=['same_directory', 'nested_directory', 'parent_directory'])
def test_another_name_cannot_adopt_the_same_active_directory(user, first_dir, second_dir):
    client, _, _ = user
    first = upload(client, files=[(first_dir + '/SKILL.md', sample('first-method'))]).json()['items'][0]
    saved = client.post('/api/v2/skill-imports/' + first['id'] + '/adoption',
        json={'expected_revision': first['revision']})
    assert saved.status_code == 200
    second = upload(client, files=[(second_dir + '/SKILL.md', sample('second-method'))]).json()['items']
    second = next(item for item in second if item['name'] == 'second-method')
    assert not second['can_adopt']
    conflicting = client.post('/api/v2/skill-imports/' + second['id'] + '/adoption',
        json={'expected_revision': second['revision']})
    assert conflicting.status_code == 409
    manifest = client.get('/api/v2/skill-sync/manifest').json()
    assert [item['name'] for item in manifest['items']] == ['first-method']
    assert len(manifest['adoptions']) == 1


def test_legacy_draft_writes_cannot_change_import_provenance_or_generate(user):
    client, context, _ = user
    imported = upload(client).json()['items'][0]
    adopted = client.post('/api/v2/skill-imports/' + imported['id'] + '/adoption',
        json={'expected_revision': imported['revision']}).json()['export']
    path = '/api/v2/projects/' + adopted['project_id'] + '/skill-exports/' + adopted['id']
    with context() as records:
        before = [(row.object_id, dict(row.payload)) for row in records.list('v2_skill_publications')]
    document = {'name': 'legacy-method', 'description': 'Before delivery', 'trigger': 'Before delivery',
        'steps': [{'text': 'Check the sample.', 'sources': [1]}], 'validation': ['Check the sample.']}
    attempts = [('POST', path + '/regenerate', {'expected_revision': adopted['revision'], 'sources': [], 'key': 'legacy-probe'}),
        ('PATCH', path, {'expected_revision': adopted['revision'], 'document': document}),
        ('POST', path + '/review', {'expected_revision': adopted['revision']})]
    for method, endpoint, body in attempts:
        response = client.request(method, endpoint, json=body)
        assert response.status_code == 409 and response.json()['detail'] == 'skill_import_immutable'
    spoof = client.post('/api/v2/projects/' + adopted['project_id'] + '/skill-exports', json={
        'sources': [], 'document': document, 'document_origin': 'import', 'source_import_id': imported['id']})
    assert spoof.status_code == 400
    assert client.get(path).json() == adopted
    listing = client.get('/api/v2/projects/' + adopted['project_id'] + '/skill-exports')
    assert listing.status_code == 200 and listing.json()['items'][0]['document_origin'] == 'import'
    assert listing.json()['items'][0]['document']['content'] == imported['content']
    with context() as records:
        assert [(row.object_id, dict(row.payload)) for row in records.list('v2_skill_publications')] == before


def test_existing_adoption_cannot_move_the_same_publication_to_another_directory(user):
    client, context, _ = user
    original = upload(client, files=[('old-folder/SKILL.md', sample())]).json()['items'][0]
    saved = client.post('/api/v2/skill-imports/' + original['id'] + '/adoption',
        json={'expected_revision': original['revision']}).json()['export']
    listing = upload(client, files=[('new-folder/SKILL.md', sample())]).json()
    another = next(item for item in listing['items'] if item['relative_path'] == 'new-folder/SKILL.md')
    response = client.post('/api/v2/skill-imports/' + another['id'] + '/adoption', json={
        'expected_revision': another['revision'], 'export_id': saved['id'], 'expected_export_revision': saved['revision']})
    assert response.status_code == 409
    after = client.get('/api/v2/skill-imports').json()
    another = next(item for item in after['items'] if item['id'] == another['id'])
    assert not another['publications'][0]['can_adopt']
    assert client.get('/api/v2/skill-sync/manifest').json()['adoptions'][0]['relative_path'] == 'old-folder/SKILL.md'
    with context() as records:
        assert len([row for row in records.list('v2_skill_publications') if row.payload.get('kind') == 'receipt']) == 1


def test_sync_control_directory_names_are_rejected_before_import(user):
    client, context, _ = user
    for path in ('.incremind-managed/SKILL.md', '.INCREMIND-MANAGED/SKILL.md',
            '.incremind-sync-stage/SKILL.md', '.INCREMIND-SYNC-STAGE/SKILL.md',
            'nested/.incremind-sync-stage/SKILL.md'):
        assert upload(client, files=[(path, sample())]).status_code == 400
    assert client.get('/api/v2/skill-imports').json()['items'] == []
    with context() as records:
        assert not records.list('v2_skill_publications')
