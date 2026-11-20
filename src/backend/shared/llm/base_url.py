from __future__ import annotations

import re
from urllib.parse import urlparse, urlsplit


class ModelConfigurationError(ValueError):
    pass


def validate_generation_egress(snapshot: dict) -> None:
    """发送前重新校验已保存的模型地址。"""

    base_url = snapshot.get("base_url")
    model = snapshot.get("model")
    if snapshot.get("provider") != "openai" or not isinstance(base_url, str) or not base_url.strip() or not isinstance(model, str) or not model.strip():
        raise ModelConfigurationError("model_egress_not_configured")
    try:
        parsed = urlsplit(base_url)
    except ValueError:
        raise ModelConfigurationError("model_egress_endpoint_invalid") from None
    host = parsed.hostname.lower() if parsed.hostname else ""
    if parsed.username or parsed.password or parsed.query or parsed.fragment or not host:
        raise ModelConfigurationError("model_egress_endpoint_invalid")
    is_loopback = host in {"localhost", "127.0.0.1", "::1"}
    if is_loopback:
        if parsed.scheme not in {"http", "https"}:
            raise ModelConfigurationError("model_egress_endpoint_invalid")
        return
    if parsed.scheme != "https" or snapshot.get("allow_remote") is not True:
        raise ModelConfigurationError("model_egress_remote_not_consented")


def normalize_provider_base_url(value: str) -> str:
    normalized = value.strip().rstrip("/")
    if not normalized:
        return normalized
    for endpoint in ("/chat/completions", "/responses", "/completions"):
        if normalized.endswith(endpoint):
            return normalized[: -len(endpoint)].rstrip("/")
    return normalized


def resolve_openai_compatible_api_base_url(value: str) -> str:
    normalized = normalize_provider_base_url(value)
    parsed = urlparse(normalized)
    if not parsed.scheme or not parsed.netloc:
        return normalized

    path = parsed.path.rstrip("/")
    if not re.search(r"/v\d+$", path):
        path = f"{path}/v1" if path else "/v1"

    return f"{parsed.scheme}://{parsed.netloc}{path}"
