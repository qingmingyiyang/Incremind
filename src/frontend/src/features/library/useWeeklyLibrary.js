import { useEffect, useRef, useState } from 'react';
import { deviceIdentity, isDeviceIdentity } from '../../shared/api/deviceTransport';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { libraryApi, publicationCommands } from './libraryApi';
import { validateWeeklyNumbers } from '../../shared/lib/weeklyNumbers';

export const weeklyGroups = ['pending', 'needs_update', 'conflicts', 'contradictions', 'unused', 'published'];
export const hasWeeklyReview = value => Boolean(value && weeklyGroups.slice(0, 5)
  .some(key => (key !== 'unused' || value.usage_enabled) && value.groups[key].length));

function validateWeekly(value) {
  if (!value || weeklyGroups.some(key => !Array.isArray(value.groups?.[key])
      || value.counts?.[key] !== value.groups[key].length)
      || typeof value.usage_enabled !== 'boolean')
    throw new Error('weekly_summary_invalid');
  validateWeeklyNumbers(value);
  return value;
}

export function useWeeklyLibrary(project, scene, query, refresh, epoch, enabled = true) {
  const key = JSON.stringify([project, scene, query, refresh, epoch]);
  const gate = useRequestScope(key), scope = gate.scope;
  const [loaded, setLoaded] = useState(null);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController(), request = gate.issue('read', scope);
    const actor = deviceIdentity();
    Promise.all([libraryApi.weeklySummary(project, { scene, q: query, signal: controller.signal }),
      libraryApi.skillExportMethods(project, { scene, signal: controller.signal })])
      .then(([value, methods]) => {
        validateWeekly(value);
        if (!Array.isArray(methods.items)) throw new Error('skill_methods_invalid');
        if (gate.isCurrent(request) && isDeviceIdentity(actor)) setLoaded({ key, value, methods: methods.items });
      }).catch(() => {
        if (!controller.signal.aborted && gate.isCurrent(request) && isDeviceIdentity(actor))
          setLoaded({ key, error: '读取未完成 · 重试' });
      });
    return () => controller.abort();
  }, [key, enabled]);
  return enabled && loaded?.key === key ? loaded : { key };
}

export function methodPublications(value, insight) {
  for (const key of ['published', 'needs_update', 'unused']) {
    const row = value?.groups[key].find(item => item.id === insight.id && item.project_id === insight.project_id);
    if (row) return row.publications;
  }
  return [];
}

export function isMethod(insight, methods, publications) {
  return insight.kind === 'recognition' && (methods.some(row => row.id === insight.id && row.revision === insight.revision)
    || publications.some(row => row.status === 'published' && !row.unavailable_reason));
}

export function usePublicationActions(key, onChanged) {
  const gate = useRequestScope(key), scope = gate.scope, actor = deviceIdentity();
  const locks = useRef(new Map()), [state, setState] = useState(null);
  async function run(action, insight, publications) {
    if (!isDeviceIdentity(actor) || !gate.isScopeCurrent(scope)) return;
    const project = insight.project_id;
    let commands;
    try { commands = publicationCommands(publications); }
    catch (error) { setState({ scope, insight: insight.id, project, action, error }); return; }
    const keys = commands.length ? commands.map(row => `${project}:${row.export_id}`) : [`${project}:new:${insight.id}`];
    if (keys.some(value => locks.current.has(value))) return;
    const request = gate.issue('write', scope);
    for (const value of keys) locks.current.set(value, request);
    setState({ scope, insight: insight.id, project, action, pending: true });
    try {
      if (action === 'publish') await libraryApi.publishSkillMethod(project, insight, insight.scene);
      else for (const command of commands) {
        if (!gate.isCurrent(request) || !isDeviceIdentity(actor)) return;
        const call = action === 'update' ? libraryApi.updateSkillPublication : libraryApi.revokeSkillPublication;
        await call(project, command.export_id, command.expected_revision);
      }
      if (gate.isCurrent(request) && isDeviceIdentity(actor)) { setState(null); onChanged(); }
    } catch (error) {
      if (gate.isCurrent(request) && isDeviceIdentity(actor)) setState({ scope, insight: insight.id, project, action, error });
    } finally {
      for (const value of keys) if (locks.current.get(value) === request) locks.current.delete(value);
    }
  }
  return { run, busy: Boolean(state?.scope === scope && state.pending),
    errorFor: (insight, operation) => state?.scope === scope && state.insight === insight.id && state.project === insight.project_id
      && (operation === 'update' ? state.action === 'update' : state.action !== 'update') ? state.error : null };
}
