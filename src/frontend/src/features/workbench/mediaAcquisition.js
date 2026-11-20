const methods = {
  official_subtitle: { text: '字幕', description: '官方字幕已读取' },
  hy_asr: { text: 'Hy-ASR', description: 'Hy-ASR 已转写' },
  deepseek_asr: { text: 'DeepSeek', description: 'DeepSeek 已转写' },
  local_asr: { text: '本机', description: '本机已转写' },
  public_html_video_hy_asr: { text: 'Hy-ASR', description: 'Hy-ASR 已转写' },
  public_html_video_deepseek_asr: { text: 'DeepSeek', description: 'DeepSeek 已转写' },
  public_html_video_local_asr: { text: '本机', description: '本机已转写' },
};

export function mediaAcquisition(method) {
  if (typeof method !== 'string' || !Object.hasOwn(methods, method)) return null;
  return methods[method];
}
