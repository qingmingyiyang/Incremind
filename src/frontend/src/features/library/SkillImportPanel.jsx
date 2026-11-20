import { useEffect, useRef, useState } from 'react';
import { Button, FocusPanel } from '../../shared/ui';
import { useRequestScope } from '../../shared/lib/useRequestScope';
import { libraryApi } from './libraryApi';
import { selectedSkillPaths } from './skillImportSelection';
import './weeklyReview.css';
import './skillImport.css';

const targets = { codex: 'Codex', claude: 'Claude Code' };
const labels = { total: '共有', duplicates: '两边重复', conflicts: '同名不同', single_side: '只在一边' };

export function SkillImportCounts({ counts }) {
  return <div className="library-weekly-metrics" aria-label="导入结果">{Object.entries(labels).map(([key, label]) =>
    <span key={key} title={label} aria-label={`${label} ${counts[key]}`}>{counts[key]}</span>)}</div>;
}

export function SkillImportPanel({ conflict = null, onClose, onImported, onCommitted, onChanged, onSettings }) {
  const [target, setTarget] = useState(conflict?.target ?? 'codex');
  const [data, setData] = useState(null), [error, setError] = useState('');
  const [busy, setBusy] = useState(false), [reload, setReload] = useState(0);
  const pending = useRef(false);
  const gate = useRequestScope(conflict?.id ?? 'import'), scope = gate.scope;
  useEffect(() => {
    const token = gate.issue('read', scope), controller = new AbortController();
    libraryApi.skillImports(controller.signal).then(value => {
      if (gate.isCurrent(token)) { setData(value); setError(''); }
    }).catch(cause => { if (gate.isCurrent(token) && !controller.signal.aborted) setError(cause.message); });
    return () => controller.abort();
  }, [gate, scope, reload]);

  async function perform(action, importing = false) {
    if (pending.current) return;
    pending.current = true; setBusy(true); setError(''); gate.invalidate('read');
    const token = gate.issue('write', scope);
    let saved = false;
    try {
      const result = await action();
      saved = true;
      if (importing) onCommitted?.();
      if (!gate.isCurrent(token)) return;
      onChanged?.();
      const value = importing ? result : await libraryApi.skillImports();
      if (!gate.isCurrent(token)) return;
      setData(value);
      if (importing) onImported?.(value);
    } catch (cause) {
      if (!gate.isCurrent(token)) return;
      if (saved) setError('已保存');
      else if (cause.code === 'skill_publication_egress_disabled') setError('外发已关');
      else if (cause.code === 'skill_publication_limit') setError('已满 30 · 撤回一条');
      else setError(cause.message);
    } finally {
      if (gate.isCurrent(token)) { pending.current = false; setBusy(false); }
    }
  }

  function upload(event) {
    const files = Array.from(event.currentTarget.files);
    event.currentTarget.value = '';
    if (!files.length) return;
    void perform(() => {
      const selected = selectedSkillPaths(files.map(file => file.webkitRelativePath));
      if (!selected.length) throw new Error('未找到 SKILL.md · 重新选择');
      const body = new FormData();
      body.append('target', target);
      for (const { index, path } of selected) body.append('files', files[index], path);
      return libraryApi.importSkills(body);
    }, true);
  }

  const items = data?.items.filter(item => !conflict || (item.name === conflict.name && item.target === conflict.target)) ?? [];
  return <FocusPanel className="library-focus" title={conflict ? '接管' : '导入技能'} onClose={onClose}>
    <label>来自 <select aria-label="技能来源" value={target} disabled={busy || Boolean(conflict)} onChange={event => setTarget(event.target.value)}>
      {Object.entries(targets).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
    </select></label>
    <input type="file" aria-label="选择技能目录" webkitdirectory="" multiple disabled={busy} onChange={upload}/>
    {error && <div className="library-error" role="alert">{error}{' · '}
      {error === '外发已关' && onSettings ? <Button variant="link" onClick={onSettings}>设置</Button>
        : <Button variant="link" disabled={busy} onClick={() => setReload(value => value + 1)}>重新读取</Button>}</div>}
    {data && <SkillImportCounts counts={data.counts}/>}
    {items.map(item => {
      const allowed = item.publications.filter(pub => !conflict
        || conflict.publications.some(value => value.export_id === pub.export_id && value.target === item.target));
      const choices = allowed.filter(pub => pub.status === 'published' && pub.can_adopt && pub.target === item.target);
      const linked = new Map(allowed.filter(pub => pub.relation !== 'candidate').map(pub => [pub.export_id, pub]));
      return <details className="library-import-record" key={item.id} data-user-content="" open={conflict ? true : undefined}>
        <summary>{item.name} · {targets[item.target]} · {item.relative_path}</summary>
        <p>{item.description}</p>
        {item.can_adopt && !linked.size && !choices.length && !conflict && <Button variant="outline" disabled={busy} onClick={() => perform(() => libraryApi.adoptSkill(item.id, item.revision))}>接管</Button>}
        {choices.map(pub => <Button variant="outline" key={pub.export_id} disabled={busy || !pub.expected_revision}
          onClick={() => perform(() => libraryApi.adoptSkill(item.id, item.revision, pub))}>
          {choices.length === 1 ? '接管' : `接管 · ${pub.project_label} · ${pub.source_label}`}</Button>)}
        {[...linked.values()].map(pub => <span key={pub.export_id}>
          {pub.publish_targets.map(side => <Button variant="outline" key={side} disabled={busy || !pub.expected_revision}
            onClick={() => perform(() => libraryApi.publishImportedSkill(pub.project_id, pub.export_id, pub.expected_revision, side))}>发布到 {targets[side]}</Button>)}
          {pub.can_revoke && <Button variant="outline" disabled={busy || !pub.expected_revision} onClick={() => perform(() => libraryApi.revokeSkillPublication(pub.project_id, pub.export_id, pub.expected_revision))}>撤回</Button>}
        </span>)}
      </details>;
    })}
  </FocusPanel>;
}
