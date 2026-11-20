import { productFetch as fetch } from './deviceTransport';
const ROOT = "/api/workspace/v1";

function endpoint(path) {
  const base = globalThis.electronAPI?.backendBaseUrl || ("");
  return `${base.replace(/\/$/, "")}${ROOT}${path}`;
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(endpoint(path), options);
  } catch (error) {
    throw new Error(`无法连接本地服务：${error.message}`);
  }
  const raw = await response.text();
  let body;
  try { body = raw ? JSON.parse(raw) : null; } catch { body = raw; }
  if (!response.ok) {
    const detail = typeof body === "object" && body ? body.detail || body.message || body.error : body;
    const error = new Error(`${detail ? (typeof detail === "string" ? detail : JSON.stringify(detail)) : response.statusText || "请求失败"} (${response.status})`);
    error.status = response.status;
    if (detail && typeof detail === "object") {
      error.code = detail.code;
      error.current = detail.current;
    }
    throw error;
  }
  return body;
}

const json = (value) => ({ headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) });
const itemPath = (id) => `/items/${encodeURIComponent(id)}`;

export const workspaceApi = {
  list: (projectId) => request(`/items?${new URLSearchParams({ project_id: projectId })}`),
  source: (projectId, id, options = {}) => request(`${itemPath(id)}/source?${new URLSearchParams({ project_id: projectId })}`, options),
  retry: (projectId, id) => request(`${itemPath(id)}/retry`, { method: "POST", ...json({ project_id: projectId }) }),
};
