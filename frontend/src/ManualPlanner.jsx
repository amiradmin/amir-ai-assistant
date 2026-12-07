import React, {useState} from 'react';
import './terminal.css';

const number = value => Number.isFinite(value) ? value.toFixed(2) : '—';
const quoteTime = seconds => new Intl.DateTimeFormat('en-GB', {
  timeZone: 'UTC', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit',
}).format(new Date(seconds * 1000)) + ' UTC';

export default function ManualPlanner({account, quoteFresh}) {
  const [side, setSide] = useState('BUY');
  const [entry, setEntry] = useState('');
  const [stop, setStop] = useState('');
  const [target, setTarget] = useState('');

  const bid = Number(account?.snapshot?.bid);
  const ask = Number(account?.snapshot?.ask);
  const liveQuote = Boolean(quoteFresh && Number.isFinite(bid) && Number.isFinite(ask) && bid > 0 && ask >= bid);
  const reference = side === 'BUY' ? ask : bid;
  const entryValue = Number(entry);
  const stopValue = Number(stop);
  const targetValue = Number(target);
  const complete = entry !== '' && stop !== '' && target !== '';
  const positive = [entryValue, stopValue, targetValue].every(value => Number.isFinite(value) && value > 0);
  const valid = complete && positive && (side === 'BUY'
    ? stopValue < entryValue && entryValue < targetValue
    : targetValue < entryValue && entryValue < stopValue);
  const risk = valid ? Math.abs(entryValue - stopValue) : null;
  const reward = valid ? Math.abs(targetValue - entryValue) : null;

  function useQuote() {
    if (liveQuote) setEntry(reference.toFixed(2));
  }

  return <section className="panel planner" aria-labelledby="planner-title">
    <div className="planner-heading">
      <div>
        <h2 id="planner-title">Manual trade planner</h2>
        <p>Sketch an idea and check its price levels.</p>
      </div>
      <span className="planner-badge">No orders sent</span>
    </div>

    <div className="planner-quote">
      <div className="planner-quote-label">MT5 quote {liveQuote ? '· live' : '· unavailable'}</div>
      <div className="planner-quote-prices">
        <span>Sell at bid <strong>{liveQuote ? number(bid) : '—'}</strong></span>
        <span>Buy at ask <strong>{liveQuote ? number(ask) : '—'}</strong></span>
      </div>
      <small>{liveQuote && account.snapshot.quote_time
        ? 'Quote time ' + quoteTime(account.snapshot.quote_time)
        : 'Enter an entry manually until a fresh quote is available.'}</small>
    </div>

    <fieldset className="planner-direction">
      <legend>Direction</legend>
      <div className="planner-side-buttons">
        {['BUY', 'SELL'].map(option => <button key={option} type="button"
          className={side === option ? 'selected' : ''}
          aria-pressed={side === option}
          onClick={() => setSide(option)}>{option === 'BUY' ? 'Buy / long' : 'Sell / short'}</button>)}
      </div>
    </fieldset>

    <div className="planner-entry-heading">
      <label htmlFor="plan-entry">Planned entry <span>USD per oz</span></label>
      <button type="button" className="planner-use-quote" disabled={!liveQuote} onClick={useQuote}>
        Use {side === 'BUY' ? 'ask' : 'bid'}
      </button>
    </div>
    <input id="plan-entry" type="number" inputMode="decimal" min="0" step="any"
      placeholder="Enter a price" value={entry} onChange={event => setEntry(event.target.value)} />
    <small className="planner-hint">The quote copies once; your plan will not move with the market.</small>

    <div className="planner-levels">
      <label htmlFor="plan-stop">Stop loss <span>USD per oz</span>
        <input id="plan-stop" type="number" inputMode="decimal" min="0" step="any"
          placeholder={side === 'BUY' ? 'Below entry' : 'Above entry'}
          value={stop} onChange={event => setStop(event.target.value)} />
      </label>
      <label htmlFor="plan-target">Target <span>USD per oz</span>
        <input id="plan-target" type="number" inputMode="decimal" min="0" step="any"
          placeholder={side === 'BUY' ? 'Above entry' : 'Below entry'}
          value={target} onChange={event => setTarget(event.target.value)} />
      </label>
    </div>

    <div className="planner-result" role="status" aria-live="polite">
      <small>Reward / risk</small>
      <strong>{valid ? number(reward / risk) + ' : 1' : '—'}</strong>
      {valid ? <p>Price risk {number(risk)} · price reward {number(reward)} USD/oz</p>
        : <p>{!complete ? 'Enter all three prices to check the plan.'
          : !positive ? 'Use positive, valid prices.'
          : side === 'BUY' ? 'For a buy: stop < entry < target.'
          : 'For a sell: target < entry < stop.'}</p>}
    </div>
    <small className="planner-footnote">Price distances only. Position size, costs and account risk are not calculated.</small>
  </section>;
}
