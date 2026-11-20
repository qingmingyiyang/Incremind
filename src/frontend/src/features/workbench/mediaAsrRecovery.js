import { personalDeepSeekGeneration } from '../settings/deepseekPurpose';

const purposes = { asr_unavailable: 'asr', bilibili_asr_unavailable: 'asr', xiaohongshu_asr_unavailable: 'asr',
  image_remote_disabled: 'vision', vision_remote_disabled: 'vision' };

export const mediaRecoveryPurpose = code => Object.hasOwn(purposes, code) ? purposes[code] : null;
export const mediaAsrFailure = code => ['bilibili_video_unavailable', 'xiaohongshu_video_unavailable',
  'bilibili_video_transcription_failed', 'xiaohongshu_video_transcription_failed',
  'media_asr_credentials_rejected', 'media_asr_access_denied'].includes(code);

export function asrRecovery(model) {
  const row = model.asr;
  if (row.server_managed && row.available === false) {
    return { unavailable: row.unavailable_reason || 'server_model_purpose_unavailable' };
  }
  if (row.enabled && row.egress_manifest?.consented === true) return null;
  if (row.has_api_key === true && row.available !== false) return { adopt: false };
  if (row.server_managed || row.settings_revision !== 0 || !personalDeepSeekGeneration(model)) return null;
  return { adopt: true };
}

export function sameAsrRecovery(before, after) {
  return ['provider_id', 'settings_revision', 'secret_generation', 'server_managed'].every(
    field => before.asr[field] === after.asr[field])
    && before.asr.egress_manifest?.manifest_id === after.asr.egress_manifest?.manifest_id;
}
