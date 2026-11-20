import { useCallback, useMemo, useRef, useState } from 'react';
import { userStorageKey } from '../api/deviceTransport';

const DRAFT_KEY = 'chriptmas-workbench-draft';
const intents = [null, 'remember', 'ask', 'do', 'inspiration'];

function textDraft(value, projectId) {
  if (!value || typeof value.text !== 'string') return undefined;
  return {
    projectId, text: value.text,
    selection: intents.includes(value.selection) ? value.selection : null,
    locked: value.locked === true,
    scopeTag: typeof value.scopeTag?.label === 'string' && typeof value.scopeTag?.tag === 'string'
      ? { label: value.scopeTag.label, tag: value.scopeTag.tag } : null,
  };
}

function readDraft(key, projectId) {
  try {
    const value = JSON.parse(globalThis.localStorage?.getItem(key) || 'null');
    return value?.projectId === projectId ? textDraft(value, projectId) : undefined;
  } catch { return undefined; }
}

function persistedDraft(value, projectId) {
  const text = textDraft(value, projectId);
  return text?.text || text?.selection || text?.scopeTag ? text : undefined;
}

function sameFiles(left, right) {
  const previous = left?.files || [], current = right?.files || [];
  return previous.length === current.length && previous.every((file, index) => file === current[index]);
}

export function useWorkbenchDraft(projectId, userEpoch = 0, scopeKind = 'personal') {
  const space = userStorageKey(DRAFT_KEY);
  const key = `${space}:${scopeKind === 'personal' ? '' : `${encodeURIComponent(scopeKind)}:`}${encodeURIComponent(projectId)}`;
  const epoch = useRef(userEpoch);
  epoch.current = userEpoch;
  const memory = useRef({ space, userEpoch, drafts: new Map() });
  if (memory.current.space !== space || memory.current.userEpoch !== userEpoch) {
    memory.current = { space, userEpoch, drafts: new Map() };
  }
  const drafts = memory.current.drafts;
  const session = useMemo(() => {
    const saved = readDraft(key, projectId), cached = drafts.get(key);
    const last = JSON.stringify(persistedDraft(cached, projectId)) === JSON.stringify(persistedDraft(saved, projectId)) ? cached : saved;
    drafts.set(key, last);
    return { last };
  }, [key, projectId, userEpoch, drafts]);
  const activeSession = useRef(session);
  activeSession.current = session;
  const [stored, setStored] = useState(() => ({ session, value: session.last }));
  let current = stored;
  if (stored.session !== session) {
    current = { session, value: session.last };
    setStored(current);
  }
  const saveDraft = useCallback(value => {
    // 空间切换后忽略旧页面回调，项目间跳转仍结算原项目已接受的输入。
    if (epoch.current !== userEpoch || userStorageKey(DRAFT_KEY) !== space) return;
    // 离开的输入框只结算自己保存的草稿，后续页面的新编辑优先。
    if (activeSession.current !== session
      && (JSON.stringify(persistedDraft(readDraft(key, projectId), projectId)) !== JSON.stringify(persistedDraft(session.last, projectId))
        || !sameFiles(drafts.get(key), session.last))) return;
    const normalized = textDraft(value, projectId), files = value?.files || [];
    const text = persistedDraft(value, projectId);
    // 附件只属于当前 AppRouter 实例，浏览器持久化仍只写文字与动作。
    const next = normalized && (text || files.length) ? { ...normalized, files: [...files] } : undefined;
    try {
      if (text) globalThis.localStorage?.setItem(key, JSON.stringify(text));
      else globalThis.localStorage?.removeItem(key);
    } catch { /* 浏览器存储不可用时，当前输入框继续保留文字。 */ }
    drafts.set(key, next);
    session.last = next;
    setStored(previous => previous.session === session ? { session, value: next } : previous);
  }, [key, projectId, space, userEpoch, session, drafts]);
  return { draft: current.value, saveDraft, draftKey: `${key}:${userEpoch}` };
}
