import React, { useEffect, useState } from 'react';

const STATE = {
  QUEUED: 'Waiting for AmirCommandEA.',
  CLAIMED: 'AmirCommandEA received the order.',
  FILLED: 'MT5 confirmed the fill.',
  REJECTED: 'The order was rejected.',
  EXPIRED: 'The order expired before AmirCommandEA received it.',
  UNKNOWN: 'Check MT5 Trade and History before attempting another entry.',
};

export function EntryOrderButton({ provider, setup, ready, orderValid, volume, stop, target, risk, maxRisk = 0.5, quote, onNewOrder }) {
  const [readiness, setReadiness] = useState(null);
  const mode = readiness?.mode;
  const enabled = readiness?.enabled === true;
  const eaProblem = readiness === null ? 'Checking AmirCommandEA…'
    : !enabled ? 'EA order entry is disabled in local configuration.'
    : !readiness.ea_listening ? 'Waiting for AmirCommandEA. Check that it is attached with Algo Trading enabled.'
    : provider === 'manual' && risk > 0.5 && !readiness.manual_risk_v2
      ? 'Reload AmirCommandEA 4.21 for risk above 0.5%.'
      : '';
  const [command, setCommand] = useState(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    async function refresh() {
      try {
        const response = await fetch('/api/manual-entry', { signal: controller.signal, cache: 'no-store' });
        const data = response.ok ? await response.json() : null;
        if (!controller.signal.aborted) setReadiness(data);
      } catch {
        if (!controller.signal.aborted) setReadiness(null);
      }
    }
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => { controller.abort(); clearInterval(timer); };
  }, []);

  const id = command?.id;
  const waiting = ['QUEUED', 'CLAIMED'].includes(command?.state);
  useEffect(() => {
    if (!id || !waiting) return;
    const controller = new AbortController();
    async function refresh() {
      try {
        const response = await fetch('/api/manual-entry/' + id, {
          signal: controller.signal, cache: 'no-store',
        });
        if (!response.ok) throw new Error();
        const data = await response.json();
        setCommand({ id, ...data });
        setMessage('');
      } catch {
        if (!controller.signal.aborted) setMessage('Order status could not be refreshed. Check MT5.');
      }
    }
    const timer = setInterval(refresh, 2000);
    return () => { clearInterval(timer); controller.abort(); };
  }, [id, waiting]);

  async function submit() {
    if (eaProblem || !ready || busy || command || !orderValid || risk <= 0 || risk > maxRisk) return;
    const summary = [
      `${setup.direction} ${setup.symbol}`, `Volume ${volume} lots`, `Stop Loss ${stop}`, `Take Profit ${target}`, `Risk budget ${risk}%`,
      ...(quote ? [`Reviewed ${setup.direction === 'BUY' ? 'Ask ' + quote.ask : 'Bid ' + quote.bid}`] : []),
    ].join('\n');
    if (!window.confirm('Send this market order to the configured ' + mode + ' MT5 account?\n\n' + summary)) return;
    setBusy(true);
    setMessage('');
    try {
      const response = await fetch('/api/manual-entry', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider, setup_id: setup.id, volume, risk,
          side: setup.direction, stop, tp: target,
          ...(quote && { bid: quote.bid, ask: quote.ask, quote_at: quote.quote_at }),
        }),
      });
      const data = await response.json();
      if (!response.ok) {
        setMessage(data.detail ?? 'The order could not be queued.');
        return;
      }
      setCommand(data);
    } catch {
      setMessage('The response was interrupted. Check MT5 before resubmitting this setup.');
    } finally {
      setBusy(false);
    }
  }

  return <div className="manual-buttons">
    <button type="button" disabled={Boolean(eaProblem) || !ready || !orderValid || risk <= 0 || risk > maxRisk || busy || !!command}
      onClick={submit}>{busy ? 'Submitting…' : 'Open position via AmirCommandEA'}</button>
    {onNewOrder && ['FILLED', 'REJECTED', 'EXPIRED'].includes(command?.state) &&
      <button type="button" onClick={onNewOrder}>New manual order</button>}
    <span role="status">
      {eaProblem}
      {enabled && ready && risk > maxRisk && `Risk must be at most ${maxRisk}% for this order mode.`}
      {command && STATE[command.state]}
      {command?.result?.detail && ' ' + command.result.detail}
      {command?.state === 'FILLED' && command.result && ` Deal ${command.result.deal} at ${command.result.price} · ${command.result.volume} lots.`}
      {message && ' ' + message}
    </span>
  </div>;
}
