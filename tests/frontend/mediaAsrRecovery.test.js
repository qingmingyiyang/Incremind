import { expect, it } from 'vitest';
import { asrRecovery, mediaAsrFailure, mediaRecoveryPurpose, sameAsrRecovery } from '@src/features/workbench/mediaAsrRecovery';
import { workbenchErrorMessage } from '@src/features/workbench/workbenchApi';

const model = asr => ({ generation_mode: { mode: 'api' }, generation: { provider: 'openai', configured: true,
  has_api_key: true, base_url: 'https://api.deepseek.com/v1', revision: 4 }, asr: { provider_id: 'tokenhub-asr',
  settings_revision: 0, enabled: false, has_api_key: false, available: true,
  egress_manifest: { manifest_id: 'sample-manifest', consented: false }, ...asr } });

it.each(['asr_unavailable', 'bilibili_asr_unavailable', 'xiaohongshu_asr_unavailable'])(
  'offers transcription recovery for a configuration failure %s', reason => {
    expect(mediaRecoveryPurpose(reason)).toBe('asr');
  });

it.each(['bilibili_audio_download_failed', 'xiaohongshu_video_download_failed', 'asr_processing_failed',
  'source_private', 'server_model_credential_unavailable', 'bilibili_subtitle_failed'])(
  'keeps the actual failure for %s', reason => { expect(mediaRecoveryPurpose(reason)).toBeNull(); });

it('uses an existing official connection on an untouched transcription selection', () => {
  expect(asrRecovery(model())).toEqual({ adopt: true });
});

it.each(['tokenhub-asr', 'deepseek'])('retains the selected %s provider with its credential', provider => {
  const value = model({ provider_id: provider, settings_revision: 7, has_api_key: true });
  value.generation.has_api_key = false;
  expect(asrRecovery(value)).toEqual({ adopt: false });
});

it('retains a changed transcription selection when its credential is absent', () => {
  expect(asrRecovery(model({ settings_revision: 2 }))).toBeNull();
});

it('keeps an enabled and consented service on its normal failure path', () => {
  expect(asrRecovery(model({ has_api_key: true, enabled: true,
    egress_manifest: { manifest_id: 'sample-manifest', consented: true } }))).toBeNull();
});

it('opens the assigned shared service without adopting a personal connection', () => {
  expect(asrRecovery(model({ server_managed: true, available: true, has_api_key: true }))).toEqual({ adopt: false });
});

it('shows the real missing shared allocation', () => {
  expect(asrRecovery(model({ server_managed: true, available: false,
    unavailable_reason: 'server_model_purpose_unavailable' }))).toEqual({ unavailable: 'server_model_purpose_unavailable' });
});

it('keeps a shared credential failure distinct from an absent allocation', () => {
  expect(asrRecovery(model({ server_managed: true, available: false,
    unavailable_reason: 'server_model_credential_unavailable' }))).toEqual({ unavailable: 'server_model_credential_unavailable' });
});

it('requires an official personal connection for a first adoption', () => {
  const value = model();
  value.generation.base_url = 'https://example.invalid/v1';
  expect(asrRecovery(value)).toBeNull();
});

it.each(['provider_id', 'settings_revision', 'secret_generation', 'server_managed'])(
  'refuses a changed %s between the offer and click', field => {
    const before = model({ secret_generation: 2, server_managed: false });
    const after = structuredClone(before);
    after.asr[field] = field === 'provider_id' ? 'deepseek' : field === 'server_managed' ? true : 8;
    expect(sameAsrRecovery(before, after)).toBe(false);
  });

it('accepts the same current selection and refuses a replaced manifest', () => {
  const before = model();
  expect(sameAsrRecovery(before, structuredClone(before))).toBe(true);
  const after = model();
  after.asr.egress_manifest.manifest_id = 'replaced-manifest';
  expect(sameAsrRecovery(before, after)).toBe(false);
});

it.each([
  ['media_asr_credentials_rejected', '转写密钥失效 · 查看设置'],
  ['media_asr_access_denied', '转写权限不足 · 查看设置'],
  ['bilibili_video_unavailable', '音频读取失败 · 重试'],
  ['xiaohongshu_video_unavailable', '视频读取失败 · 重试'],
  ['bilibili_video_transcription_failed', '转写失败 · 重试'],
  ['xiaohongshu_video_transcription_failed', '转写失败 · 重试'],
])('shows the actual processing reason %s', (code, message) => {
  expect(mediaAsrFailure(code)).toBe(true);
  expect(mediaRecoveryPurpose(code)).toBeNull();
  expect(workbenchErrorMessage(code)).toBe(message);
});
