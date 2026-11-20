from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .ports import ObjectStorePort


TOKENHUB_ASR_PROVIDER_ID = "tokenhub-asr"
TOKENHUB_ASR_PROVIDER_NAME = "tencent-tokenhub-hy-asr"
TOKENHUB_ASR_MODEL = "hy-asr-3.0-preview"
TOKENHUB_ASR_ENDPOINT = "https://tokenhub.tencentmaas.com/v1/wand/asrproxy/sync_transcribe"
TOKENHUB_ASR_SECRET_REF = "asr:tokenhub-hy-asr"
TOKENHUB_ASR_MAX_AUDIO_BYTES = 2 * 1024 * 1024
TOKENHUB_ASR_MAX_REQUEST_BYTES = 4 * 1024 * 1024

# DeepSeek 转写复用已接入的官方 DeepSeek 生成连接的密钥，不保存单独密钥。
DEEPSEEK_ASR_PROVIDER_ID = "deepseek"
DEEPSEEK_ASR_PROVIDER_NAME = "deepseek-asr"
# 官方接口没有模型参数；回执里用这个名字标明服务。
DEEPSEEK_ASR_MODEL = "deepseek-asr"
DEEPSEEK_ASR_ENDPOINT = "https://api.deepseek.com/v1/tools/asr"
# 官方上限按 file 字段计：单次不超过 8 MiB。
DEEPSEEK_ASR_MAX_AUDIO_BYTES = 8 * 1024 * 1024
DEEPSEEK_ASR_MAX_REQUEST_BYTES = DEEPSEEK_ASR_MAX_AUDIO_BYTES

_PROVIDERS = {
    TOKENHUB_ASR_PROVIDER_ID: (TOKENHUB_ASR_PROVIDER_NAME, TOKENHUB_ASR_MODEL, TOKENHUB_ASR_ENDPOINT,
                               TOKENHUB_ASR_MAX_AUDIO_BYTES, TOKENHUB_ASR_MAX_REQUEST_BYTES),
    DEEPSEEK_ASR_PROVIDER_ID: (DEEPSEEK_ASR_PROVIDER_NAME, DEEPSEEK_ASR_MODEL, DEEPSEEK_ASR_ENDPOINT,
                               DEEPSEEK_ASR_MAX_AUDIO_BYTES, DEEPSEEK_ASR_MAX_REQUEST_BYTES),
}
CLOUD_ASR_PROVIDER_IDS = tuple(_PROVIDERS)


class CloudAsrProviderSettingsError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class CloudAsrProviderSettings:
    enabled: bool
    provider_id: str
    provider_name: str
    model: str
    endpoint: str
    max_audio_bytes: int
    max_request_bytes: int
    timeout_seconds: float
    remote_processing: bool
    settings_revision: int


class GetCloudAsrProviderSettings:
    _COLLECTION = "cloud_asr_provider_settings"
    _SETTINGS_ID = "tokenhub-hy-asr"

    def __init__(self, object_store: ObjectStorePort) -> None:
        self._object_store = object_store

    def execute(self, *, provider_override: str | None = None) -> CloudAsrProviderSettings:
        record = self._object_store.read(self._COLLECTION, self._SETTINGS_ID)
        revision = self._object_store.revision(self._COLLECTION, self._SETTINGS_ID) if record else 0
        if provider_override is not None:
            record = {**(record or {}), "provider_id": provider_override}
        return _settings(record or {}, revision=revision)


class SaveCloudAsrProviderSettings:
    _COLLECTION = "cloud_asr_provider_settings"
    _SETTINGS_ID = "tokenhub-hy-asr"

    def __init__(self, object_store: ObjectStorePort, *, now: str) -> None:
        self._object_store = object_store
        self._now = now

    def execute(
        self,
        *,
        enabled: bool,
        confirm_enable: bool,
        timeout_seconds: float = 180.0,
        provider_id: str | None = None,
    ) -> CloudAsrProviderSettings:
        if enabled and confirm_enable is not True:
            raise CloudAsrProviderSettingsError("enabling cloud ASR requires confirm_enable=true")
        current = GetCloudAsrProviderSettings(self._object_store).execute()
        if provider_id is None:
            # 只改开关时保留已选的服务。
            provider_id = current.provider_id
        elif not isinstance(provider_id, str) or provider_id not in _PROVIDERS:
            raise CloudAsrProviderSettingsError("provider_id must be tokenhub-asr or deepseek")
        provider_name, model, endpoint, max_audio_bytes, max_request_bytes = _PROVIDERS[provider_id]
        try:
            timeout = float(timeout_seconds)
        except (TypeError, ValueError) as error:
            raise CloudAsrProviderSettingsError("timeout_seconds must be positive") from error
        if not 5 <= timeout <= 600:
            raise CloudAsrProviderSettingsError("timeout_seconds must be between 5 and 600")
        record = {
            "schema_version": "1.0.0",
            "id": self._SETTINGS_ID,
            "enabled": enabled is True,
            "provider_id": provider_id,
            "provider_name": provider_name,
            "model": model,
            "endpoint": endpoint,
            "max_audio_bytes": max_audio_bytes,
            "max_request_bytes": max_request_bytes,
            "timeout_seconds": timeout,
            "remote_processing": True,
            "updated_at": self._now,
        }
        self._object_store.write(self._COLLECTION, self._SETTINGS_ID, record, expected_revision=current.settings_revision)
        return GetCloudAsrProviderSettings(self._object_store).execute()


def _provider_id(record: Mapping[str, object]) -> str:
    # 改版前的记录没有其他服务可选，缺省为 Hy-ASR。
    provider_id = record.get("provider_id", TOKENHUB_ASR_PROVIDER_ID)
    if not isinstance(provider_id, str) or provider_id not in _PROVIDERS:
        raise CloudAsrProviderSettingsError("stored cloud ASR provider_id is invalid")
    return provider_id


def _settings(record: Mapping[str, object], *, revision: int) -> CloudAsrProviderSettings:
    provider_id = _provider_id(record)
    provider_name, model, endpoint, max_audio_bytes, max_request_bytes = _PROVIDERS[provider_id]
    return CloudAsrProviderSettings(
        enabled=record.get("enabled") is True,
        provider_id=provider_id,
        provider_name=provider_name,
        model=model,
        endpoint=endpoint,
        max_audio_bytes=max_audio_bytes,
        max_request_bytes=max_request_bytes,
        timeout_seconds=float(record.get("timeout_seconds", 180.0)),
        remote_processing=True,
        settings_revision=revision,
    )
