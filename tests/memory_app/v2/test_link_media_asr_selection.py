import json
import sys
import asyncio
from threading import RLock

import pytest

from backend.api.deepseek_asr_provider import deepseek_asr_egress_manifest
from backend.api.tokenhub_asr_provider import freeze_workbench_asr_binding, tokenhub_egress_manifest
from backend.memory_app.model_config import ModelConfiguration
from backend.memory_app.rebuild_storage import build_rebuild_object_store
from backend.memory_app import workspace_audio, workspace_bilibili_media
from backend.memory_app.workspace_intake import WorkspaceIntake
from backend.memory_app.workspace_items import WorkspaceItems
from backend.memory_app.processing_lease import ProcessingLease
from backend.memory_app.v2.privacy import set_private_project
from backend.security.provider_egress import ProviderEgressPolicyStore
from backend.security.secrets import InMemorySecretStore
from core.product_core.cloud_asr_provider_settings import SaveCloudAsrProviderSettings, TOKENHUB_ASR_SECRET_REF
from core.product_core.local_asr_provider_settings import SaveLocalAsrProviderSettings
from core.storage_provider import SQLiteStructuredRecordStore


@pytest.mark.parametrize(('provider', 'method'), [
    ('local-faster-whisper', 'local_asr'), ('tokenhub-asr', 'hy_asr'), ('deepseek', 'deepseek_asr'),
])
def test_link_selection_matches_the_upload_binding(tmp_path, provider, method):
    root = tmp_path.resolve()
    store, _ = build_rebuild_object_store(root)
    secrets = InMemorySecretStore()
    models = ModelConfiguration(SQLiteStructuredRecordStore(root / 'records.sqlite3'), root, secrets)
    SaveCloudAsrProviderSettings(store, now='2026-11-19T00:00:00Z').execute(
        enabled=provider != 'local-faster-whisper', confirm_enable=True,
        provider_id='deepseek' if provider == 'deepseek' else 'tokenhub-asr')
    if provider == 'local-faster-whisper':
        SaveLocalAsrProviderSettings(store).execute(
            enabled=True, confirm_enable=True, command=(sys.executable, '--version'))
    elif provider == 'tokenhub-asr':
        secrets.set(TOKENHUB_ASR_SECRET_REF, 'onboarding-synthetic-credential')
        manifest = tokenhub_egress_manifest(root)
        ProviderEgressPolicyStore(root).grant(manifest, manifest_id=manifest.manifest_id, confirm=True)
    else:
        models.update('generation', {'base_url': 'https://api.deepseek.com', 'model': 'deepseek-flash',
            'api_key': 'onboarding-synthetic-credential', 'allow_remote': True, 'enabled': True,
            'expected_revision': 0})
        manifest = deepseek_asr_egress_manifest(root)
        ProviderEgressPolicyStore(root).grant(manifest, manifest_id=manifest.manifest_id, confirm=True)

    assert workspace_audio._media_asr_selection(root) == (provider, method)
    binding_id = freeze_workbench_asr_binding(runtime_root=root, object_store=store,
        job_id='link-run', source_id='source-link-run', project_id='default',
        secret_store=secrets, models=models)
    binding = store.read('workbench_asr_bindings', binding_id)
    assert binding['provider'] == provider
    assert binding['remote_processing'] is (provider != 'local-faster-whisper')
    assert 'onboarding-synthetic-credential' not in json.dumps(binding)


def test_bilibili_transcript_identifies_deepseek_and_keeps_timecodes():
    metadata = {'bvid': 'BV1xx411c7mD', 'page': 1, 'cid': 101, 'title': '合成视频'}
    source = workspace_bilibili_media._source_text(metadata,
        [{'start_seconds': 63.2, 'text': '自建的语音材料'}], method='deepseek_asr',
        canonical_url='https://www.bilibili.com/video/BV1xx411c7mD/')
    assert 'DeepSeek 语音转写' in source
    assert '[00:01:03] 自建的语音材料' in source


def test_cloud_switch_off_preserves_local_selection_for_links(tmp_path):
    store, _ = build_rebuild_object_store(tmp_path)
    SaveCloudAsrProviderSettings(store, now='2026-11-19T00:00:00Z').execute(
        enabled=False, confirm_enable=False, provider_id='deepseek')
    assert workspace_audio._media_asr_selection(tmp_path) == ('local-faster-whisper', 'local_asr')


@pytest.mark.parametrize('platform', ['bilibili', 'xiaohongshu'])
def test_private_link_does_not_require_asr_permission_before_platform_read(tmp_path, platform):
    root = tmp_path.resolve()
    store, _ = build_rebuild_object_store(root)
    SaveCloudAsrProviderSettings(store, now='2026-11-19T00:00:00Z').execute(
        enabled=True, confirm_enable=True, provider_id='deepseek')
    records = SQLiteStructuredRecordStore(root / 'records.sqlite3')
    models = ModelConfiguration(records, root, InMemorySecretStore())
    items = WorkspaceItems(records, ProcessingLease(records, 'workspace_items', 'link-instance'), RLock())
    owner = WorkspaceIntake(root, items, models)
    # 非平台域名会在本地 URL 检查终止，确保本测试不访问真实平台。
    item = items.create('default', 'link', '自建链接', '', platform=platform,
        url='https://example.test/video', media_request_url='https://example.test/video')
    set_private_project(records, 'default', True, 0)
    result = asyncio.run(owner.process(item['id'], {}))
    assert result['status'] == 'failed'
    assert result['error'] in {'unsupported_media_url', 'invalid_source'}
    assert result['draft'] is None
    stored = records.read('workspace_items', item['id']).payload
    assert stored['remote_processing_receipts'][-1]['asr']['model'] == 'deepseek-asr'
    assert store.list('workbench_asr_bindings') == ()
    assert store.list('cloud_asr_dispatches') == ()
    assert asyncio.run(items.retry(item['id'], {}))['status'] == 'staged'
    assert records.read('workspace_items', item['id']).payload['media_request_url'] == 'https://example.test/video'


@pytest.mark.parametrize('provider', ['local-faster-whisper', 'tokenhub-asr', 'deepseek'])
def test_unavailable_asr_configuration_stops_before_media_or_dispatch(tmp_path, provider):
    root = tmp_path.resolve()
    store, _ = build_rebuild_object_store(root)
    SaveCloudAsrProviderSettings(store, now='2026-11-19T00:00:00Z').execute(
        enabled=provider != 'local-faster-whisper', confirm_enable=True,
        provider_id='deepseek' if provider == 'deepseek' else 'tokenhub-asr')
    models = ModelConfiguration(SQLiteStructuredRecordStore(root / 'records.sqlite3'), root, InMemorySecretStore())
    with pytest.raises(ValueError, match='^asr_unavailable$'):
        workspace_audio._transcribe_output(root / 'not-downloaded.wav', root,
            'default', 'item-local', 'run-unavailable', expected_provider=provider, models=models)
    assert store.list('workbench_asr_bindings') == ()
    assert store.list('cloud_asr_dispatches') == ()
    assert store.list('audio_asset_refs') == ()
