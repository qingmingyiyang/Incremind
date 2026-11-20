import { Button, Icon, Row, StatusDot, Switch, WeeklyNumbers } from '../../shared/ui';
import { publicationCommands } from './libraryApi';
import { isMethod } from './useWeeklyLibrary';
import './weeklyReview.css';

const agents = { codex: 'Codex', claude: 'Claude Code' };
const titles = { needs_update: '需更新', conflicts: '冲突', contradictions: '矛盾', unused: '久未用', published: '已发布' };
const sourceFailures = new Set(['skill_source_unavailable', 'skill_source_private']);
const messages = { skill_source_unavailable: '来源不可用', skill_source_private: '来源私密',
  skill_export_unavailable: '草稿不可用', skill_revision_unavailable: '版本未读取',
  skill_revision_conflict: '内容已变化', skill_publication_egress_disabled: '外发已关',
  skill_publication_name_conflict: '目录同名', skill_publication_limit: '已满30' };

function revisionFailure(publications) {
  try { publicationCommands(publications); return null; }
  catch (error) { return error.message; }
}

export function PublicationFeedback({ insight, publications, actions, operation = 'publication', onRetry, onSettings }) {
  const error = actions?.errorFor(insight, operation), code = error?.code || error?.message || revisionFailure(publications);
  if (!code) return null;
  const withdraw = sourceFailures.has(code), settings = code === 'skill_publication_egress_disabled';
  return <p data-user-content="" className="library-weekly-error" role="alert">{messages[code] || '操作未完成'} · {' '}
    {withdraw ? <button type="button" disabled={actions?.busy || Boolean(revisionFailure(publications))}
      onClick={() => actions.run('revoke', insight, publications)}>撤回</button>
      : settings ? <button type="button" onClick={onSettings}>设置</button>
        : code === 'skill_publication_limit' ? '撤回一条' : <button type="button" onClick={onRetry}>刷新</button>}
  </p>;
}

export function MethodPublication({ insight, publications = [], methods = [], actions, disabled = false }) {
  if (!isMethod(insight, methods, publications)) return null;
  const published = publications.some(row => row.status === 'published');
  return <Switch label={`发布 ${insight.text}`} checked={published}
    disabled={disabled || !actions || actions.busy || published && Boolean(revisionFailure(publications))}
    onChange={next => actions.run(next ? 'publish' : 'revoke', insight, publications)}/>;
}

function AgentUses({ row, enabled }) {
  const targets = [...new Set(row.publications.map(value => value.target))];
  return <span className="library-weekly-uses">{targets.map(target => <span key={target} title={agents[target]}>
    <Icon name="code" size={14} aria-label={agents[target]}/><span>{enabled ? row.usage_counts[target] ?? '—' : '—'}</span>
  </span>)}</span>;
}

export function WeeklyReview({ value, methods = [], actions, disabled = false, onReview, onOpen, onRetry, onSettings, onAdopt }) {
  const groups = value.groups;
  const publicationRow = (row, key) => <div data-user-content="" key={`${row.project_id}:${row.id}`}>
    <Row userContent title={row.text} dot={row.state === 'active' ? 'done' : 'unverified'} readOnly={row.available === false}
      onOpen={() => onOpen?.(row)} trailing={<>
        {key === 'needs_update' ? <Button variant="outline" disabled={disabled || !actions || actions.busy || Boolean(revisionFailure(row.publications))}
          onClick={() => actions.run('update', row, row.publications)}>更新</Button> : <>
          <AgentUses row={row} enabled={value.usage_enabled}/>
          <MethodPublication insight={row} publications={row.publications} methods={methods} actions={actions} disabled={disabled}/>
        </>}
      </>}/>
    <PublicationFeedback insight={row} publications={row.publications} actions={actions}
      operation={key === 'needs_update' ? 'update' : 'publication'} onRetry={onRetry} onSettings={onSettings}/>
  </div>;
  return <div className="library-weekly" aria-label="本周回顾">
    <div className="library-weekly-metrics"><WeeklyNumbers metrics={value.metrics}/></div>
    {groups.pending.length > 0 && <section aria-label="待确认"><div className="library-confirm-bar">
      <StatusDot state="pending"/><span className="library-confirm-count" aria-label={`${groups.pending.length} 条待确认`}>{groups.pending.length}</span>
      <Button variant="primary" className="library-confirm-start" disabled={disabled || actions?.busy} onClick={onReview}>逐条确认</Button>
    </div></section>}
    {Object.entries(titles).map(([key, title]) => {
      const rows = key === 'unused' && !value.usage_enabled ? [] : groups[key];
      if (!rows.length) return null;
      return <section key={key} aria-label={title}>
        <h3 className="library-weekly-heading">{title} <span>{rows.length}</span></h3>
        {key === 'conflicts' ? rows.map(row => <Row key={row.id} userContent readOnly
          title={<span title={`${agents[row.target]} 同名目录`}>{row.name}</span>}
          trailing={onAdopt && <Button variant="outline" disabled={disabled} onClick={() => onAdopt(row)}>接管</Button>}
          meta={<Icon name="code" size={14} aria-label={agents[row.target]}/>}/>)
          : key === 'contradictions' ? rows.map(row => <div key={row.id} data-user-content="" className="library-weekly-contradiction">
            <Row userContent dot={<Icon name="refutes" size={16}/>} title={row.left.text} onOpen={() => onOpen?.(row.left)}/>
            <Row userContent title={row.right.text} onOpen={() => onOpen?.(row.right)}/>
          </div>) : rows.map(row => publicationRow(row, key))}
      </section>;
    })}
  </div>;
}
