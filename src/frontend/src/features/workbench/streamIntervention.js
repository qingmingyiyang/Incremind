export function withStreamStatus(stream, value) {
  return { ...stream, status: value.state === 'retrying' ? value : null,
    terminal: ['completed', 'interrupted'].includes(value.state) };
}

export function streamIntervention(stream) {
  return stream && !stream.terminal && ['ask', 'do', 'multi'].includes(stream.intent) ? stream : null;
}
