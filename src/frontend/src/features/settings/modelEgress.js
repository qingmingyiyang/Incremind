// 各用途外发开关的保存；设置页模型组与设置首屏共用同一条写入路径
export function saveEgress(api, model, purpose, enabled) {
  const row = model[purpose] || { revision: 0, enabled: false, allow_remote: false };
  if (purpose === 'asr') return enabled ? api.enableAsr() : api.disableAsr();
  if (purpose === 'generation' && model.generation_mode.mode === 'subscription') return api.toggleSubscription(enabled, row.revision);
  return api.saveModel({ purpose, serverManaged: row.server_managed === true, baseUrl: row.base_url, model: row.model, apiKey: '', enabled: enabled || row.enabled === true, allowRemote: enabled, expectedRevision: row.revision });
}
