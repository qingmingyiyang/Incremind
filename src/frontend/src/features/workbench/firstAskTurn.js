export function firstAskTurn(threads, turns, remembered = null) {
  const asks = turns.filter(turn => turn.intent === 'ask' && turn.receipt?.ask
    && typeof turn.user_text === 'string');
  if (remembered !== null) return asks.find(turn => turn.id === remembered)?.id ?? null;
  return threads.length === 1 ? asks[0]?.id ?? null : null;
}
