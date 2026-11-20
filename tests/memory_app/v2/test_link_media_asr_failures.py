import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.deepseek_asr_provider import DeepSeekAsrError, classify_asr_status
from backend.api.tokenhub_asr_provider import TokenHubAsrError
from backend.memory_app import workspace_audio
from backend.memory_app.v2.jobs import install_job_routes
from backend.recognition import RecognitionService
from core.product_core.audio_asset_transcriber import AudioAssetTranscriptionResult
from core.storage_provider import SQLiteStructuredRecordStore


@pytest.mark.parametrize(('status', 'expected'), [
    (401, 'media_asr_credentials_rejected'), (403, 'media_asr_access_denied'),
])
@pytest.mark.parametrize('provider', ['deepseek', 'tokenhub-asr'])
def test_only_native_provider_rejections_get_fixed_media_reasons(provider, status, expected):
    error = (DeepSeekAsrError(*classify_asr_status(status)) if provider == 'deepseek'
        else TokenHubAsrError(f'Hy-ASR request failed with status {status}'))
    assert workspace_audio._linked_media_asr_error(error) == expected


@pytest.mark.parametrize('error', [
    ValueError('deepseek_asr_unauthorized'),
    ValueError('Hy-ASR request failed with status 401'),
    TokenHubAsrError('Hy-ASR request failed with status 401; private provider text'),
    TokenHubAsrError('private provider text: Hy-ASR request failed with status 403'),
    TokenHubAsrError('Hy-ASR request failed with status 402'),
    DeepSeekAsrError(*classify_asr_status(402)),
    DeepSeekAsrError(*classify_asr_status(503)),
])
def test_other_errors_keep_the_existing_media_failure_category(error):
    assert workspace_audio._linked_media_asr_error(error) is None


@pytest.mark.parametrize(('provider', 'error', 'expected'), [
    (None, 'local_asr_model_unavailable', 'audio_transcription_failed'),
    ('deepseek', 'local_asr_model_unavailable', 'audio_transcription_failed'),
    ('tokenhub-asr', 'local_asr_model_unavailable', 'audio_transcription_failed'),
    ('local-faster-whisper', 'local_asr_model_unavailable', 'asr_unavailable'),
    ('local-faster-whisper', 'audio asset transcription failed', 'audio_transcription_failed'),
])
def test_local_model_reason_is_configuration_only_for_linked_local_asr(provider, error, expected):
    result = AudioAssetTranscriptionResult(status='failed', job_id='sample-job', output_id='sample-output',
        source_id='sample-source', audio_asset_id='sample-audio', provider='workbench-local-faster-whisper',
        language=None, segment_count=0, char_count=0, output_preview=None, starts_summary=False,
        creates_memory_candidate=False, publishes_memory=False, error=error)
    assert workspace_audio._asr_result_error(result, provider) == expected


@pytest.mark.parametrize('linked_turn', [False, True])
@pytest.mark.parametrize(('code', 'expected'), [
    ('media_asr_credentials_rejected', 'media_asr_credentials_rejected'),
    ('media_asr_access_denied', 'media_asr_access_denied'),
    ('private provider text', 'processing_failed'),
])
def test_real_job_projection_keeps_only_fixed_media_reasons(tmp_path, code, expected, linked_turn):
    records = SQLiteStructuredRecordStore(tmp_path / 'records.sqlite3')
    with records.begin() as tx:
        tx.put('workspace_items', 'sample-item', {'id': 'sample-item', 'project_id': 'default',
            'input_kind': 'link', 'title': '自建视频', 'status': 'failed', 'error': code,
            'created_at': '2026-11-19T00:00:00Z'}, expected_revision=0)
        if linked_turn:
            tx.put('v2_threads', 'sample-thread', {'project_id': 'default'}, expected_revision=0)
            tx.put('v2_turns', 'sample-turn', {'project_id': 'default', 'thread_id': 'sample-thread',
                'item_id': 'sample-item', 'intent': 'remember',
                'receipt': {'remember': {'item_id': 'sample-item', 'state': 'failed'}},
                'created_at': '2026-11-19T00:00:00Z'}, expected_revision=0)
            tx.put('v2_workbench_item_states', 'sample-turn', {'project_id': 'default',
                'thread_id': 'sample-thread', 'item_id': 'sample-item', 'turn_id': 'sample-turn',
                'state': 'failed', 'error': code, 'updated_at': '2026-11-19T00:00:00Z'}, expected_revision=0)
        tx.commit()
    app = FastAPI()
    install_job_routes(app, records=records, service=RecognitionService(records))
    with TestClient(app) as client:
        response = client.get('/api/v2/jobs')
    assert response.status_code == 200
    item, = response.json()['items']
    assert item['state'] == 'failed'
    assert item['error'] == expected
