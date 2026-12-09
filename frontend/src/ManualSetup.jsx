import React, { useEffect, useRef, useState } from 'react';
import { LABELS, PROVIDERS } from './consensus.js';
import { EVENT_LABEL, STATUS_LABEL, newEvents, positionSize } from './manualSetup.js';
import './manualSetup.css';

const number = value => Number.isFinite(value)
  ? value.toLocaleString(undefined, { maximumFractionDigits: 8 }) : '—';
const raw = value => Number(value.toFixed(8)).toString();
const date = value => Number.isFinite(value) ? new Date(value * 1000).toLocaleString() : '—';
const zoneText = zone => zone ? zone.map(number).join(' – ') : '—';
const currencyUnits = currency => currency === 'USD' ? 'USD dollars'
  : ['USC', 'USCENT', 'USD CENT'].includes(currency?.toUpperCase()) ? `${currency} (US cents)`
  : `${currency} as displayed by MT5`;

export function useManualSetup(provider) {
  const preference = provider === 'gemini' ? 'manual-setup-browser' : `manual-setup-browser-${provider}`;
  const [data, setData] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [browserEnabled, setBrowserEnabled] = useState(
    () => typeof Notification !== 'undefined' && Notification.permission === 'granted'
      && localStorage.getItem(preference) === 'yes'
  );
  const baseline = useRef(Date.now() / 1000);
  const seen = useRef(new Set());
  const browser = useRef(browserEnabled);
  browser.current = browserEnabled;

  useEffect(() => {
    let active = true;
    let pending = false;
    const controller = new AbortController();
    async function poll() {
      if (pending) return;
      pending = true;
      try {
        const response = await fetch(`/api/manual-setup?provider=${provider}`, {
          cache: 'no-store', signal: AbortSignal.any([controller.signal, AbortSignal.timeout(4500)]),
        });
        if (!response.ok && response.status !== 503) throw new Error();
        const value = await response.json();
        if (!active) return;
        setData(value);
        const events = (value.recent_events ?? []).flatMap(setup => newEvents(setup, seen.current, baseline.current));
        events.sort((a, b) => b.at - a.at);
        if (!events.length) return;
        setAlerts(previous => [...events, ...previous].slice(0, 8));
        if (browser.current && Notification.permission === 'granted') {
          for (const event of events) {
            if (event.status === 'ENTRY_CONFIRMED' && (value.status !== 'ENTRY_CONFIRMED' || event.key !== `${value.setup?.id}:ENTRY_CONFIRMED`)) continue;
            const key = provider === 'gemini' ? 'manual-setup-notified' : `manual-setup-notified-${provider}`;
            const notified = JSON.parse(localStorage.getItem(key) || '[]');
            if (notified.includes(event.key)) continue;
            localStorage.setItem(key, JSON.stringify([...notified.slice(-63), event.key]));
            try {
              new Notification(EVENT_LABEL[event.status], { body: `${LABELS[provider]} · ${value.symbol} · ${event.direction}`, tag: `${provider}:${event.key}` });
            } catch {
              // The dashboard alert remains available when the platform blocks native notifications.
            }
          }
        }
      } catch {
        if (active) setData({ status: 'DATA_NOT_READY', data_issue: 'Setup monitor could not be reached' });
      } finally {
        pending = false;
      }
    }
    poll();
    const timer = setInterval(poll, 5000);
    return () => { active = false; controller.abort(); clearInterval(timer); };
  }, [provider]);

  async function toggleBrowser() {
    const enabled = !browserEnabled && await Notification.requestPermission() === 'granted';
    localStorage.setItem(preference, enabled ? 'yes' : 'no');
    setBrowserEnabled(enabled);
  }
  return { provider, data, alerts, browserEnabled, toggleBrowser };
}

function Sizing({ spec, levels }) {
  const [balance, setBalance] = useState('');
  const [risk, setRisk] = useState('');
  const lots = positionSize({ balance: +balance, risk: +risk, currency: spec.currency, spec, levels });
  return <details>
    <summary>Position size calculator</summary>
    <p>Enter your balance in {currencyUnits(spec.currency)}. Use the units and balance shown for the connected MT5 account.</p>
    <div className="manual-inputs">
      <label>Account balance ({spec.currency}) <input type="number" min="0" step="any" value={balance} onChange={e => setBalance(e.target.value)}/></label>
      <label>Risk % <input type="number" min="0" max="100" step="any" value={risk} onChange={e => setRisk(e.target.value)}/></label>
    </div>
    <p>Estimated volume <b>{lots === null ? (balance && risk ? 'Unavailable at the given risk' : '—') : `${number(lots)} lots`}</b></p>
    <small>Uses the widest stop distance in the entry zone, estimated costs and the broker’s loss tick value in {spec.currency}.</small>
  </details>;
}

export function TradeSetup({ monitor }) {
  const { provider, data, alerts, toggleBrowser, browserEnabled } = monitor;
  const [feedback, setFeedback] = useState('');
  const setup = data?.setup;
  const status = data?.status ?? 'DATA_NOT_READY';
  const levels = setup?.levels;
  const confirmed = status === 'ENTRY_CONFIRMED';
  const statusColor = confirmed ? setup.direction.toLowerCase() : status.startsWith('WAIT_FOR_')
    ? 'waiting' : status === 'NO_SETUP' ? 'neutral' : 'blocked';
  const direction = setup?.direction ?? data?.bias ?? 'NEUTRAL';
  const fields = [
    ['Symbol', data?.symbol ?? 'XAUUSD_l'],
    [`Current price (${data?.price_side ?? 'Bid'})`, number(data?.price)],
    ['Direction', direction],
    ['Entry strategy', setup?.strategy ?? data?.strategy ?? '—'],
    ['Breakout level', number(setup?.breakout)],
    ['Entry zone', zoneText(levels?.zone)],
    ['Entry at confirmation', number(levels?.entry), levels?.entry],
    ['Stop Loss', number(levels?.stop), levels?.stop],
    ['Take Profit 1', number(levels?.tp1), levels?.tp1],
    ['Take Profit 2', number(levels?.tp2), levels?.tp2],
    ['Reward / risk to TP1', Number.isFinite(levels?.reward_risk) ? `${levels.reward_risk.toFixed(2)} : 1` : '—'],
    ['Distance to entry zone', number(data?.distance)],
    ['Setup quality (score alignment)', Number.isFinite(setup?.quality) ? `${setup.quality}/100` : '—'],
    ['Setup expires', date(setup?.expires_at)],
    [`${LABELS[provider]} analysis`, date(data?.analysis_at)],
    ['Data quality', data?.data_issue ?? (data ? 'Verified for M15 / H1' : 'Checking monitor…')],
  ];
  async function copy(value) {
    try { await navigator.clipboard.writeText(value); setFeedback('Copied to clipboard.'); }
    catch { setFeedback('Clipboard unavailable.'); }
  }
  function copyAll() {
    const plan = [
      `${LABELS[provider]} · ${setup.direction} ${setup.symbol} · setup ${setup.id}`, setup.strategy,
      `Breakout ${raw(setup.breakout)} · Entry ${raw(levels.entry)} · Zone ${levels.zone.map(raw).join('–')}`,
      `SL ${raw(levels.stop)} · TP1 ${raw(levels.tp1)} · TP2 ${raw(levels.tp2)}`,
      `Reward / risk to TP1 ${levels.reward_risk.toFixed(2)}:1 · Expires ${date(setup.expires_at)}`,
    ];
    copy(plan.join('\n'));
  }
  return <section className="manual-setup" aria-labelledby={`manual-setup-title-${provider}`}>
    <div className="heading">
      <h3 id={`manual-setup-title-${provider}`}>Trade Setup</h3>
      <b className={`manual-status ${statusColor}`}>{STATUS_LABEL[status]}</b>
    </div>
    <p className="manual-action" role="status">{data?.next_action ?? 'Do not trade. Waiting for the setup monitor.'}</p>
    {data?.reason && <p>{data.reason}</p>}
    <dl>{fields.map(([label, value, copyValue]) => <div key={label}>
      <dt>{label}</dt><dd>{value}{confirmed && Number.isFinite(copyValue) &&
        <button onClick={() => copy(raw(copyValue))} aria-label={`Copy ${label}`}>Copy</button>}</dd>
    </div>)}</dl>
    <p><small>{data?.h4_available ? 'H4 context is available.' : 'H4 analysis is missing, stale or unverified. It is optional for this strategy.'}</small></p>
    <div className="manual-buttons">
      {confirmed && <button onClick={copyAll}>Copy complete setup</button>}
      <a href={`/trade-setup-history?provider=${provider}`}>Setup history</a>
      {typeof Notification !== 'undefined' && Notification.permission !== 'denied' &&
        <button onClick={toggleBrowser} aria-pressed={browserEnabled}>Browser alerts {browserEnabled ? 'on' : 'off'}</button>}
      <span role="status">{feedback}</span>
    </div>
    {confirmed && data.specification && <Sizing key={setup.id} spec={data.specification} levels={levels}/>}
    {!!alerts.length && <ul aria-label="Recent setup alerts" aria-live="polite">
      {alerts.map(event => <li key={event.key}>{EVENT_LABEL[event.status]} · {event.direction} · {date(event.at)}</li>)}
    </ul>}
  </section>;
}

export function SetupHistory() {
  const [provider, setProvider] = useState(() => {
    const requested = new URLSearchParams(window.location.search).get('provider');
    return PROVIDERS.includes(requested) ? requested : 'gemini';
  });
  return <section className="panel manual-setup">
    <label>Setup provider <select value={provider} onChange={event => {
      const current = new URL(window.location.href);
      current.searchParams.set('provider', event.target.value);
      window.history.replaceState(null, '', current);
      setProvider(event.target.value);
    }}>{PROVIDERS.map(key => <option key={key} value={key}>{LABELS[key]}</option>)}</select></label>
    <ProviderHistory key={provider} provider={provider}/>
  </section>;
}

function ProviderHistory({ provider }) {
  const [rows, setRows] = useState([]);
  const [cursor, setCursor] = useState(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);
  async function load(before, signal) {
    setLoading(true);
    try {
      const response = await fetch(`/api/manual-setup/history?provider=${provider}` + (before ? `&before=${before}` : ''), { signal });
      if (!response.ok) throw new Error();
      const page = await response.json();
      setRows(previous => before ? [...previous, ...page.setups] : page.setups);
      setCursor(page.next_before);
      setError(false);
    } catch (failure) {
      if (failure.name !== 'AbortError') setError(true);
    } finally { if (!signal?.aborted) setLoading(false); }
  }
  useEffect(() => {
    const controller = new AbortController();
    load(null, controller.signal);
    return () => controller.abort();
  }, []);
  return <>
    <p>Hypothetical observations from sampled broker quotes. No execution or fill is inferred.</p>
    {error && <p role="alert">Setup history is unavailable. <button onClick={() => load(cursor)}>Retry</button></p>}
    {!rows.length && !error && <p>{loading ? 'Loading setup history…' : 'No setups recorded.'}</p>}
    {rows.map(setup => <details key={setup.id}>
      <summary>{date(setup.created_at)} · {setup.direction} · {STATUS_LABEL[setup.status]}</summary>
      <dl>
        <div><dt>Setup ID</dt><dd>{setup.id}</dd></div>
        <div><dt>Strategy</dt><dd>{setup.strategy}</dd></div>
        <div><dt>M15 / H1 / H4 scores</dt><dd>{Object.values(setup.scores).map(number).join(' / ')}</dd></div>
        <div><dt>Breakout / ATR</dt><dd>{number(setup.breakout)} / {number(setup.atr)}</dd></div>
        <div><dt>Entry / SL / TP1 / TP2</dt><dd>{['entry', 'stop', 'tp1', 'tp2'].map(key => number(setup.levels?.[key])).join(' / ')}</dd></div>
        <div><dt>Entry conditions</dt><dd>M15 close through level, later retest within ±{number(setup.policy.retest_atr)} ATR, then directional close. Entry tolerance {number(setup.policy.entry_atr)} ATR, minimum reward/risk {number(setup.policy.min_reward_risk)}.</dd></div>
        <div><dt>Entry confirmed</dt><dd>{date(setup.confirmed_at)}</dd></div>
        <div><dt>Hypothetical observation</dt><dd>{setup.outcome?.status.replaceAll('_', ' ').toLowerCase() ?? '—'}{setup.outcome?.tp1_at && ` · TP1 observed ${date(setup.outcome.tp1_at)}`}</dd></div>
      </dl>
      <ol>{[
        ...setup.events.map(event => ({ ...event, label: EVENT_LABEL[event.status] ?? STATUS_LABEL[event.status] })),
        ...(setup.data_checks ?? []).map(check => ({ ...check, label: check.reason ? 'Data not ready' : 'Data quality restored' })),
      ].sort((a, b) => a.at - b.at).map((event, index) =>
        <li key={index}>{date(event.at)} · {event.label} {event.reason && `· ${event.reason}`}</li>)}</ol>
    </details>)}
    {cursor && <button disabled={loading} onClick={() => load(cursor)}>Load older setups</button>}
  </>;
}
