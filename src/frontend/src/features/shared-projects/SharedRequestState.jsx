import { Button, StatusDot } from '../../shared/ui';

const taskStates = {
  accepted: ['done', '原任务已受理', '查看原回执', 'view'],
  preparing: ['processing', '原任务正在准备', '核对', 'check'],
  unknown: ['pending', '原任务结果待核对', '核对', 'check'],
  not_received: ['failed', '原任务未受理', '核对', 'check'],
  storage_error: ['failed', '任务记录未读取', '核对任务记录', 'check'],
};

const rememberStates = {
  checking: ['processing', '核对记住记录', '核对', 'check'],
  accepted: ['done', '原记住已受理', '查看回执', 'view'],
  preparing: ['processing', '正在准备', '核对', 'check'],
  failed: ['failed', '记住未受理', '核对', 'check'],
  not_received: ['failed', '原请求未受理', '核对', 'check'],
  unknown: ['pending', '记住结果待核对', '核对', 'check'],
  storage_error: ['failed', '记住记录未读取', '核对', 'check'],
};

const inspirationStates = {
  not_received: ['failed', '尚未受理', '核对', 'check'],
  unknown: ['pending', '结果待核对', '核对', 'check'],
  storage_error: ['failed', '灵感记录未读取', '核对', 'check'],
};

function requestPresentation(kind, status, { canWrite, tooLong, canResume }) {
  const [dot, message, action, mode] = (kind === 'task' ? taskStates
    : kind === 'remember' ? rememberStates : inspirationStates)[status];
  if (kind === 'task' && status === 'not_received') {
    if (tooLong) return [dot, '原任务未受理 · 文字超出上限', '结束原请求', 'dismiss'];
    if (canWrite) return [dot, message, '继续原请求', 'continue'];
  }
  if (kind === 'remember') {
    if (canWrite && canResume) return [dot, message, '继续原请求', 'continue'];
    if (status === 'failed' && !canResume) return [dot, message, '关闭', 'dismiss'];
  }
  if (kind === 'inspiration' && status === 'not_received' && canWrite)
    return [dot, message, '重试', 'continue'];
  return [dot, message, action, mode];
}

export function SharedRequestState({ kind, status, canWrite, tooLong, canResume, detail, disabled, retryDisabled, onAction }) {
  const [dot, message, action, mode] = requestPresentation(kind, status, { canWrite, tooLong, canResume });
  const description = detail ? `${message} · ${detail}` : message;
  return <div className="workbench-request-state" role="status"
    title={description} aria-label={description}>
    <StatusDot state={dot}/>
    <Button variant="outline" disabled={disabled || mode === 'continue' && retryDisabled}
      onClick={() => onAction(mode)}>{action}</Button>
  </div>;
}
