from __future__ import annotations

import hashlib
import json
import math
import random
import time
import wave
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import httpx

from backend.security.provider_egress import (
    ProviderEgressError,
    ProviderEgressManifest,
    ProviderEgressPolicyStore,
)
from backend.shared.llm.deepseek_tools import generation_deepseek_secret_ref
from core.product_core.audio_asset_transcriber import AudioAssetTranscriptionResult
from core.product_core.cloud_asr_chunking import (
    CLOUD_ASR_CHUNK_OVERLAP_SECONDS,
    CloudAsrChunkPlan,
    merge_cloud_asr_chunk_outputs,
    plan_cloud_asr_chunks,
)
from core.product_core.cloud_asr_provider_settings import (
    DEEPSEEK_ASR_ENDPOINT,
    DEEPSEEK_ASR_MAX_AUDIO_BYTES,
    DEEPSEEK_ASR_MODEL,
    DEEPSEEK_ASR_PROVIDER_ID,
    DEEPSEEK_ASR_PROVIDER_NAME,
    GetCloudAsrProviderSettings,
)


# 官方单次上限 120 秒、8 MiB；切片留 1 秒余量，16 kHz 单声道 16 位每片约 3.8 MB。
DEEPSEEK_ASR_MAX_SECONDS = 120.0
DEEPSEEK_ASR_CHUNK_SECONDS = 119.0
DEEPSEEK_ASR_CHUNK_OVERLAP_SECONDS = CLOUD_ASR_CHUNK_OVERLAP_SECONDS
DEEPSEEK_ASR_SAMPLE_RATE = 16000
# 与 tokenhub-asr 分开授权；不用 deepseek，避免与供应商登记里的生成连接共用同一条授权。
DEEPSEEK_ASR_EGRESS_PROVIDER_ID = "deepseek-asr"
_PURPOSE = "video_processing"
_CATEGORIES = ("audio_data", "audio_chunks", "provider_metadata")
_PROVIDER_REVISION = "deepseek-asr-chunked-v1"
_CHUNK_STRATEGY = "deepseek-overlap-v1"
_MAX_RESPONSE_BYTES = 1024 * 1024


class DeepSeekAsrError(ValueError):
    """只携带固定错误码；不携带密钥、请求内容或服务返回的文案。"""

    def __init__(self, code: str, retry_kind: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        # 取值沿用 retry 策略的 kind；None 表示不重试。
        self.retry_kind = retry_kind


@dataclass(frozen=True)
class DeepSeekAsrKey:
    secret_ref: str
    generation: int
    value: str = field(repr=False)


@dataclass(frozen=True)
class AsrChunkResult:
    request_id: str
    text: str
    duration_ms: int


# 官方明确拒绝或上传未完成的情形可以重试；识别超时与其他 5xx 的计费结果未知。
_STATUS_ERRORS = {
    400: ("deepseek_asr_bad_request", None),
    401: ("deepseek_asr_unauthorized", None),
    402: ("deepseek_asr_insufficient_balance", None),
    403: ("deepseek_asr_forbidden", None),
    404: ("deepseek_asr_not_found", None),
    408: ("deepseek_asr_upload_timeout", "timeout"),
    413: ("deepseek_asr_file_too_large", None),
    429: ("deepseek_asr_rate_limited", "rate_limit"),
    503: ("deepseek_asr_busy", "server"),
    504: ("deepseek_asr_timeout", None),
}
_SAFE_RETRY_CODES = frozenset({"deepseek_asr_connect_failed", "deepseek_asr_upload_timeout",
                               "deepseek_asr_rate_limited", "deepseek_asr_busy"})


def classify_asr_status(status: object) -> tuple[str, str | None]:
    """返回 (错误码, 重试类别)。"""
    if status in _STATUS_ERRORS:
        return _STATUS_ERRORS[status]
    if type(status) is int and 500 <= status <= 599:
        return "deepseek_asr_server_error", None
    return "deepseek_asr_request_failed", None


def parse_asr_response(body: object) -> AsrChunkResult:
    """按官方响应 request_id、text、duration_ms 解析；缺字段或错误对象按失败处理。"""
    try:
        payload = json.loads(body)
    except (TypeError, ValueError):
        raise DeepSeekAsrError("deepseek_asr_response_invalid") from None
    if (not isinstance(payload, dict) or "error" in payload
            or not isinstance(payload.get("request_id"), str)
            or not isinstance(payload.get("text"), str)
            or type(payload.get("duration_ms")) is not int or payload["duration_ms"] < 0):
        raise DeepSeekAsrError("deepseek_asr_response_invalid")
    return AsrChunkResult(payload["request_id"], payload["text"].strip(), payload["duration_ms"])


def billed_seconds(duration_ms: int) -> int:
    """按音频时长计费，精确到秒，不足 1 秒按 1 秒计。"""
    return max(1, (duration_ms + 999) // 1000)


def plan_deepseek_asr_chunks(total_seconds: float) -> tuple[CloudAsrChunkPlan, ...]:
    return plan_cloud_asr_chunks(
        total_seconds,
        chunk_duration_seconds=DEEPSEEK_ASR_CHUNK_SECONDS,
        overlap_seconds=DEEPSEEK_ASR_CHUNK_OVERLAP_SECONDS,
    )


def wav_duration_seconds(path: Path) -> float:
    """只接受 16 kHz、单声道、16 位 PCM WAV，返回时长秒数。"""
    try:
        with wave.open(str(path), "rb") as audio:
            if (audio.getframerate() != DEEPSEEK_ASR_SAMPLE_RATE or audio.getnchannels() != 1
                    or audio.getsampwidth() != 2 or audio.getcomptype() != "NONE"):
                raise DeepSeekAsrError("deepseek_asr_audio_format_invalid")
            frames = audio.getnframes()
    except (wave.Error, EOFError):
        raise DeepSeekAsrError("deepseek_asr_audio_format_invalid") from None
    if frames <= 0:
        raise DeepSeekAsrError("deepseek_asr_audio_empty")
    return frames / DEEPSEEK_ASR_SAMPLE_RATE


def _personal_generation_ref(models: object) -> str | None:
    """沿用 DeepSeek Harness 读取生成配置密钥的做法；服务器共享配置和订阅不参与复用，与链接代抓同一口径。"""
    if models is None:
        return None
    access = getattr(models, "server_model_access", None)
    if access is not None and access.public_selection("generation")["mode"] == "shared":
        return None
    row = models.records.read("recognition_model_config", "generation")
    reference = generation_deepseek_secret_ref(row.payload) if row is not None else None
    if reference is None:
        return None
    public = models.public()["generation"]
    if public.get("server_managed") or public.get("subscription_binding") is not None:
        return None
    return reference


def deepseek_connection_available(models: object) -> bool:
    reference = _personal_generation_ref(models)
    return reference is not None and models.secrets.has_secret(reference)


def connected_deepseek_key(models: object) -> DeepSeekAsrKey | None:
    reference = _personal_generation_ref(models)
    if reference is None:
        return None
    snapshot = models.secrets.get_snapshot(reference)
    if not snapshot.value or any(character in snapshot.value for character in "\r\n\x00"):
        return None
    return DeepSeekAsrKey(reference, snapshot.generation, snapshot.value)


def deepseek_asr_egress_manifest(root_dir: Path) -> ProviderEgressManifest:
    return ProviderEgressPolicyStore(root_dir).manifest(
        provider_id=DEEPSEEK_ASR_EGRESS_PROVIDER_ID,
        endpoint=DEEPSEEK_ASR_ENDPOINT,
        purposes=(_PURPOSE,),
        payload_categories=_CATEGORIES,
        max_payload_bytes=DEEPSEEK_ASR_MAX_AUDIO_BYTES,
    )


def deepseek_asr_binding(
    runtime_root: Path,
    *,
    models: object,
    binding_id: str,
    project_id: str,
    source_id: str,
    settings_revision: int,
) -> dict[str, object]:
    """准入时冻结所用密钥的引用与代次；记录里不含密钥值。"""
    key = connected_deepseek_key(models)
    if key is None:
        raise DeepSeekAsrError("deepseek_asr_connection_unavailable")
    manifest = deepseek_asr_egress_manifest(runtime_root)
    if not ProviderEgressPolicyStore(runtime_root).is_consented(manifest):
        raise DeepSeekAsrError("deepseek_asr_consent_required")
    return {
        "schema_version": "1.0.0",
        "id": binding_id,
        "provider": DEEPSEEK_ASR_PROVIDER_ID,
        "provider_revision": _PROVIDER_REVISION,
        "project_id": project_id,
        "source_id": source_id,
        "settings_revision": settings_revision,
        "secret_ref": key.secret_ref,
        "secret_generation": key.generation,
        "egress_manifest_id": manifest.manifest_id,
        "remote_processing": True,
    }


def _retry_after(value: str | None) -> float | None:
    try:
        seconds = float(value) if value is not None else None
    except ValueError:
        return None
    return seconds if seconds is not None and math.isfinite(seconds) and seconds >= 0 else None


def _post_audio(key: str, data: bytes, timeout: float) -> tuple[int, bytes, float | None]:
    """每片独占一个连接，multipart 只传 file；禁止重定向，响应体有上限。"""
    try:
        with httpx.Client(follow_redirects=False, trust_env=True, timeout=timeout) as client:
            with client.stream("POST", DEEPSEEK_ASR_ENDPOINT, headers={"Authorization": "Bearer " + key},
                               files={"file": ("audio.wav", data, "audio/wav")}) as response:
                body = bytearray()
                if response.status_code == 200:
                    for chunk in response.iter_bytes():
                        if len(body) + len(chunk) > _MAX_RESPONSE_BYTES:
                            raise DeepSeekAsrError("deepseek_asr_response_invalid")
                        body.extend(chunk)
                return response.status_code, bytes(body), _retry_after(response.headers.get("retry-after"))
    except (httpx.ConnectError, httpx.ConnectTimeout):
        # 连接没有建立，音频没有发出。
        raise DeepSeekAsrError("deepseek_asr_connect_failed", "connection") from None
    except (httpx.HTTPError, OSError):
        # 音频可能已经送达并计费，结果未知时停止自动重发。
        raise DeepSeekAsrError("deepseek_asr_outcome_unknown") from None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _preview(value: str) -> str:
    return " ".join(value.split())[:600]


class DeepSeekChunkedAudioAssetTranscriber:
    """把一条 16 kHz 单声道 WAV 按不超过 120 秒切片，每片一次调用、一条回执，再按重叠拼接。"""

    def __init__(
        self,
        runtime_root: Path,
        object_store: object,
        *,
        namespace_id: str,
        models: object,
        chunk_splitter: Callable[[str, str, float, float], str],
        retry_policy: Callable[[Mapping[str, object]], Mapping[str, object]],
        validate_wire: Callable[[], None] | None = None,
        checkpoint: Callable[[], object] | None = None,
    ) -> None:
        self._root = Path(runtime_root)
        self._store = object_store
        self._namespace_id = namespace_id
        self._models = models
        self._split = chunk_splitter
        self._retry = retry_policy
        self._validate_wire = validate_wire
        self._checkpoint = checkpoint or (lambda: None)

    def _current(self, binding: Mapping[str, object]):
        """每次发送前核对：外发目标、设置版本、外发授权和所用密钥都与准入时一致。"""
        if self._validate_wire is not None:
            try:
                self._validate_wire()
            except Exception:
                raise DeepSeekAsrError("remote_processing_target_changed") from None
        settings = GetCloudAsrProviderSettings(self._store).execute()
        access = getattr(self._models, 'server_model_access', None)
        if ((access is not None and access.public_selection('asr')['mode'] == 'shared')
                or not settings.enabled or settings.provider_id != DEEPSEEK_ASR_PROVIDER_ID
                or settings.settings_revision != binding.get("settings_revision")):
            raise DeepSeekAsrError("deepseek_asr_settings_changed")
        manifest = deepseek_asr_egress_manifest(self._root)
        if manifest.manifest_id != binding.get("egress_manifest_id"):
            raise DeepSeekAsrError("deepseek_asr_consent_changed")
        key = connected_deepseek_key(self._models)
        if key is None or (key.secret_ref, key.generation) != (
                binding.get("secret_ref"), binding.get("secret_generation")):
            raise DeepSeekAsrError("deepseek_asr_credentials_changed")
        return settings, manifest, key

    def execute(self, *, audio_asset_id: str, execution_ref: str, binding_id: str) -> AudioAssetTranscriptionResult:
        if self._validate_wire is None:
            raise DeepSeekAsrError("deepseek_asr_egress_authority_unavailable")
        binding = self._store.read("workbench_asr_bindings", binding_id)
        if not isinstance(binding, Mapping) or binding.get("provider") != DEEPSEEK_ASR_PROVIDER_ID:
            raise DeepSeekAsrError("deepseek_asr_binding_unavailable")
        self._current(binding)
        asset = self._store.read("audio_asset_refs", audio_asset_id)
        path = asset.get("path") if isinstance(asset, Mapping) else None
        if (not isinstance(path, str) or not path or asset.get("status") != "available"
                or asset.get("media_type") != "audio/wav" or asset.get("source_id") != binding.get("source_id")):
            raise DeepSeekAsrError("deepseek_asr_audio_unavailable")
        source_id = str(binding["source_id"])
        source_type = "audio" if asset.get("source_type") == "audio" else "video"
        audio_path = Path(path).resolve(strict=True)
        plans = plan_deepseek_asr_chunks(wav_duration_seconds(audio_path))
        chunk_outputs = []
        for plan in plans:
            self._checkpoint()
            chunk_outputs.append((plan, self._transcribe_chunk(
                binding, plan=plan, audio_path=audio_path, single=len(plans) == 1,
                audio_asset_id=audio_asset_id, source_id=source_id, source_type=source_type,
                execution_ref=execution_ref, binding_id=binding_id,
            )))
        try:
            merged = merge_cloud_asr_chunk_outputs(chunk_outputs)
        except ValueError:
            raise DeepSeekAsrError("deepseek_asr_transcript_empty") from None
        output_id = f"media-output-transcript-deepseek-{source_id}"
        text, segments = str(merged["text"]), list(merged["segments"])
        prior = self._store.read("media_processing_outputs", output_id)
        output = {
            "schema_version": "1.0.0",
            "id": output_id,
            "job_id": f"media-job-transcript-deepseek-{audio_asset_id}",
            "source_id": source_id,
            "source_type": source_type,
            "output_kind": "transcript",
            "status": "completed",
            "provider": DEEPSEEK_ASR_PROVIDER_NAME,
            "language": merged["language"],
            "segment_count": len(segments),
            "char_count": len(text),
            "byte_count": len(text.encode("utf-8")),
            "preview": _preview(text),
            "text": text,
            "segments": segments,
            "metadata": {
                "local_processing": False,
                "remote_processing": True,
                "audio_asset_id": audio_asset_id,
                "audio_asset_ref": asset.get("audio_asset_ref"),
                "audio_path_stored_in_output": False,
                "model_name": DEEPSEEK_ASR_MODEL,
                "duration_ms": merged["duration_ms"],
                "billed_seconds": sum(int(item["metadata"]["billed_seconds"]) for _plan, item in chunk_outputs),
                "binding_id": binding_id,
                "execution_ref": execution_ref,
                "chunked": len(plans) > 1,
                "chunk_count": len(plans),
                "chunk_duration_seconds": DEEPSEEK_ASR_CHUNK_SECONDS,
                "chunk_overlap_seconds": DEEPSEEK_ASR_CHUNK_OVERLAP_SECONDS,
                "chunk_output_ids": [item["id"] for _plan, item in chunk_outputs],
                "dispatch_refs": [item["metadata"]["dispatch_ref"] for _plan, item in chunk_outputs],
                "memory_publication": "not_started",
            },
            "memory_publication": "not_started",
            "created_at": prior["created_at"] if prior is not None else _now(),
            "ref": f"crp://{self._namespace_id}/media-processing-outputs/{output_id}.json",
        }
        if prior is None:
            self._store.write("media_processing_outputs", output_id, output, expected_revision=0)
        elif prior != output:
            raise DeepSeekAsrError("deepseek_asr_transcript_drifted")
        self._checkpoint()
        return AudioAssetTranscriptionResult(
            status="completed", job_id=str(output["job_id"]), output_id=output_id, source_id=source_id,
            audio_asset_id=audio_asset_id, provider=DEEPSEEK_ASR_PROVIDER_NAME, language=output["language"],
            segment_count=len(segments), char_count=len(text), output_preview=str(output["preview"]),
            starts_summary=False, creates_memory_candidate=False, publishes_memory=False, error=None,
        )

    def _chunk_asset(self, plan, *, audio_path, single, audio_asset_id, source_id, source_type):
        chunk_id = f"{audio_asset_id}-deepseek-chunk-{plan.index}"
        chunk_path = audio_path if single else audio_path.with_name(
            f"{audio_path.stem}.deepseek-{plan.index:04d}.wav").resolve(strict=False)
        if not single:
            produced = Path(self._split(str(audio_path), str(chunk_path), plan.start_seconds,
                                        plan.end_seconds)).resolve(strict=False)
            if produced != chunk_path:
                raise DeepSeekAsrError("deepseek_asr_chunk_path_drifted")
        record = {
            "schema_version": "1.0.0",
            "id": chunk_id,
            "source_id": source_id,
            "source_type": source_type,
            "audio_asset_ref": f"crp-ref://{self._namespace_id}/assets/{chunk_id}",
            "path": str(chunk_path),
            "media_type": "audio/wav",
            "status": "available",
            "sample_rate_hz": DEEPSEEK_ASR_SAMPLE_RATE,
            "channels": 1,
            "duration_seconds": round(plan.end_seconds - plan.start_seconds, 6),
            "parent_audio_asset_id": audio_asset_id,
            "chunk_index": plan.index,
            "chunk_start_seconds": plan.start_seconds,
            "chunk_end_seconds": plan.end_seconds,
            "chunk_overlap_before_seconds": plan.overlap_before_seconds,
            "is_chunk": True,
            "chunk_strategy": _CHUNK_STRATEGY,
        }
        prior = self._store.read("audio_asset_refs", chunk_id)
        if prior is None:
            self._store.write("audio_asset_refs", chunk_id, record, expected_revision=0)
        elif prior != record:
            raise DeepSeekAsrError("deepseek_asr_chunk_drifted")
        data = chunk_path.read_bytes()
        if wav_duration_seconds(chunk_path) > DEEPSEEK_ASR_MAX_SECONDS or len(data) > DEEPSEEK_ASR_MAX_AUDIO_BYTES:
            raise DeepSeekAsrError("deepseek_asr_chunk_too_large")
        return chunk_id, record, data

    def _transcribe_chunk(self, binding, *, plan, audio_path, single, audio_asset_id, source_id,
                          source_type, execution_ref, binding_id):
        dispatch_id = "deepseek-asr-" + hashlib.sha256(
            f"{execution_ref}\0{binding_id}\0{audio_asset_id}\0{plan.index}".encode("utf-8")).hexdigest()
        output_id = f"media-output-transcript-deepseek-{audio_asset_id}-{plan.index:04d}"
        dispatch_ref = f"facts:cloud-asr-dispatch/{dispatch_id}"
        revision = self._store.revision("cloud_asr_dispatches", dispatch_id)
        existing = self._store.read("cloud_asr_dispatches", dispatch_id)
        if existing is not None:
            self._current(binding)
            output = self._read_completed_chunk(existing, output_id, dispatch_ref, binding, plan,
                                                execution_ref, audio_asset_id, source_id)
            if output is not None:
                return output
        chunk_id, chunk, data = self._chunk_asset(
            plan, audio_path=audio_path, single=single, audio_asset_id=audio_asset_id,
            source_id=source_id, source_type=source_type)
        dispatch = {
            "schema_version": "1.0.0",
            "id": dispatch_id,
            "status": "sending",
            "provider": DEEPSEEK_ASR_PROVIDER_ID,
            "provider_revision": _PROVIDER_REVISION,
            "model": DEEPSEEK_ASR_MODEL,
            "source_id": source_id,
            "project_id": binding["project_id"],
            "audio_asset_id": chunk_id,
            "parent_audio_asset_id": audio_asset_id,
            "binding_id": binding_id,
            "execution_ref": execution_ref,
            "chunk_index": plan.index,
            "chunk_start_seconds": plan.start_seconds,
            "chunk_end_seconds": plan.end_seconds,
            "request_bytes": len(data),
            "secret_generation": binding.get("secret_generation"),
            "egress_manifest_id": binding.get("egress_manifest_id"),
            "attempt_count": 0,
            "created_at": _now(),
            "output_id": None,
        }
        if existing is None:
            revision = self._store.write("cloud_asr_dispatches", dispatch_id, dispatch, expected_revision=0)
        else:
            dispatch = {**existing, "status": "sending"}
            dispatch.pop("error_code", None)
            dispatch.pop("completed_at", None)
            revision = self._store.write("cloud_asr_dispatches", dispatch_id, dispatch, expected_revision=revision)

        def stop(status, code):
            dispatch.update(status=status, error_code=code, completed_at=_now())
            self._store.write("cloud_asr_dispatches", dispatch_id, dispatch, expected_revision=revision)
            return DeepSeekAsrError(code)

        policy = ProviderEgressPolicyStore(self._root)
        counts: dict[str, int] = {}
        deadline = time.monotonic() + float(self._retry({"kind": "limits"})["total_timeout"])
        while True:
            try:
                settings, manifest, key = self._current(binding)
                lease = policy.authorize(manifest, purpose=_PURPOSE, payload_categories=_CATEGORIES,
                                         payload_bytes=len(data))
            except DeepSeekAsrError as error:
                raise stop("failed", error.code) from None
            except ProviderEgressError:
                raise stop("failed", "deepseek_asr_consent_required") from None
            dispatch["attempt_count"] += 1
            revision = self._store.write("cloud_asr_dispatches", dispatch_id, dispatch, expected_revision=revision)
            retry_after = None
            try:
                status, body, retry_after = _post_audio(
                    key.value, data, min(settings.timeout_seconds, max(deadline - time.monotonic(), 1.0)))
            except DeepSeekAsrError as error:
                if error.retry_kind is None:
                    lease.finish("unknown", error_code=error.code)
                    raise stop("unknown", error.code) from None
                code, kind = error.code, error.retry_kind
                lease.finish("failed", error_code=code)
            else:
                if status == 200:
                    try:
                        result = parse_asr_response(body)
                    except DeepSeekAsrError as error:
                        lease.finish("unknown", error_code=error.code)
                        raise stop("unknown", error.code) from None
                    lease.finish("completed")
                    break
                code, kind = classify_asr_status(status)
                if status >= 500 and status != 503:
                    lease.finish("unknown", error_code=code)
                    raise stop("unknown", code)
                lease.finish("failed", error_code=code)
            decision = self._retry({
                "phase": "before_output", "kind": kind, "counts": counts, "jitter": random.random(),
                "remaining": deadline - time.monotonic(), "retry_after": retry_after,
            }) if kind is not None else {"retry": False}
            if decision.get("retry") is not True:
                raise stop("failed", code)
            for budget in (decision.get("budget"), decision.get("extra_budget")):
                if budget:
                    counts[budget] = counts.get(budget, 0) + 1
            time.sleep(float(decision["delay"]))
        seconds = billed_seconds(result.duration_ms)
        output = {
            "schema_version": "1.0.0",
            "id": output_id,
            "job_id": f"media-job-transcript-deepseek-{audio_asset_id}",
            "source_id": source_id,
            "source_type": source_type,
            "output_kind": "transcript",
            "status": "completed",
            "provider": DEEPSEEK_ASR_PROVIDER_NAME,
            "language": None,
            "segment_count": 1 if result.text else 0,
            "char_count": len(result.text),
            "byte_count": len(result.text.encode("utf-8")),
            "preview": _preview(result.text),
            "text": result.text,
            # 官方只返回整段文字；按片记一个相对时间段，供重叠拼接使用。
            "segments": [{"start_seconds": 0.0, "end_seconds": chunk["duration_seconds"],
                          "text": result.text}] if result.text else [],
            "metadata": {
                "local_processing": False,
                "remote_processing": True,
                "audio_asset_id": chunk_id,
                "audio_asset_ref": chunk["audio_asset_ref"],
                "audio_path_stored_in_output": False,
                "model_name": DEEPSEEK_ASR_MODEL,
                "request_id": result.request_id,
                "duration_ms": result.duration_ms,
                "billed_seconds": seconds,
                "dispatch_ref": dispatch_ref,
                "binding_id": binding_id,
                "execution_ref": execution_ref,
                "is_chunk": True,
                "parent_audio_asset_id": audio_asset_id,
                "chunk_index": plan.index,
                "chunk_start_seconds": plan.start_seconds,
                "chunk_end_seconds": plan.end_seconds,
                "chunk_overlap_before_seconds": plan.overlap_before_seconds,
                "memory_publication": "not_started",
            },
            "memory_publication": "not_started",
            "created_at": _now(),
            "ref": f"crp://{self._namespace_id}/media-processing-outputs/{output_id}.json",
        }
        self._store.write("media_processing_outputs", output_id, output, expected_revision=0)
        # 回执记下计费数量：按秒计。
        dispatch.update(status="completed", output_id=output_id, request_id=result.request_id,
                        duration_ms=result.duration_ms, billed_seconds=seconds, completed_at=_now())
        self._store.write("cloud_asr_dispatches", dispatch_id, dispatch, expected_revision=revision)
        return output

    def _read_completed_chunk(self, dispatch, output_id, dispatch_ref, binding, plan,
                              execution_ref, audio_asset_id, source_id):
        expected = {
            "source_id": source_id, "project_id": binding["project_id"],
            "parent_audio_asset_id": audio_asset_id, "execution_ref": execution_ref,
            "binding_id": binding["id"], "provider": DEEPSEEK_ASR_PROVIDER_ID,
            "provider_revision": _PROVIDER_REVISION, "secret_generation": binding["secret_generation"],
            "egress_manifest_id": binding["egress_manifest_id"], "chunk_index": plan.index,
            "chunk_start_seconds": plan.start_seconds, "chunk_end_seconds": plan.end_seconds,
        }
        if any(dispatch.get(key) != value for key, value in expected.items()):
            raise DeepSeekAsrError("deepseek_asr_replay_unsafe")
        output = self._store.read("media_processing_outputs", output_id)
        if (dispatch.get("status") == "completed" and dispatch.get("output_id") == output_id
                and type(dispatch.get("billed_seconds")) is int and dispatch["billed_seconds"] > 0
                and isinstance(output, Mapping) and output.get("id") == output_id
                and output.get("source_id") == source_id and output.get("status") == "completed"
                and isinstance(output.get("metadata"), Mapping)
                and output["metadata"].get("dispatch_ref") == dispatch_ref
                and output["metadata"].get("billed_seconds") == dispatch.get("billed_seconds")):
            return output
        if (dispatch.get("status") == "failed" and output is None
                and (dispatch.get("attempt_count") == 0 or dispatch.get("error_code") in _SAFE_RETRY_CODES)):
            return None
        raise DeepSeekAsrError("deepseek_asr_replay_unsafe")
