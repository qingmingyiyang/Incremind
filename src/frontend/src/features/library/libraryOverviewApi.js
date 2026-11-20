import { productFetch as fetch } from '../../shared/api/deviceTransport';
import { libraryBackendUrl as workerUrl, responseJsonOrEmpty } from "../../shared/api/libraryOverviewTransport";

export const DOCUMENT_DETAIL_ENDPOINT_PREFIX = "/api/rebuild/documents";
export const ARCHIVED_DOCUMENTS_ENDPOINT = "/api/rebuild/documents-archived";

function withDocumentProject(path, projectId) {
  return workerUrl(projectId ? `${path}?project_id=${encodeURIComponent(projectId)}` : path);
}

export function archivedDocumentsUrl(projectId) {
  return withDocumentProject(ARCHIVED_DOCUMENTS_ENDPOINT, projectId);
}

export function documentLifecycleUrl(documentId, operation, projectId) {
  return withDocumentProject(
    `${DOCUMENT_DETAIL_ENDPOINT_PREFIX}/${encodeURIComponent(documentId)}/${operation}`,
    projectId,
  );
}

export function documentDeliveryUrl(projectId) {
  return withDocumentProject("/api/rebuild/document-deliveries", projectId);
}

export function documentDeliveryArtifactUrl(deliveryId, format, projectId) {
  return withDocumentProject(
    `/api/rebuild/document-deliveries/${encodeURIComponent(deliveryId)}/artifacts/${encodeURIComponent(format)}`,
    projectId,
  );
}

export function documentRevisionsUrl(documentId, projectId) {
  return withDocumentProject(`${DOCUMENT_DETAIL_ENDPOINT_PREFIX}/${encodeURIComponent(documentId)}/revisions`, projectId);
}

export async function loadArchivedDocuments({ projectId, fetchImpl = fetch } = {}) {
  const response = await fetchImpl(archivedDocumentsUrl(projectId), {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Archived Documents failed with ${response.status}`);
  }
  return response.json();
}

async function mutateDocumentLifecycle({
  documentId,
  projectId,
  expectedRevision,
  operation,
  fetchImpl = fetch,
} = {}) {
  if (!documentId) throw new Error("documentId is required");
  if (!Number.isInteger(expectedRevision)) throw new Error("expectedRevision is required");
  const response = await fetchImpl(documentLifecycleUrl(documentId, operation, projectId), {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({ expected_revision: expectedRevision }),
  });
  if (!response.ok) {
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    const error = new Error(
      payload?.reason || payload?.detail || `Document ${operation} failed with ${response.status}`,
    );
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return response.json();
}

export function archiveDocument(options = {}) {
  return mutateDocumentLifecycle({ ...options, operation: "archive" });
}

export function restoreDocument(options = {}) {
  return mutateDocumentLifecycle({ ...options, operation: "restore" });
}

export async function createEditableDocumentDelivery({
  documentId,
  projectId,
  expectedRevision,
  formats = ["markdown", "html"],
  fetchImpl = fetch,
} = {}) {
  if (!documentId) throw new Error("documentId is required");
  if (!Number.isInteger(expectedRevision)) throw new Error("expectedRevision is required");
  if (!Array.isArray(formats) || formats.length === 0) throw new Error("formats are required");
  const response = await fetchImpl(documentDeliveryUrl(projectId), {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      document_id: documentId,
      expected_document_revision: expectedRevision,
      formats,
    }),
  });
  if (!response.ok) {
    const payload = await responseJsonOrEmpty(response);
    const reason = payload?.reason || payload?.detail || `status ${response.status}`;
    throw new Error(`Document delivery failed: ${reason}`);
  }
  return response.json();
}

export async function loadEditableDocumentDeliveryArtifact({
  deliveryId,
  format,
  projectId,
  fetchImpl = fetch,
} = {}) {
  if (!deliveryId) throw new Error("deliveryId is required");
  if (!format) throw new Error("format is required");
  const response = await fetchImpl(documentDeliveryArtifactUrl(deliveryId, format, projectId), {
    headers: { Accept: "application/octet-stream" },
  });
  if (!response.ok) throw new Error(`Document delivery artifact failed with ${response.status}`);
  const disposition = response.headers?.get?.("Content-Disposition") || "";
  const match = disposition.match(/filename="([^"]+)"/i);
  return {
    blob: await response.blob(),
    fileName: match?.[1] || `${deliveryId}.${format === "markdown" ? "md" : format}`,
  };
}

export async function loadEditableDocumentRevisions({
  documentId,
  projectId,
  fetchImpl = fetch,
} = {}) {
  if (!documentId) {
    throw new Error("documentId is required");
  }
  const response = await fetchImpl(documentRevisionsUrl(documentId, projectId), {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Document revisions failed with ${response.status}`);
  }
  return response.json();
}
