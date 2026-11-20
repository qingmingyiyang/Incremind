import { Receipt, Row } from '../../shared/ui';
import { SharedRequestState } from './SharedRequestState';

export function SharedInspirationReceipts({ state, projectId, canWrite, onNavigate, retryDisabled, retry = state.retry }) {
  return <section aria-label="共享灵感记录">{state.commands.map(command => {
    const value = state.values[command.id], insight = value?.insight;
    return <article key={command.id}>
      <div className="workbench-bubble" data-user-content="">{command.body.text}</div>
      <Receipt kind="inspiration">
        {insight ? <Row userContent title={insight.content} dot={insight.state === 'pending' ? 'pending' : 'done'}
          meta={insight.state === 'pending' ? '待确认' : insight.state === 'published' ? '已确认' : '已丢弃'}
          readOnly={insight.state === 'rejected' || !onNavigate} onOpen={() => onNavigate?.('library', {
            project_id: projectId, scope_kind: 'shared', layer: 'insight',
            ...(insight.state === 'pending' ? { insight_id: insight.id, filter: 'pending_memory' } : {}),
          })}/> : <SharedRequestState kind="inspiration" status={command.phase === 'not_received' ? 'not_received' : 'unknown'}
          detail={state.errorId === command.id ? state.error : undefined} canWrite={canWrite}
          disabled={state.working} retryDisabled={retryDisabled}
          onAction={mode => mode === 'continue' ? retry(command) : state.read(command)}/>}
      </Receipt>
    </article>;
  })}</section>;
}
