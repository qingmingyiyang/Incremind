import { expect, it } from 'vitest';
import { websiteFailure, websiteFailureEligible, websiteLoginRoute, websiteReceiptReturn } from '@src/features/workbench/websiteFailure';

const memory = { state: 'failed', item_id: 'original-one', error: 'processing_failed' };
const original = { id: 'original-one', project_id: 'inbox', input_kind: 'link', status: 'failed', error: 'bilibili_metadata_unavailable' };

it('resolves the original site diagnosis under a legacy receipt', () => {
  expect(websiteFailure(memory, original, 'inbox')).toEqual({ platform: 'bilibili', reason: 'B站读取失败' });
});

it.each(['xiaohongshu_page_unavailable', 'xiaohongshu_metadata_unavailable'])('identifies the Xiaohongshu site failure %s', error => {
  expect(websiteFailure(memory, { ...original, error }, 'inbox')).toEqual({ platform: 'xiaohongshu', reason: '小红书未读取' });
});

it.each(['bilibili_video_unavailable', 'bilibili_asr_unavailable', 'xiaohongshu_video_transcription_failed', 'unsupported_media_url', 'model_not_configured'])('preserves other recovery paths %s', error => {
  expect(websiteFailure(memory, { ...original, error }, 'inbox')).toBeNull();
});

it.each([{ id: 'different' }, { project_id: 'another' }, { status: 'processing' }, { input_kind: 'text' }, { document_id: 'organized' }])('rejects a changed or unrelated original %s', changes => {
  expect(websiteFailure(memory, { ...original, ...changes }, 'inbox')).toBeNull();
});

it('keeps the project, thread and original turn when entering website settings', () => {
  expect(websiteLoginRoute({ id: 'turn-one', thread_id: 'thread-one' }, 'inbox', 'xiaohongshu'))
    .toEqual({ section: 'connect', platform: 'xiaohongshu', project_id: 'inbox', return_turn_id: 'turn-one', return_thread_id: 'thread-one' });
});

it('returns to the same receipt and requires an intact website route', () => {
  const params = new URLSearchParams(websiteLoginRoute({ id: 'turn-one', thread_id: 'thread-one' }, 'inbox', 'xiaohongshu'));
  expect(websiteReceiptReturn(params, 'inbox')).toEqual({ project_id: 'inbox', thread_id: 'thread-one', turn_id: 'turn-one' });
  params.delete('return_thread_id');
  expect(websiteReceiptReturn(params, 'inbox')).toBeNull();
});

it('keeps direct ASR errors on their recovery path and accepts fixed site values', () => {
  expect(websiteFailureEligible({ ...memory, error: 'bilibili_asr_unavailable' })).toBe(false);
  expect(websiteFailureEligible(memory)).toBe(true);
  expect(websiteLoginRoute({ id: 'turn-one', thread_id: 'thread-one' }, 'inbox', 'https://example.com')).toBeNull();
});

it.each(['xiaohongshu_page_unavailable', 'xiaohongshu_metadata_unavailable'])('preserves the bound image and link site diagnosis %s', error => {
  expect(websiteFailure(memory, { ...original, input_kind: 'image', error }, 'inbox'))
    .toEqual({ platform: 'xiaohongshu', reason: '小红书未读取' });
});

it.each(['bilibili_metadata_unavailable', 'vision_remote_disabled', 'image_processing_failed'])('keeps unrelated image errors out of website login %s', error => {
  expect(websiteFailure(memory, { ...original, input_kind: 'image', error }, 'inbox')).toBeNull();
});
