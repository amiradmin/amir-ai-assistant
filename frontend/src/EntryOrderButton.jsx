import React, { useEffect, useState } from 'react';
import { manualEntryZone, manualRiskMetrics } from './manualSetup.js';

const STATE = {
  QUEUED: 'Waiting for AmirCommandEA.',
  CLAIMED: 'AmirCommandEA received the order.',
  FILLED: 'MT5 confirmed the fill.',
  REJECTED: 'The order was rejected.',
  EXPIRED: 'The order expired before AmirCommandEA received it.',
  UNKNOWN: 'Check MT5 Trade and History before attempting another entry.',
};

export function EntryOrderButton({ provider, setup, ready, orderValid, volume, stop, target, risk, maxRisk = 0.5, quote, onNewOrder, calculateReview, onPrepared, initialReviewedQuote, easy = false, onCancelReview }) {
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
  const [reviewed, setReviewed] = useState(() => initialReviewedQuote ? {
    key: JSON.stringify([setup?.id, setup?.direction, volume, stop, target, risk]), quote: initialReviewedQuote,
  } : null);
  const [uncertain, setUncertain] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [submitted, setSubmitted] = useState(null);
  const manual = provider === 'manual';
  const reviewKey = JSON.stringify([setup?.id, setup?.direction, volume, stop, target, risk]);
  const reviewedQuote = reviewed?.key === reviewKey ? reviewed.quote : null;
  const zone = manualEntryZone(reviewedQuote, setup?.direction);
  const currentEntry = setup?.direction === 'BUY' ? quote?.ask : quote?.bid;
  const reviewedMetrics = manual && reviewedQuote ? manualRiskMetrics({
    quote: reviewedQuote, direction: setup?.direction, volume, stop, target, risk,
  }) : null;
  const reviewValid = !manual || Boolean(setup && reviewedQuote && quote && zone &&
    reviewedMetrics && !reviewedMetrics.issue &&
    currentEntry >= zone[0] && currentEntry <= zone[1] &&
    quote.ask - quote.bid <= reviewedQuote.ask - reviewedQuote.bid + reviewedQuote.tick_size + 1e-9 &&
    Date.now() / 1000 - reviewedQuote.quote_at >= 0 &&
    Date.now() / 1000 - reviewedQuote.quote_at <= 30);

  async function reviewLatestQuote() {
    if (!setup || reviewing || busy || command || !orderValid || !ready) return;
    setReviewing(true);
    setReviewed(null);
    setMessage('');
    try {
      const response = await fetch('/api/manual-entry/quote', { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail ?? 'MT5 quote unavailable.');
      const calculated = calculateReview ? calculateReview(data) : { volume, target };
      if (!calculated) throw new Error('No valid position fits the latest quote and selected risk. Review your trade setup.');
      const metrics = manualRiskMetrics({ quote: data, direction: setup.direction, volume: calculated.volume, stop, target: calculated.target, risk });
      if (!metrics || metrics.issue) throw new Error(metrics?.issue || 'Fresh quote cannot validate the order.');
      if (onPrepared) onPrepared(calculated);
      setReviewed({ key: JSON.stringify([setup.id, setup.direction, calculated.volume, stop, calculated.target, risk]), quote: data });
    } catch (error) {
      setMessage(error.message || 'MT5 quote unavailable.');
    } finally {
      setReviewing(false);
    }
  }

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
    if (!setup || eaProblem || !ready || busy || uncertain || command || !orderValid || !reviewValid || risk <= 0 || risk > maxRisk) return;
    const orderQuote = manual ? reviewedQuote : quote;
    const summary = [
      `${setup.direction} ${setup.symbol}`, `Volume ${volume} lots`, `Stop Loss ${stop}`, `Take Profit ${target}`, `Risk budget ${risk}%`,
      ...(orderQuote ? [`Reviewed ${setup.direction === 'BUY' ? 'Ask ' + orderQuote.ask : 'Bid ' + orderQuote.bid}`] : []),
    ].join('\n');
    if (!window.confirm('Send this market order to the configured ' + mode + ' MT5 account?\n\n' + summary)) return;
    setBusy(true);
    setSubmitted({ direction: setup.direction, volume, stop, target, risk });
    setMessage('');
    try {
      const response = await fetch('/api/manual-entry', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider, setup_id: setup.id, volume, risk,
          side: setup.direction, stop, tp: target,
          ...(orderQuote && { bid: orderQuote.bid, ask: orderQuote.ask, quote_at: orderQuote.quote_at }),
        }),
      });
      const data = await response.json();
      if (!response.ok) {
        setMessage(data.detail ?? 'The order could not be queued.');
        if (manual) setReviewed(null);
        return;
      }
      setCommand(data);
    } catch {
      setUncertain(true);
      setMessage('The response was interrupted. Check MT5 Trade and History before attempting another order.');
    } finally {
      setBusy(false);
    }
  }

  return <div className="manual-buttons">
    {manual && !easy && !command && <button type="button" disabled={!setup || reviewing || busy || !ready || !orderValid || risk <= 0 || risk > maxRisk}
      onClick={reviewLatestQuote}>{reviewing ? 'Reviewing…' : calculateReview ? 'Calculate and review quote' : 'Review latest quote'}</button>}
    {manual && reviewedQuote && <span>Reviewed Bid {reviewedQuote.bid} · Ask {reviewedQuote.ask}{zone && ' · Allowed entry ' + zone.map(n => n.toFixed(2)).join('–')}</span>}
    {manual && !reviewValid && !command && orderValid && <span>{easy ? 'Quote changed. Cancel and prepare a fresh review.' : 'Review the latest quote before submitting.'}</span>}
    <button type="button" disabled={!setup || Boolean(eaProblem) || !ready || !orderValid || !reviewValid || reviewing || risk <= 0 || risk > maxRisk || busy || uncertain || !!command}
      onClick={submit}>{busy ? 'Submitting…' : easy ? 'Confirm and open position' : 'Open position via AmirCommandEA'}</button>
    {easy && !command && !busy && !uncertain && <button type="button" onClick={onCancelReview}>Cancel / refresh review</button>}
    {onNewOrder && ['FILLED', 'REJECTED', 'EXPIRED'].includes(command?.state) &&
      <button type="button" onClick={() => onNewOrder(command.state === 'FILLED' ? null : submitted)}>{command.state === 'FILLED' ? 'New manual order' : 'Review and retry (keep values)'}</button>}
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
