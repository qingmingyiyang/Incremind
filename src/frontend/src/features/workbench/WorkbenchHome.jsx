import { useEffect, useRef, useState } from 'react';
import { Button, StatusDot } from '../../shared/ui';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { deviceIdentity, isDeviceIdentity, userStorageKey } from '../../shared/api/deviceTransport';
import { libraryApi } from '../library/libraryApi';
import { SkillImportCounts } from '../library/SkillImportPanel';
import '../library/WeeklyReview.css';
import { workbenchApi } from './workbenchApi';
import { threadTitle } from './WorkbenchHistory';

const FIRST_USE_PROJECTS = 4;

async function checkFirstUse(projectIds, signal) {
  for (const project of projectIds) {
    if (signal.aborted) return false;
    const threads = await workbenchApi.threads(project, { signal });
    if (!Array.isArray(threads?.items) || threads.items.length) return false;
    const originals = await libraryApi.list('source', project, { signal });
    if (!Array.isArray(originals?.items) || originals.items.length) return false;
    const insights = await libraryApi.list('insight', project, { signal });
    if (!Array.isArray(insights?.items) || insights.items.length) return false;
  }
  return true;
}

// 首页静止画面在输入框下方最多两行：有待确认时去逐条确认，有对话时接着聊最近一条。
// 四层数量和最近原件在资料库，全部对话在对话页顶部的全部对话入口。
export function WorkbenchHome({ projectId, projects, threads, threadListReady, onNavigate, onSample, onImport, sampleDisabled, hasDraft }) {
  const actor = deviceIdentity();
  const requests = useRequestScope(`${userStorageKey(projectId)}:${actor.revision}`), scope = requests.scope;
  const [loaded, setLoaded] = useState(null), [refresh, setRefresh] = useState(0);
  const [firstRead, setFirstRead] = useState(null);
  const [imports, setImports] = useState(null);
  const importButton = useRef(null), syncButton = useRef(null), committedFocus = useRef(null);
  const value = loaded?.scope === scope ? loaded : null;
  const { pending, sourceCount } = value || {};
  const otherProjects = projects.filter(item => item.id !== projectId).map(item => item.id).join('\0');
  const firstKey = `${scope}:${otherProjects}`;
  const mayBeFirst = threadListReady && projectId === 'default' && projects.length > 0 && !threads.length
    && sourceCount === 0 && value?.insightCount === 0;

  useEffect(() => {
    const token = requests.issue('home', scope), controller = new AbortController();
    const read = layer => libraryApi.list(layer, projectId, { signal: controller.signal });
    // 原件只用于判断首次使用，首页不再列出
    Promise.allSettled([read('insight'), read('source')]).then(([insights, sources]) => {
      if (!requests.isCurrent(token) || !isDeviceIdentity(actor)) return;
      const items = result => result.status === 'fulfilled' && Array.isArray(result.value?.items) ? result.value.items : null;
      setLoaded({ scope,
        insightCount: items(insights)?.length ?? null,
        pending: items(insights)?.filter(item => item.state === 'pending') ?? null,
        sourceCount: items(sources)?.length ?? null });
    });
    return () => { controller.abort(); requests.invalidate('home'); };
  }, [projectId, scope, refresh]);

  useEffect(() => {
    if (!mayBeFirst) return;
    const ids = otherProjects ? otherProjects.split('\0') : [];
    if (ids.length > FIRST_USE_PROJECTS) return;
    const token = requests.issue('first-use', scope), controller = new AbortController();
    checkFirstUse(ids, controller.signal).then(first => {
      if (requests.isCurrent(token) && isDeviceIdentity(actor)) setFirstRead({ scope, key: firstKey, first });
    }).catch(() => {
      if (requests.isCurrent(token) && isDeviceIdentity(actor)) setFirstRead({ scope, key: firstKey, first: false });
    });
    return () => { controller.abort(); requests.invalidate('first-use'); };
  }, [mayBeFirst, firstKey, scope]);

  const fresh = mayBeFirst && firstRead?.scope === scope && firstRead.key === firstKey && firstRead.first;
  useEffect(() => {
    if (!fresh) return;
    const token = requests.issue('imports', scope), controller = new AbortController();
    libraryApi.skillImports(controller.signal).then(value => {
      if (requests.isCurrent(token) && isDeviceIdentity(actor)) setImports({ scope, value });
    }).catch(() => {
      if (!controller.signal.aborted && requests.isCurrent(token) && isDeviceIdentity(actor)) setImports({ scope, error: true });
    });
    return () => { controller.abort(); requests.invalidate('imports'); };
  }, [fresh, scope, refresh]);
  const imported = imports?.scope === scope ? imports : null;
  const current = () => requests.isScopeCurrent(scope) && isDeviceIdentity(actor);
  const restoreImportFocus = () => {
    if (current()) (syncButton.current || importButton.current)?.focus();
  };
  useEffect(() => {
    if (committedFocus.current !== scope || !imported?.value?.counts.total || !syncButton.current) return;
    committedFocus.current = null;
    // 上传完成后入口会被替换；用户已转去编辑时保留其焦点。
    if (document.activeElement === document.body || document.activeElement === importButton.current) restoreImportFocus();
  }, [imported, scope]);
  const settings = () => current() && onNavigate?.('settings', { section: 'connect', focus: 'sync' });
  const latest = threads[0];
  const review = () => onNavigate?.('library', { layer: 'insight', filter: 'pending_memory', review: '1' });
  return <>
    {fresh && !hasDraft && imported?.value && <div className="workbench-first-action">
      {imported.value.counts.total > 0 ? <><SkillImportCounts counts={imported.value.counts}/>
        <Button ref={syncButton} variant="link" onClick={settings}>同步</Button></> : <>
        <Button ref={importButton} variant="link" disabled={sampleDisabled} onClick={() => onImport?.({
          restoreFocus: restoreImportFocus,
          onCommitted: () => { if (current()) { committedFocus.current = scope; setRefresh(value => value + 1); } },
          onSettings: () => current() && onNavigate?.('settings', { section: 'connect' }),
        })}>导入技能</Button>
        <Button variant="link" disabled={sampleDisabled} onClick={onSample}>放一篇示例</Button></>}
    </div>}
    {fresh && imported?.error && <div role="alert" className="workbench-error">技能未读取 <Button variant="link" onClick={() => setRefresh(old => old + 1)}>重试</Button></div>}
    {value && (pending === null || sourceCount === null) && <div role="alert" className="workbench-error">资料未读取 <button type="button" onClick={() => setRefresh(old => old + 1)}>重试</button></div>}
    {(Boolean(pending?.length) || Boolean(latest)) && <div className="workbench-home-lines">
      {!!pending?.length && <Button variant="row" onClick={review} title="逐条确认">
        <StatusDot state="pending" aria-hidden="true"/><span className="workbench-home-count">{pending.length}</span> 待确认
      </Button>}
      {latest && <Button variant="row" onClick={() => onNavigate?.('workbench', { thread_id: latest.id })}>
        接着聊 <span className="workbench-home-thread" data-user-content="">{threadTitle(latest)}</span>
      </Button>}
    </div>}
  </>;
}
