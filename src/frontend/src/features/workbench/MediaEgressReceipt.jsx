import { useEffect, useRef, useState } from 'react';
import { Button } from '../../shared/ui';
import { deviceIdentity, isDeviceIdentity } from '../../shared/api/deviceTransport';
import { workspaceApi } from '../../shared/api/workspaceApi';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { libraryApi } from '../library/libraryApi';
import { DEEPSEEK_ASR, DEEPSEEK_VISION_MODEL, deepSeekVisionConnection, personalDeepSeekGeneration, selectConnectionPurpose } from '../settings/deepseekPurpose';
import { providerConnectionsApi } from '../settings/providerConnectionsApi';
import { saveEgress } from '../settings/modelEgress';
import { settingsApi } from '../settings/settingsApi';
import { asrRecovery, mediaAsrFailure, mediaRecoveryPurpose, sameAsrRecovery } from './mediaAsrRecovery';
import { workbenchErrorMessage } from './workbenchApi';

const labels = { asr: '开启外发并转写', vision: '开启外发并识图' };

async function readMediaRecovery(project, memory, signal) {
  const [settings, items, policy] = await Promise.all([
    settingsApi.load(), workspaceApi.list(project), libraryApi.sourcePrivacy(project, memory.item_id, { signal }),
  ]);
  const item = items.items?.find(row => row.id === memory.item_id && row.project_id === project);
  const code = memory.error === 'processing_failed' ? item?.error : memory.error;
  const purpose = mediaRecoveryPurpose(code) || (mediaAsrFailure(code) ? 'asr' : null);
  const model = settings.model;
  if (!purpose || !item || item.document_id || !['failed', 'staged'].includes(item.status)
      || policy.source_type !== 'original_item' || policy.source_id !== item.id
      || policy.source_revision !== item.revision || !Array.isArray(policy.allowed_purposes) || !policy.allowed_purposes.includes('generation')
      || !Array.isArray(settings.privacy?.private_projects) || settings.privacy.private_projects.includes(project)
      || !model?.[purpose]) return null;
  if (purpose === 'asr') {
    if (mediaAsrFailure(code)) return { purpose, item, model, reason: code };
    const recovery = asrRecovery(model);
    if (recovery) return { purpose, item, model, ...recovery };
    return { purpose, item, model, reason: !model.asr.has_api_key
      ? model.asr.enabled ? 'media_asr_credential_unavailable' : 'media_asr_not_configured' : code };
  }
  if (model.vision.server_managed) return null;
  if (model.vision.mode === 'remote' && model.vision.allow_remote === true && model.vision.has_api_key) return null;
  const connections = (await providerConnectionsApi.list(signal)).items;
  if (!Array.isArray(connections)) return null;
  const connection = deepSeekVisionConnection(connections, model.generation);
  const external = model.vision.has_api_key === true && model.vision.provider_connection?.available !== false
    && Boolean(model.vision.base_url && model.vision.model);
  if (!connection && !(external && personalDeepSeekGeneration(model))) return null;
  return { purpose, item, model, connection, adopt: !external };
}

export function MediaEgressReceipt({ turn, projectId, retry, disabled, children }) {
  const memory = turn.receipt.remember;
  const actor = deviceIdentity();
  const gate = useRequestScope(`${actor.key}:${actor.revision}:${projectId}:${turn.id}:${memory.item_id}:${memory.error}`);
  const { scope } = gate;
  const [offer, setOffer] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const pending = useRef(false);
  const eligible = memory.state === 'failed' && memory.item_id && !memory.document_id
    && (mediaRecoveryPurpose(memory.error) || mediaAsrFailure(memory.error) || memory.error === 'processing_failed');
  useEffect(() => {
    if (!eligible) return;
    const controller = new AbortController();
    const token = gate.issue('read', scope);
    readMediaRecovery(projectId, memory, controller.signal).then(value => {
      if (gate.isCurrent(token) && isDeviceIdentity(actor)) setOffer({ scope, value });
    }).catch(() => {});
    return () => { controller.abort(); gate.invalidate('read'); };
  }, [eligible, scope]);
  const prepared = offer?.scope === scope ? offer.value : null;
  async function recover() {
    const token = gate.issue('recover', scope);
    if (!token || pending.current || disabled) return;
    pending.current = true;
    const current = () => gate.isCurrent(token) && isDeviceIdentity(actor);
    setBusy(true); setError(false);
    try {
      const fresh = await readMediaRecovery(projectId, memory);
      if (!current()) return;
      if (fresh?.purpose !== prepared.purpose || fresh.item.revision !== prepared.item.revision) throw new Error('media_recovery_changed');
      const { model, purpose } = fresh;
      if (purpose === 'asr') {
        if (fresh.unavailable || fresh.adopt !== prepared.adopt || !sameAsrRecovery(prepared.model, model)) {
          throw new Error('media_recovery_changed');
        }
        const selection = fresh.adopt ? await settingsApi.saveAsrProvider(DEEPSEEK_ASR) : model.asr;
        if (!current()) return;
        await settingsApi.enableAsr(selection, { current });
      } else {
        if (fresh.adopt) {
          model.vision = await selectConnectionPurpose(fresh.connection, 'vision', DEEPSEEK_VISION_MODEL,
            model.vision.revision, model.generation_mode.revision);
        }
        if (!current()) return;
        if (model.vision.mode !== 'remote') {
          model.vision = await settingsApi.saveVisionMode({ mode: 'remote', expectedRevision: model.vision.mode_revision });
        }
        if (!current()) return;
        await saveEgress(settingsApi, model, purpose, true);
      }
      if (current()) await retry(turn, projectId);
    } catch (failure) {
      if (current()) setError(failure.code === 'provider_operation_pending' ? '查看设置中的待处理连接' : '设置未完成 · 重试');
    } finally {
      pending.current = false;
      if (current()) setBusy(false);
    }
  }
  if (!prepared) return children;
  if (prepared.unavailable) return <span role="alert">{workbenchErrorMessage(prepared.unavailable)}</span>;
  if (prepared.reason) return <div className="workbench-original-status">
    <span role="alert">{workbenchErrorMessage(prepared.reason)}</span>
    <Button variant="link" disabled={disabled} onClick={() => retry(turn, projectId)}>重试</Button>
  </div>;
  return <div className="workbench-first-receipt">
    <Button variant="primary" title={error || undefined} disabled={disabled || busy} onClick={recover}>{labels[prepared.purpose]}</Button>
    {error && <span role="alert">{error}</span>}
  </div>;
}
