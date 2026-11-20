import { productFetch as fetch } from '../../shared/api/deviceTransport';
import { assertServerAvailable, readResponseJson } from '../../shared/lib/responseJson';
export const CLOUD_ASR_PROVIDER_SETTINGS_ENDPOINT = "/api/rebuild/settings/cloud-asr-provider";
export const LOCAL_ASR_MODELS_ENDPOINT = "/api/asr/faster-whisper/models";

function workerUrl(endpoint) {
  const electronBackend = globalThis.electronAPI?.backendBaseUrl;
  if (electronBackend) {
    return `${electronBackend.replace(/\/$/, "")}${endpoint}`;
  }

  return endpoint;
}

async function jsonRequest(endpoint, { fetchImpl = fetch, errorMessage = "设置暂时无法同步", ...options } = {}) {
  const response = await fetchImpl(workerUrl(endpoint), {
    headers: {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {}),
    },
    ...options,
  });
  assertServerAvailable(response);
  if (!response.ok) {
    const payload = await readResponseJson(response);
    const detail = typeof payload?.detail === "string" ? payload.detail : "";
    const safeDetail = detail
      .replace(/sk-[A-Za-z0-9_-]{8,}/g, "[已隐藏密钥]")
      .replace(/(bearer\s+)[^\s,;]+/gi, "$1[已隐藏凭据]");
    const error = new Error(safeDetail || errorMessage);
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  if (response.status === 204) {
    return null;
  }
  return readResponseJson(response);
}

export function listLocalAsrModels({ fetchImpl = fetch } = {}) {
  return jsonRequest(LOCAL_ASR_MODELS_ENDPOINT, { fetchImpl });
}

export function downloadLocalAsrModel(modelId, { fetchImpl = fetch } = {}) {
  return jsonRequest(`${LOCAL_ASR_MODELS_ENDPOINT}/${encodeURIComponent(modelId)}/download`, {
    fetchImpl,
    method: "POST",
  });
}

export function loadCloudAsrProviderSettings({ fetchImpl = fetch } = {}) {
  return jsonRequest(CLOUD_ASR_PROVIDER_SETTINGS_ENDPOINT, { fetchImpl });
}

export function saveCloudAsrProviderSettings(payload, { fetchImpl = fetch } = {}) {
  const enabled = payload?.enabled === true;
  return jsonRequest(CLOUD_ASR_PROVIDER_SETTINGS_ENDPOINT, {
    fetchImpl,
    method: "PUT",
    body: JSON.stringify({ enabled, confirm_enable: enabled, provider_id: payload?.provider_id }),
    errorMessage: "云端语音识别设置未能保存",
  });
}

export function grantCloudAsrEgressConsent(manifestId, { fetchImpl = fetch } = {}) {
  return jsonRequest(`${CLOUD_ASR_PROVIDER_SETTINGS_ENDPOINT}/egress-consent`, {
    fetchImpl,
    method: "POST",
    body: JSON.stringify({ manifest_id: manifestId, confirm: true }),
    errorMessage: "音频发送授权未能保存",
  });
}

export function revokeCloudAsrEgressConsent({ fetchImpl = fetch } = {}) {
  return jsonRequest(`${CLOUD_ASR_PROVIDER_SETTINGS_ENDPOINT}/egress-consent`, {
    fetchImpl,
    method: "DELETE",
    errorMessage: "音频发送授权未能撤销",
  });
}
