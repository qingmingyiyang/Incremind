// petMoodStore.js — 桌面宠物 mood 状态管理
// 默认 mood 用于非Electron预览；正式pet由Electron main通过IPC投影脱敏状态。
//
// mood 与 MemoryPersonaCard 的 POSE_BY_MOOD 对齐，
// 确保宠物窗和首页小熊卡片使用同一套 pose 素材。

// ── Mood 类型枚举（可扩展）──
// 与 MemoryPersonaCard.jsx 的 POSE_BY_MOOD key 对齐
export const PET_MOOD = Object.freeze({
  CALM: "calm",
  FOCUSED: "focused",
  CURIOUS: "curious",
  ANALYZING: "analyzing",
  IDLE: "idle",
  // 后续扩展预留：
  // RUNNING: "running",        // 正在处理记忆
  // CELEBRATING: "celebrating", // 有新记忆入库
  // TIRED: "tired",            // 长时间无新记忆
});

const MASCOT_ASSET_ROOT = `${import.meta.env.BASE_URL}mascots/`;

// ── Mood → pose 素材映射 ──
// 与 MemoryPersonaCard.jsx 的 BEAR_CARD_POSES 对齐
const PET_POSE_ASSETS = Object.freeze({
  [PET_MOOD.CALM]: `${MASCOT_ASSET_ROOT}bear_memory_card_04_right_relaxed_lean.webp`,
  [PET_MOOD.FOCUSED]: `${MASCOT_ASSET_ROOT}bear_memory_card_01_left_arms_crossed.webp`,
  [PET_MOOD.CURIOUS]: `${MASCOT_ASSET_ROOT}bear_memory_card_02_right_arms_crossed.webp`,
  [PET_MOOD.ANALYZING]: `${MASCOT_ASSET_ROOT}bear_memory_card_03_left_adjust_glasses.webp`,
  [PET_MOOD.IDLE]: `${MASCOT_ASSET_ROOT}bear_memory_card_04_right_relaxed_lean.webp`,
});

// ── Mood → 用户化标签 ──
const PET_MOOD_LABELS = Object.freeze({
  [PET_MOOD.CALM]: "安静偏亮",
  [PET_MOOD.FOCUSED]: "专注",
  [PET_MOOD.CURIOUS]: "好奇",
  [PET_MOOD.ANALYZING]: "正在识别",
  [PET_MOOD.IDLE]: "等待中",
});

// ── 默认 mood ──
const DEFAULT_MOOD = PET_MOOD.CALM;

/** 返回尚未完成后端同步时使用的本地安全外观。 */
export function getPetMood(_options = {}) {
  const mood = DEFAULT_MOOD;
  return {
    mood,
    label: PET_MOOD_LABELS[mood] || "安静偏亮",
    poseSrc: PET_POSE_ASSETS[mood] || PET_POSE_ASSETS[DEFAULT_MOOD],
  };
}

export const PET_MOOD_VALUES = Object.freeze(Object.values(PET_MOOD));

export function subscribeCompanionState(listener, api = globalThis.electronAPI) {
  if (typeof listener !== "function" || typeof api?.subscribeCompanionState !== "function") {
    return () => {};
  }
  return api.subscribeCompanionState((projection) => {
    const allowedKeys = new Set(["state", "mood", "revision", "animation_key"]);
    if (!projection || typeof projection !== "object" || Array.isArray(projection) || Object.keys(projection).some((key) => !allowedKeys.has(key))) return;
    if (!["booting", "ready", "working", "attention", "offline", "speaking", "sleeping", "warning"].includes(projection.state)) return;
    if (!PET_MOOD_VALUES.includes(projection.mood)) return;
    if (projection.animation_key !== undefined && !["idle", "talk", "listen", "sleep", "warn", "offline", "drag", "falling", "hang_left", "hang_right"].includes(projection.animation_key)) return;
    listener({
      state: projection.state,
      mood: projection.mood,
      revision: Number(projection.revision) || 0,
      ...(projection.animation_key ? { animation_key: projection.animation_key } : {}),
    });
  });
}
