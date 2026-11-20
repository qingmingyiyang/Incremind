import { providerConnectionsApi } from './providerConnectionsApi';
import { beginProviderOperation, finishProviderOperation, markProviderOperation } from './providerOperationJournal';
import { userStorageKey } from '../../shared/api/deviceTransport';

export const DEEPSEEK_VISION_MODEL = 'deepseek-flash';
export const HY_ASR = 'tokenhub-asr';
export const DEEPSEEK_ASR = 'deepseek';

export function officialDeepSeekAddress(value) {
  if (!value || !URL.canParse(value)) return false;
  const url = new URL(value);
  return url.protocol === 'https:' && url.hostname === 'api.deepseek.com' && !url.port
    && ['', '/v1', '/beta'].includes(url.pathname.replace(/\/+$/, ''))
    && !url.username && !url.password && !url.search && !url.hash;
}

export function personalDeepSeekGeneration(model) {
  const row = model?.generation;
  return model?.generation_mode?.mode === 'api' && row?.provider === 'openai'
    && row.configured === true && row.has_api_key === true && row.server_managed !== true
    && row.provider_connection?.available !== false && officialDeepSeekAddress(row.base_url);
}

export function deepSeekVisionConnection(items, generation) {
  const eligible = item => item.enabled === true && item.has_api_key === true
    && officialDeepSeekAddress(item.base_url) && Array.isArray(item.models) && item.models.includes(DEEPSEEK_VISION_MODEL);
  return items.find(item => item.id === generation?.provider_connection?.id && eligible(item)) || items.find(eligible);
}

async function withProviderOperation(kind, target, purpose, operation) {
  const id = `operation-${crypto.randomUUID()}`;
  const command = beginProviderOperation(userStorageKey('provider-operations-v1'), { id, kind, target, purpose });
  markProviderOperation(command, 'sending');
  try {
    const result = await operation(id);
    finishProviderOperation(command);
    return result;
  } catch (error) {
    if (error.status && error.status < 500 && error.detail !== 'provider_connection_operation_already_recorded') {
      const result = await providerConnectionsApi.cancelOperation(id);
      if (result.status === 'cancelled') finishProviderOperation(command);
      else markProviderOperation(command, 'unknown');
    } else markProviderOperation(command, 'unknown');
    throw error;
  }
}

export function selectConnectionPurpose(connection, purpose, model, configurationRevision, modeRevision) {
  return withProviderOperation('selection', connection.id, purpose, operationId => providerConnectionsApi.select(connection.id, {
    purpose, model, operation_id: operationId, expected_revision: connection.revision,
    expected_configuration_revision: configurationRevision, expected_mode_revision: modeRevision,
  }));
}

export async function connectDeepSeekGeneration({ row, generationMode, baseUrl, model, key, current }) {
  const items = (await providerConnectionsApi.list()).items;
  if (!current()) return null;
  const previous = row.provider_connection?.id
    ? items.find(connection => connection.id === row.provider_connection.id && officialDeepSeekAddress(connection.base_url))
    : items.find(connection => connection.enabled && connection.has_api_key && connection.name === 'DeepSeek'
      && connection.base_url === baseUrl && connection.models.includes(model) && connection.uses.length === 0);
  if (row.provider_connection?.id && !previous) throw Object.assign(new Error('连接已变化 · 重新读取'), { status: 409 });
  if (previous && !key && previous.models.includes(model) && previous.models.includes(DEEPSEEK_VISION_MODEL)) {
    return selectConnectionPurpose(previous, 'generation', model, row.revision, generationMode.revision);
  }
  const connectionId = previous?.id || `connection-${crypto.randomUUID()}`;
  const connection = await withProviderOperation('save', connectionId, null, operationId => providerConnectionsApi.save(connectionId, {
    name: previous?.name || 'DeepSeek', base_url: baseUrl, models: [...new Set([...(previous?.models || []), model, DEEPSEEK_VISION_MODEL])],
    api_key: key, expected_revision: previous?.revision ?? 0, operation_id: operationId,
  }));
  if (!current()) return null;
  return selectConnectionPurpose(connection, 'generation', model, row.revision, generationMode.revision);
}
