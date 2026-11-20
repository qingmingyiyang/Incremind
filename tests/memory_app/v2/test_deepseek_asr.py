import json
import math
import os
import struct
import wave
from pathlib import Path
from shutil import copyfile
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


_ASR_PATH = "/api/rebuild/settings/cloud-asr-provider"
_KEY = "sk-ds3-DO-NOT-LEAK"
# 官方语音识别文档的响应样例。
_OFFICIAL_RESPONSE = '{"request_id": "...", "text": "上海今天天气怎么样？", "duration_ms": 3200}'


def _write_wav(path: Path, seconds: float, *, rate: int = 16000, channels: int = 1, tone: bool = True) -> Path:
    # 1 秒 440 Hz 正弦重复拼接；长音频用静音，保持合成快速。
    frames = round(seconds * rate)
    if tone:
        second = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate))) * channels
                          for i in range(rate))
        body = (second * math.ceil(seconds))[: frames * 2 * channels]
    else:
        body = b"\0\0" * channels * frames
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(body)
    return path


def _models(root: Path):
    from backend.memory_app.model_config import ModelConfiguration
    from backend.security.secrets import InMemorySecretStore
    from core.storage_provider import SQLiteStructuredRecordStore
    return ModelConfiguration(SQLiteStructuredRecordStore(root / "records.sqlite3"), root, InMemorySecretStore())


def _connect(models, base_url="https://api.deepseek.com", key=_KEY):
    current = models.records.read("recognition_model_config", "generation")
    models.update("generation", {"base_url": base_url, "model": "deepseek-flash", "api_key": key,
                                 "allow_remote": True, "enabled": True,
                                 "expected_revision": current.revision if current else 0})


@pytest.fixture
def root(tmp_path):
    return tmp_path.resolve()


@pytest.mark.parametrize(("payload", "expected"), [
    ({"provider": "openai", "base_url": "https://api.deepseek.com", "secret_ref": "recognition-a"}, "recognition-a"),
    ({"provider": "openai", "base_url": "https://api.deepseek.com/v1", "secret_ref": "recognition-b"}, "recognition-b"),
    ({"provider": "openai", "base_url": "https://example.test/v1", "secret_ref": "recognition-c"}, None),
    ({"provider": "openai", "base_url": "http://api.deepseek.com", "secret_ref": "recognition-d"}, None),
    ({"provider": "openai", "base_url": "https://api.deepseek.com"}, None),
    ({"provider": "openai", "base_url": "https://api.deepseek.com", "secret_ref": ""}, None),
    ({"provider": "anthropic", "base_url": "https://api.deepseek.com", "secret_ref": "recognition-e"}, None),
])
def test_generation_secret_ref_needs_personal_official_deepseek(payload, expected):
    from backend.shared.llm.deepseek_tools import generation_deepseek_secret_ref
    assert generation_deepseek_secret_ref(payload) == expected


@pytest.mark.parametrize(("seconds", "count"), [(30, 1), (119, 1), (121, 2), (600, 6)])
def test_chunk_plan_keeps_every_request_within_official_limits(root, seconds, count):
    from backend.api.deepseek_asr_provider import (DEEPSEEK_ASR_MAX_SECONDS, plan_deepseek_asr_chunks,
                                                   wav_duration_seconds)
    from backend.memory_app.workspace_audio import _split_workspace_wav_chunk
    from core.product_core.cloud_asr_provider_settings import DEEPSEEK_ASR_MAX_AUDIO_BYTES
    source = _write_wav(root / "source.wav", seconds, tone=seconds <= 121)
    total = wav_duration_seconds(source)
    plans = plan_deepseek_asr_chunks(total)
    assert total == seconds and len(plans) == count
    assert plans[0].start_seconds == 0 and plans[-1].end_seconds == total
    for previous, plan in zip(plans, plans[1:]):
        assert plan.start_seconds == previous.end_seconds - 5
    for plan in plans:
        chunk = source if count == 1 else Path(_split_workspace_wav_chunk(
            str(source), str(root / f"chunk-{plan.index}.wav"), plan.start_seconds, plan.end_seconds))
        assert wav_duration_seconds(chunk) == plan.end_seconds - plan.start_seconds <= DEEPSEEK_ASR_MAX_SECONDS
        assert chunk.stat().st_size <= DEEPSEEK_ASR_MAX_AUDIO_BYTES


def test_audio_is_converted_to_16k_mono_pcm(root):
    from backend.api.deepseek_asr_provider import wav_duration_seconds
    from backend.memory_app.workspace_audio import _cloud_audio_derivative
    source = _write_wav(root / "stereo.wav", 3, rate=44100, channels=2)
    converted, duration = _cloud_audio_derivative(source, root, "workspace-run-ds3")
    with wave.open(str(converted), "rb") as audio:
        assert (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) == (16000, 1, 2)
    assert abs(wav_duration_seconds(converted) - 3) < 0.05 and abs(duration - 3) < 0.05


def test_official_response_errors_and_billing_are_parsed_without_service_text():
    from backend.api.deepseek_asr_provider import (DeepSeekAsrError, billed_seconds, classify_asr_status,
                                                   parse_asr_response)
    result = parse_asr_response(_OFFICIAL_RESPONSE)
    assert (result.request_id, result.text, result.duration_ms) == ("...", "上海今天天气怎么样？", 3200)
    assert billed_seconds(result.duration_ms) == 4
    assert [billed_seconds(value) for value in (0, 1, 1000, 1001, 119000)] == [1, 1, 1, 2, 119]
    for body in ("not json", '{"text": "x", "duration_ms": 1}', '{"request_id": "r", "text": "x", "duration_ms": true}',
                 '{"error": {"message": "secret detail"}, "request_id": "r", "text": "", "duration_ms": 0}'):
        with pytest.raises(DeepSeekAsrError) as caught:
            parse_asr_response(body)
        assert str(caught.value) == "deepseek_asr_response_invalid"
    assert {status: classify_asr_status(status)[1] for status in (400, 401, 402, 403, 404, 413, 408, 429, 500, 502, 503, 504)} == {
        400: None, 401: None, 402: None, 403: None, 404: None, 413: None,
        408: "timeout", 429: "rate_limit", 500: None, 502: None, 503: "server", 504: None}


def test_core_settings_accept_deepseek_reject_unknown_and_keep_defaults(root):
    from backend.memory_app.rebuild_storage import build_rebuild_object_store
    from core.product_core.cloud_asr_provider_settings import (DEEPSEEK_ASR_ENDPOINT, TOKENHUB_ASR_ENDPOINT,
        CloudAsrProviderSettingsError, GetCloudAsrProviderSettings, SaveCloudAsrProviderSettings)
    store, _ = build_rebuild_object_store(root)
    assert GetCloudAsrProviderSettings(store).execute().provider_id == "tokenhub-asr"
    # 改版前写下的记录照常读作 Hy-ASR。
    store.write("cloud_asr_provider_settings", "tokenhub-hy-asr", {"schema_version": "1.0.0", "id": "tokenhub-hy-asr",
        "enabled": True, "timeout_seconds": 180.0}, expected_revision=None)
    legacy = GetCloudAsrProviderSettings(store).execute()
    assert (legacy.provider_id, legacy.endpoint, legacy.enabled) == ("tokenhub-asr", TOKENHUB_ASR_ENDPOINT, True)
    save = SaveCloudAsrProviderSettings(store, now="2026-11-14T00:00:00Z")
    chosen = save.execute(enabled=False, confirm_enable=False, provider_id="deepseek")
    assert (chosen.provider_id, chosen.endpoint, chosen.enabled) == ("deepseek", DEEPSEEK_ASR_ENDPOINT, False)
    kept = save.execute(enabled=True, confirm_enable=True)
    assert kept.provider_id == "deepseek" and kept.enabled is True
    with pytest.raises(CloudAsrProviderSettingsError):
        save.execute(enabled=True, confirm_enable=True, provider_id="whisper")
    assert GetCloudAsrProviderSettings(store).execute() == kept
    assert save.execute(enabled=True, confirm_enable=True, provider_id="tokenhub-asr").provider_id == "tokenhub-asr"


def test_settings_route_saves_deepseek_without_reading_back_any_key(root):
    from backend.api.routes.cloud_asr_settings import router
    from backend.security.secrets import InMemorySecretStore
    models = _models(root)
    app = FastAPI()
    app.state.container = SimpleNamespace(root_dir=root, secret_store=InMemorySecretStore())
    app.state.recognition_models = models
    app.include_router(router)
    client = TestClient(app)

    rejected = client.put(_ASR_PATH, json={"enabled": True, "confirm_enable": True, "provider_id": "whisper"})
    assert rejected.status_code == 400 and client.get(_ASR_PATH).json()["provider_id"] == "tokenhub-asr"
    saved = client.put(_ASR_PATH, json={"enabled": True, "confirm_enable": True, "provider_id": "deepseek"})
    assert saved.status_code == 200
    body = saved.json()
    assert (body["provider_id"], body["status"], body["has_api_key"]) == ("deepseek", "needs_api_key", False)
    assert body["egress_manifest"]["provider_id"] == "deepseek-asr"
    assert body["egress_manifest"]["endpoint"] == "https://api.deepseek.com/v1/tools/asr"

    _connect(models)
    connected = client.get(_ASR_PATH).json()
    assert (connected["status"], connected["has_api_key"]) == ("needs_consent", True)
    granted = client.post(f"{_ASR_PATH}/egress-consent", json={
        "manifest_id": connected["egress_manifest"]["manifest_id"], "confirm": True})
    assert granted.json()["status"] == "ready"
    revoked = client.delete(f"{_ASR_PATH}/egress-consent")
    assert revoked.json()["status"] == "needs_consent"
    for response in (saved, granted, revoked, client.get(_ASR_PATH)):
        assert _KEY not in response.text and "recognition-" not in response.text


def test_v2_settings_reads_back_deepseek_choice_without_key(root):
    from backend.api.routes.cloud_asr_settings import router
    app_root = Path(os.environ['CHRIPTMAS_APP_ROOT']).resolve(strict=True)
    work_root = Path(__file__).resolve().parents[3] / 'work'
    assert app_root.is_relative_to(work_root)
    config = app_root / 'config'
    config.mkdir(exist_ok=True)
    settings = config / 'settings.toml'
    if not settings.exists():
        copyfile(Path(__file__).resolve().parents[3] / 'config/settings.toml.example', settings)
    from backend.memory_app.app import create_app
    from backend.security.secrets import InMemorySecretStore
    runtime = (root / "runtime").resolve()
    legacy = FastAPI()
    legacy.state.container = SimpleNamespace(root_dir=runtime, secret_store=InMemorySecretStore())
    legacy.include_router(router)
    with TestClient(create_app(runtime_root=runtime, legacy_app=legacy)) as client:
        assert client.put("/api/recognition/settings", json={
            "purpose": "generation", "base_url": "https://api.deepseek.com", "model": "deepseek-flash",
            "api_key": _KEY, "allow_remote": True, "expected_revision": 0}).status_code == 200
        assert client.put(_ASR_PATH, json={"enabled": True, "confirm_enable": True,
                                           "provider_id": "deepseek"}).status_code == 200
        response = client.get("/api/v2/settings")
        asr = response.json()["model"]["asr"]
        assert (asr["provider_id"], asr["has_api_key"], asr["status"]) == ("deepseek", True, "needs_consent")
        assert _KEY not in response.text


def test_deepseek_transcription_without_official_connection_is_asr_unavailable(root):
    from backend.api.deepseek_asr_provider import deepseek_asr_egress_manifest
    from backend.api.tokenhub_asr_provider import freeze_workbench_asr_binding
    from backend.memory_app.rebuild_storage import build_rebuild_object_store
    from backend.memory_app.workspace_audio import _transcribe_output
    from backend.security.provider_egress import ProviderEgressPolicyStore
    from core.product_core.cloud_asr_provider_settings import SaveCloudAsrProviderSettings
    store, _ = build_rebuild_object_store(root)
    SaveCloudAsrProviderSettings(store, now="2026-11-14T00:00:00Z").execute(
        enabled=True, confirm_enable=True, provider_id="deepseek")
    manifest = deepseek_asr_egress_manifest(root)
    ProviderEgressPolicyStore(root).grant(manifest, manifest_id=manifest.manifest_id, confirm=True)
    audio = _write_wav(root / "voice.wav", 2)
    models = _models(root)

    def transcribe(run, used_models):
        with pytest.raises(ValueError) as caught:
            _transcribe_output(audio, root, "default", "item-ds3", run, models=used_models)
        assert str(caught.value) == "asr_unavailable"

    transcribe("workspace-run-none", None)
    transcribe("workspace-run-empty", models)
    _connect(models, base_url="https://example.test/v1")
    transcribe("workspace-run-other", models)
    assert store.list("workbench_asr_bindings") == () and store.list("cloud_asr_dispatches") == ()

    _connect(models)
    binding_id = freeze_workbench_asr_binding(runtime_root=root, object_store=store, job_id="workspace-run-ok",
        source_id="source-workspace-run-ok", project_id="default", models=models)
    binding = store.read("workbench_asr_bindings", binding_id)
    assert binding["provider"] == "deepseek" and binding["remote_processing"] is True
    assert binding["secret_ref"].startswith("recognition-") and _KEY not in json.dumps(binding)
    # 用途测试与旧工作台没有生成连接的读取入口，不得改走 Hy-ASR。
    with pytest.raises(ValueError):
        freeze_workbench_asr_binding(runtime_root=root, object_store=store, job_id="workbench-job",
            source_id="source-workbench", project_id="default")
    ProviderEgressPolicyStore(root).revoke("deepseek-asr")
    transcribe("workspace-run-revoked", models)


def test_deepseek_retry_recovers_first_audio_run_only_for_same_original(root):
    from backend.memory_app.workspace_audio import _audio_original_identity, _deepseek_audio_run
    from core.storage_provider import SQLiteStructuredRecordStore

    original = _write_wav(root / 'voice.wav', 2)
    identity = _audio_original_identity(original)
    database = root / 'records.sqlite3'
    store = SQLiteStructuredRecordStore(database)
    assert _deepseek_audio_run(store, 'default', 'item-a', 'workspace-run-first', identity) == 'workspace-run-first'
    reopened = SQLiteStructuredRecordStore(database)
    assert _deepseek_audio_run(reopened, 'default', 'item-a', 'workspace-run-retry', identity) == 'workspace-run-first'
    assert _deepseek_audio_run(reopened, 'other', 'item-a', 'workspace-run-retry', identity) == 'workspace-run-retry'
    _write_wav(original, 3)
    with pytest.raises(ValueError, match='audio_transcription_evidence_invalid'):
        _deepseek_audio_run(reopened, 'default', 'item-a', 'workspace-run-new', _audio_original_identity(original))


def test_deepseek_reads_completed_chunk_and_blocks_unknown_chunk_before_upload(root):
    from hashlib import sha256

    from backend.api.deepseek_asr_provider import (
        DeepSeekAsrError, DeepSeekChunkedAudioAssetTranscriber, deepseek_asr_egress_manifest,
    )
    from backend.api.tokenhub_asr_provider import freeze_workbench_asr_binding
    from backend.memory_app.rebuild_storage import build_rebuild_object_store
    from backend.memory_app.v2.policies import get
    from backend.memory_app.workspace_audio import _split_workspace_wav_chunk
    from backend.security.provider_egress import ProviderEgressPolicyStore
    from core.product_core.cloud_asr_provider_settings import SaveCloudAsrProviderSettings

    store, storage = build_rebuild_object_store(root)
    save = SaveCloudAsrProviderSettings(store, now='2026-11-14T00:00:00Z')
    save.execute(enabled=True, confirm_enable=True, provider_id='deepseek')
    models = _models(root)
    _connect(models)
    manifest = deepseek_asr_egress_manifest(root)
    ProviderEgressPolicyStore(root).grant(manifest, manifest_id=manifest.manifest_id, confirm=True)
    run = 'workspace-run-first'
    source, asset, execution = 'source-' + run, 'audio-asset-' + run, 'facts:workspace-audio/' + run
    binding_id = freeze_workbench_asr_binding(runtime_root=root, object_store=store, job_id=run,
                                               source_id=source, project_id='default', models=models)
    binding = store.read('workbench_asr_bindings', binding_id)
    audio = _write_wav(root / 'voice.wav', 121)
    store.write('audio_asset_refs', asset, {'source_id': source, 'path': str(audio), 'media_type': 'audio/wav',
                                           'status': 'available', 'source_type': 'audio'}, expected_revision=0)
    for index, start, end, state in ((0, 0.0, 119.0, 'completed'), (1, 114.0, 121.0, 'unknown')):
        dispatch_id = 'deepseek-asr-' + sha256(f'{execution}\0{binding_id}\0{asset}\0{index}'.encode()).hexdigest()
        output_id = f'media-output-transcript-deepseek-{asset}-{index:04d}'
        dispatch = {'id': dispatch_id, 'status': state, 'source_id': source, 'project_id': 'default',
                    'parent_audio_asset_id': asset, 'binding_id': binding_id, 'execution_ref': execution,
                    'provider': 'deepseek', 'provider_revision': binding['provider_revision'],
                    'secret_generation': binding['secret_generation'], 'egress_manifest_id': manifest.manifest_id,
                    'chunk_index': index, 'chunk_start_seconds': start, 'chunk_end_seconds': end, 'attempt_count': 1}
        if state == 'completed':
            dispatch.update(output_id=output_id, billed_seconds=119)
            store.write('media_processing_outputs', output_id, {
                'id': output_id, 'source_id': source, 'status': 'completed', 'text': '已转写的片段',
                'metadata': {'dispatch_ref': f'facts:cloud-asr-dispatch/{dispatch_id}', 'billed_seconds': 119},
            }, expected_revision=0)
        store.write('cloud_asr_dispatches', dispatch_id, dispatch, expected_revision=0)

    reopened, _ = build_rebuild_object_store(root)
    transcriber = DeepSeekChunkedAudioAssetTranscriber(root, reopened, namespace_id=storage.namespace_id, models=models,
        chunk_splitter=_split_workspace_wav_chunk, retry_policy=get('retry'), validate_wire=lambda: original_is_current(audio))
    with pytest.raises(DeepSeekAsrError, match='deepseek_asr_replay_unsafe'):
        transcriber.execute(audio_asset_id=asset, execution_ref=execution, binding_id=binding_id)
    assert not list(root.glob('voice.deepseek-*.wav'))
    assert sorted(row['attempt_count'] for row in reopened.list('cloud_asr_dispatches')) == [1, 1]
    assert len(reopened.list('media_processing_outputs')) == 1
    save.execute(enabled=True, confirm_enable=True, provider_id='deepseek')
    with pytest.raises(DeepSeekAsrError, match='deepseek_asr_settings_changed'):
        transcriber.execute(audio_asset_id=asset, execution_ref=execution, binding_id=binding_id)


def original_is_current(path):
    assert path.is_file()
