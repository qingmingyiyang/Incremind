const errors = {
  bilibili_metadata_unavailable: { platform: 'bilibili', reason: 'B站读取失败' },
  xiaohongshu_page_unavailable: { platform: 'xiaohongshu', reason: '小红书未读取' },
  xiaohongshu_metadata_unavailable: { platform: 'xiaohongshu', reason: '小红书未读取' },
};

export function websiteFailureEligible(memory) {
  return memory?.state === 'failed' && Boolean(memory.item_id) && !memory.document_id
    && (memory.error === 'processing_failed' || Object.hasOwn(errors, memory.error));
}

export function websiteFailure(memory, item, project) {
  if (memory?.state !== 'failed' || memory.document_id || !item || item.id !== memory.item_id
    || item.project_id !== project || item.status !== 'failed' || item.document_id) return null;
  const diagnosis = Object.hasOwn(errors, item.error) ? errors[item.error] : null;
  return item.input_kind === 'link' || item.input_kind === 'image' && diagnosis?.platform === 'xiaohongshu' ? diagnosis : null;
}

export function websiteLoginRoute(turn, projectId, platform) {
  if (!['bilibili', 'xiaohongshu'].includes(platform)) return null;
  return { section: 'connect', platform, project_id: projectId,
    return_turn_id: turn.id, return_thread_id: turn.thread_id };
}

export function websiteReceiptReturn(params, projectId) {
  const thread = params.get('return_thread_id'), turn = params.get('return_turn_id');
  if (params.get('section') !== 'connect' || !['bilibili', 'xiaohongshu'].includes(params.get('platform'))
    || ![thread, turn].every(value => typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9._~-]{0,127}$/.test(value))) return null;
  return { project_id: projectId, thread_id: thread, turn_id: turn };
}
