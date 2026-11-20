from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.api.container import ApiContainerDep
from backend.api.deepseek_asr_provider import (
    DEEPSEEK_ASR_CHUNK_OVERLAP_SECONDS,
    DEEPSEEK_ASR_CHUNK_SECONDS,
    DEEPSEEK_ASR_EGRESS_PROVIDER_ID,
    deepseek_asr_egress_manifest,
    deepseek_connection_available,
)
from backend.api.rebuild_storage_runtime import build_rebuild_object_store
from backend.api.tokenhub_asr_provider import effective_cloud_asr_settings, tokenhub_egress_manifest, shared_cloud_asr_status
from backend.security.provider_egress import ProviderEgressError, ProviderEgressPolicyStore
from core.product_core.cloud_asr_provider_settings import (
    CLOUD_ASR_PROVIDER_IDS,
    DEEPSEEK_ASR_PROVIDER_ID,
    TOKENHUB_ASR_PROVIDER_ID,
    TOKENHUB_ASR_SECRET_REF,
    CloudAsrProviderSettingsError,
    SaveCloudAsrProviderSettings,
)
from core.storage_provider import ObjectStoreRevisionError


router = APIRouter(tags=["cloud-asr-settings"])
_PATH = "/api/rebuild/settings/cloud-asr-provider"


def _models(request: Request) -> object | None:
    # DeepSeek 转写复用生成连接的密钥；只用它判断连接是否可用，不读回密钥。
    return getattr(request.app.state, "recognition_models", None)


def _active_manifest(root: Path):
    store, _settings = build_rebuild_object_store(root)
    settings = effective_cloud_asr_settings(root, store)
    return deepseek_asr_egress_manifest(root) if settings.provider_id == DEEPSEEK_ASR_PROVIDER_ID else tokenhub_egress_manifest(root)


@router.get(_PATH)
async def get_cloud_asr_settings(container: ApiContainerDep, request: Request) -> JSONResponse:
    return _response(200, _public(container, _models(request)))


@router.put(_PATH)
async def put_cloud_asr_settings(request: Request, container: ApiContainerDep) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = None
    # provider_id 可省略：省略时保留已选的服务，取值只有 tokenhub-asr 与 deepseek。
    if (not isinstance(body, Mapping) or set(body) - {"provider_id"} != {"enabled", "confirm_enable"}
            or "provider_id" in body and body["provider_id"] not in CLOUD_ASR_PROVIDER_IDS):
        return _response(400, {"detail": "cloud_asr_settings_invalid"})
    availability = shared_cloud_asr_status(Path(container.root_dir))
    if body.get('enabled') is True and not availability['available']:
        return _response(403, {'detail': availability['reason']})
    if body.get("provider_id") == DEEPSEEK_ASR_PROVIDER_ID and availability['shared']:
        return _response(403, {'detail': 'server_model_configuration_readonly'})
    store, _settings = build_rebuild_object_store(Path(container.root_dir))
    try:
        SaveCloudAsrProviderSettings(
            store,
            now=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        ).execute(
            enabled=body.get("enabled") is True,
            confirm_enable=body.get("confirm_enable") is True,
            provider_id=body.get("provider_id"),
        )
    except ObjectStoreRevisionError:
        return _response(409, {"detail": "cloud_asr_settings_revision_conflict"})
    except CloudAsrProviderSettingsError as error:
        return _response(409, {"detail": str(error)})
    return _response(200, _public(container, _models(request)))


@router.post(f"{_PATH}/egress-consent")
async def grant_cloud_asr_consent(request: Request, container: ApiContainerDep) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = None
    manifest = _active_manifest(Path(container.root_dir))
    if not isinstance(body, Mapping) or set(body) != {"manifest_id", "confirm"}:
        return _response(400, {"detail": "cloud_asr_consent_invalid"})
    availability = shared_cloud_asr_status(Path(container.root_dir))
    if not availability['available']:
        return _response(403, {'detail': availability['reason']})
    try:
        ProviderEgressPolicyStore(Path(container.root_dir)).grant(
            manifest,
            manifest_id=str(body.get("manifest_id") or ""),
            confirm=body.get("confirm") is True,
        )
    except ProviderEgressError as error:
        return _response(409, {"detail": str(error)})
    return _response(200, _public(container, _models(request)))


@router.delete(f"{_PATH}/egress-consent")
async def revoke_cloud_asr_consent(container: ApiContainerDep, request: Request) -> JSONResponse:
    # 关闭转写外发时两项服务的授权一起撤销。
    policy = ProviderEgressPolicyStore(Path(container.root_dir))
    for provider_id in (TOKENHUB_ASR_PROVIDER_ID, DEEPSEEK_ASR_EGRESS_PROVIDER_ID):
        policy.revoke(provider_id)
    return _response(200, _public(container, _models(request)))


def _public(container: object, models: object | None) -> dict[str, object]:
    root = Path(getattr(container, "root_dir"))
    store, _storage = build_rebuild_object_store(root)
    settings = effective_cloud_asr_settings(root, store)
    deepseek = settings.provider_id == DEEPSEEK_ASR_PROVIDER_ID
    manifest = deepseek_asr_egress_manifest(root) if deepseek else tokenhub_egress_manifest(root)
    availability = shared_cloud_asr_status(root)
    shared = availability['shared']
    # DeepSeek 没有单独密钥：has_api_key 表示已接入的官方 DeepSeek 生成连接带有密钥。
    has_key = (deepseek_connection_available(models) if deepseek else availability['available'] if shared
               else container.secret_store.has_secret(TOKENHUB_ASR_SECRET_REF))
    consented = ProviderEgressPolicyStore(root).is_consented(manifest)
    status = "disabled" if not settings.enabled else "needs_api_key" if not has_key else "needs_consent" if not consented else "ready"
    return {
        "status": 'unavailable' if not availability['available'] else status,
        'server_managed': shared,
        'available': availability['available'],
        'unavailable_reason': availability['reason'],
        "enabled": settings.enabled,
        "provider_id": settings.provider_id,
        "provider_name": settings.provider_name,
        "model": settings.model,
        "endpoint": settings.endpoint,
        "max_audio_bytes": settings.max_audio_bytes,
        "max_request_bytes": settings.max_request_bytes,
        "remote_processing": True,
        "settings_revision": settings.settings_revision,
        "has_api_key": has_key,
        "secret_generation": (availability['credential_generation'] if shared else 0 if deepseek
                              else container.secret_store.get_generation(TOKENHUB_ASR_SECRET_REF)),
        "egress_manifest": manifest.public_dict(consented=consented),
        "long_audio_mode": "cloud_overlap_chunks",
        "chunk_duration_seconds": int(DEEPSEEK_ASR_CHUNK_SECONDS) if deepseek else 60,
        "chunk_overlap_seconds": int(DEEPSEEK_ASR_CHUNK_OVERLAP_SECONDS) if deepseek else 5,
        "memory_publication": "not_started",
    }


def _response(status: int, body: Mapping[str, object]) -> JSONResponse:
    return JSONResponse(status_code=status, content=dict(body), headers={"Cache-Control": "no-store"})
