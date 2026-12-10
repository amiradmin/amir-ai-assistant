import React, { useState } from 'react';
import { LABELS, PROVIDERS } from './consensus.js';
import { STATUS_LABEL, positionSize } from './manualSetup.js';

const TIMEFRAMES = ['M15', 'H1'];
const signed = score => Number.isInteger(score) ? (score > 0 ? '+' : '') + score : '—';
const fieldNumber = value => Number.isFinite(value) ? String(Number(value.toFixed(8))) : '—';

function scoreColor(score, threshold) {
  if (!Number.isInteger(score)) return undefined;
  if (score > threshold) return 'green';
  if (score < -threshold) return 'red';
}

function Alignment({ alignment }) {
  if (!alignment) return null;
  const { scores, threshold, verified, fresh, report_at: reportAt } = alignment;
  const directions = TIMEFRAMES.map(tf => {
    const score = scores[tf];
    if (!Number.isInteger(score)) return 'Score unavailable';
    if (!verified[tf]) return 'Evidence needs verification';
    if (score > threshold) return 'Buy threshold met';
    if (score < -threshold) return 'Sell threshold met';
    return 'Inside neutral range';
  });
  const unmet = TIMEFRAMES.filter((_, i) => !directions[i].endsWith('threshold met'));
  const outcome = !reportAt ? 'Waiting for a saved analysis.'
    : !fresh ? 'Waiting for a fresh analysis.'
    : unmet.length ? `${unmet.join(' and ')} ${unmet.length === 1 ? 'is' : 'are'} blocking score alignment.`
    : directions[0] !== directions[1] ? 'M15 and H1 point in opposite directions. Both must agree.'
    : 'M15 and H1 meet the same directional threshold.';
  return <div className="entry-alignment">
    <h4>Latest score alignment</h4>
    <p>Buy requires both scores above +{threshold}. Sell requires both below −{threshold}.</p>
    <dl>{TIMEFRAMES.map((tf, i) => <div key={tf}>
      <dt>{tf} score</dt>
      <dd><strong className={scoreColor(scores[tf], threshold)}>{signed(scores[tf])}</strong> · {directions[i]}</dd>
    </div>)}</dl>
    <p>{outcome}</p>
  </div>;
}

function OrderFields({ data }) {
  const [balance, setBalance] = useState('');
  const [risk, setRisk] = useState('');
  const setup = data?.setup;
  const spec = data?.specification;
  const confirmed = data?.status === 'ENTRY_CONFIRMED';
  const levels = confirmed ? setup?.levels : null;
  const inZone = levels && Number.isFinite(data.price)
    && data.price >= levels.zone[0] && data.price <= levels.zone[1];
  const ready = Boolean(inZone && spec);
  const volume = ready ? positionSize({ balance: +balance, risk: +risk, currency: spec.currency, spec, levels }) : null;
  const fields = [
    ['Symbol', data?.symbol ?? 'XAUUSD_l'],
    ['Order type', 'Market Execution'],
    ['Volume', volume === null ? '—' : `${fieldNumber(volume)} lots`],
    ['Stop Loss', fieldNumber(ready ? levels.stop : null)],
    ['Take Profit', fieldNumber(ready ? levels.tp1 : null)],
    ['Direction', ready ? (setup.direction === 'BUY' ? 'Buy by Market' : 'Sell by Market') : 'Wait'],
    ['Fill policy', 'Use the broker’s available setting'],
    ['Comment', 'Optional'],
  ];
  return <section className="entry-order" aria-labelledby="entry-order-title">
    <h4 id="entry-order-title">MT5 order fields</h4>
    <p>{ready ? 'Use TP1 as the Take Profit. Recheck the live quote before submitting in MT5.'
      : confirmed ? 'Waiting for an executable quote inside the entry zone and verified broker details.'
      : 'Volume, Stop Loss, and Take Profit populate after the setup confirms and the live quote is in the entry zone.'}</p>
    {ready && <div className="manual-inputs">
      <label>MT5 account balance ({spec.currency}) <input type="number" min="0" step="any" value={balance} onChange={event => setBalance(event.target.value)}/></label>
      <label>Risk % <input type="number" min="0" max="100" step="any" value={risk} onChange={event => setRisk(event.target.value)}/></label>
    </div>}
    {ready && volume === null && <p>{+balance > 0 && +risk > 0 && volume === null
      ? 'No broker lot size fits the entered risk budget.'
      : 'Enter your account balance and risk percentage to calculate volume.'}</p>}
    <dl>{fields.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
  </section>;
}

export function EntryChecklist({ monitors }) {
  const [provider, setProvider] = useState('gemini');
  const data = monitors[provider]?.data;
  const status = data?.status;
  const detail = [...new Set([data?.data_issue, data?.reason].filter(Boolean))];

  return <section className="panel manual-setup" id="signals-entry-checklist" aria-labelledby="entry-checklist-title">
    <div className="heading">
      <h3 id="entry-checklist-title">What needs to happen before I enter?</h3>
      <label>Setup provider <select value={provider} onChange={event => setProvider(event.target.value)}>
        {PROVIDERS.map(key => <option key={key} value={key}>{LABELS[key]}</option>)}
      </select></label>
    </div>
    <dl aria-live="polite" aria-atomic="true">
      <div>
        <dt>{status === 'ENTRY_CONFIRMED' ? 'Before submitting an order' : 'What you’re waiting for'}</dt>
        <dd><strong>{data ? STATUS_LABEL[status] ?? 'Status unavailable' : 'Checking setup monitor…'}</strong></dd>
        {data?.next_action && <dd>{data.next_action}</dd>}
        {detail.map(message => <dd key={message}>{message}</dd>)}
      </div>
    </dl>
    <Alignment alignment={data?.alignment}/>
    <OrderFields key={provider} data={data}/>
    <ol>
      <li><strong>Wait for M15 confirmation.</strong> Look for a close beyond the breakout level, a later retest, and a subsequent close in the setup direction. If the setup is missed, expired, or invalidated, wait for a new one.</li>
      <li><strong>Check the entry zone.</strong> After confirmation, check that the live Ask for a buy or Bid for a sell is inside the zone.</li>
      <li><strong>Review news, costs, and risk.</strong> Check the high-impact USD countdown and any Fed hold. Review the cost-adjusted reward to TP1. Size the order from the stop distance and your planned maximum loss. Skip the setup if the minimum lot exceeds that budget.</li>
      <li><strong>Open and verify in MT5.</strong> If you decide to proceed, open New Order for the setup symbol. Enter the volume, stop loss, and planned take profit, then select Buy or Sell to match the setup. Check the actual fill, volume, and protective orders in the Trade tab.</li>
    </ol>
    <a href={'#signals-' + provider}>View {LABELS[provider]} setup and levels</a>
  </section>;
}
