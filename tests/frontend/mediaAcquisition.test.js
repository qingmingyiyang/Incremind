import { expect, it } from 'vitest';
import { mediaAcquisition } from '@src/features/workbench/mediaAcquisition';

it.each([
  ['official_subtitle', '字幕', '官方字幕已读取'], ['hy_asr', 'Hy-ASR', 'Hy-ASR 已转写'],
  ['deepseek_asr', 'DeepSeek', 'DeepSeek 已转写'], ['local_asr', '本机', '本机已转写'],
  ['public_html_video_hy_asr', 'Hy-ASR', 'Hy-ASR 已转写'],
  ['public_html_video_deepseek_asr', 'DeepSeek', 'DeepSeek 已转写'],
  ['public_html_video_local_asr', '本机', '本机已转写'],
])('names the saved acquisition %s', (method, text, description) => {
  expect(mediaAcquisition(method)).toEqual({ text, description });
});

it.each([null, undefined, 'public_html_note', 'some-provider', {}, []])('omits an unrecognized acquisition %j', value => {
  expect(mediaAcquisition(value)).toBeNull();
});
