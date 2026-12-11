import React, { useEffect, useState } from 'react';
import { LABELS, PROVIDERS } from './consensus.js';
import { STATUS_LABEL, positionSize, manualRiskMetrics, manualEntryZone, minimumTradeRisk, calculateQuickOrder } from './manualSetup.js';
import { EntryOrderButton } from './EntryOrderButton';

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

function OrderFields({ provider, data, newsBlock, quote }) {
  const balance = quote?.balance;
  const equity = quote?.equity;
  const [risk, setRisk] = useState('');
  const [edits, setEdits] = useState({});
  const setup = data?.setup;
  const spec = data?.specification;
  const confirmed = data?.status === 'ENTRY_CONFIRMED';
  const levels = confirmed ? setup?.levels : null;
  const inZone = levels && Number.isFinite(data.price)
    && data.price >= levels.zone[0] && data.price <= levels.zone[1];
  const ready = Boolean(inZone && spec && !newsBlock);
  const overrides = edits.id === setup?.id ? edits : {};
  const stop = ready ? (overrides.stop ?? fieldNumber(levels.stop)) : '';
  const target = ready ? (overrides.target ?? fieldNumber(levels.tp1)) : '';
  const suggested = ready && +stop > 0
    ? positionSize({ balance: Math.min(balance ?? NaN, equity ?? NaN), risk: +risk, currency: quote?.currency, spec, levels: { ...levels, stop: +stop } })
    : null;
  const volume = ready ? (overrides.volume ?? (suggested === null ? '' : fieldNumber(suggested))) : '';
  const orderValid = [volume, stop, target].every(value => Number.isFinite(+value) && +value > 0);
  function edit(field, value) {
    setEdits({ ...overrides, id: setup.id, [field]: value });
  }
  const fields = [
    ['Symbol', data?.symbol ?? 'XAUUSD_l'],
    ['Order type', 'Market Execution'],
    ['Direction', ready ? (setup.direction === 'BUY' ? 'Buy by Market' : 'Sell by Market') : 'Wait'],
    ['Fill policy', 'Fill or Kill'],
  ];
  return <>
    <p>{newsBlock || (ready ? 'Review the setup values and approve the order to send it through AmirCommandEA.'
      : confirmed ? 'Waiting for an executable quote inside the entry zone and verified broker details.'
      : 'Volume, Stop Loss, and Take Profit populate after the setup confirms and the live quote is in the entry zone.')}</p>
    <div className="manual-inputs">
      <label>MT5 account balance {quote?.currency && `(${quote.currency})`} <input type="number" value={balance ?? ''} placeholder="Waiting for MT5" readOnly/></label>
      <label>Risk % <input type="number" min="0" max="0.5" step="any" value={risk} onChange={event => setRisk(event.target.value)}/></label>
    </div>
    <div className="manual-inputs mt5-order-values">
      <label>Volume (lots) <input type="number" min={spec?.volume_min} max={spec?.volume_max} step={spec?.volume_step ?? 'any'}
        disabled={!ready} value={volume} onChange={event => edit('volume', event.target.value)}/></label>
      <label>Stop Loss <input type="number" min="0" step={spec?.tick_size ?? 'any'}
        disabled={!ready} value={stop} onChange={event => edit('stop', event.target.value)}/></label>
      <label>Take Profit <input type="number" min="0" step={spec?.tick_size ?? 'any'}
        disabled={!ready} value={target} onChange={event => edit('target', event.target.value)}/></label>
      {ready && Object.keys(overrides).length > 0 && <button type="button" onClick={() => setEdits({})}>Reset to setup values</button>}
    </div>
    {ready && !volume && <p>{balance == null ? 'Waiting for a fresh MT5 balance. You can also enter volume directly.' : 'Enter a risk percentage to calculate volume, or enter volume directly.'}</p>}
    <dl>{fields.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    <EntryOrderButton key={setup?.id} provider={provider} setup={setup} ready={ready} orderValid={orderValid} volume={+volume} stop={+stop} target={+target} risk={+risk}/>
  </>;
}

function manualRequestId() {
  const [high, low] = crypto.getRandomValues(new Uint32Array(2));
  return (high & 0xfffff) * 0x100000000 + low + 1;
}

function ManualOrderFields({ quote, issue, quick, data }) {
  const [id, setId] = useState(manualRequestId);
  const [direction, setDirection] = useState('');
  const [volumeOverride, setVolumeOverride] = useState(null);
  const [stop, setStop] = useState('');
  const [targetOverride, setTargetOverride] = useState(null);
  const [risk, setRisk] = useState('0.5');
  const [rr, setRr] = useState('1.5');
  const [frozen, setFrozen] = useState(null);
  const maxRisk = quote?.max_risk_percent ?? 0.5;
  const sell = direction === 'SELL';
  const exitQuote = sell ? quote?.ask : quote?.bid;
  const hasDirection = Boolean(direction && Number.isFinite(exitQuote));
  const stopIssue = hasDirection && +stop > 0 && (sell ? +stop <= exitQuote : +stop >= exitQuote)
    ? `Stop Loss must be ${sell ? 'above the Ask' : 'below the Bid'} for a ${sell ? 'sell' : 'buy'}.` : '';
  const entry = sell ? quote?.bid : quote?.ask;
  let autoTarget = '';
  if (hasDirection && !stopIssue && +stop > 0 && Number.isFinite(entry) && quote.tick_size > 0) {
    const distance = Math.abs(entry - Number(stop));
    const raw = entry + (sell ? -1 : 1) * (quick ? Number(rr) : 1.5) * distance;
    const ticks = sell ? Math.floor(raw / quote.tick_size) : Math.ceil(raw / quote.tick_size);
    if (ticks > 0) autoTarget = fieldNumber(ticks * quote.tick_size);
  }
  const target = frozen?.target ?? (quick ? autoTarget : targetOverride ?? autoTarget);
  const sizingReady = hasDirection && !stopIssue && +stop > 0 && +risk > 0 && +risk <= maxRisk
    && Boolean(manualEntryZone(quote, direction)) && Number.isFinite(entry);
  const suggestedVolume = sizingReady ? positionSize({
    balance: Math.min(quote.balance, quote.equity), risk: +risk, currency: quote.currency, spec: quote,
    levels: { zone: manualEntryZone(quote, direction), stop: +stop, cost: quote.cost },
  }) : null;
  const volume = frozen?.volume ?? (quick ? (suggestedVolume === null ? '' : fieldNumber(suggestedVolume)) : volumeOverride ?? (suggestedVolume === null ? '' : fieldNumber(suggestedVolume)));
  const targetIssue = hasDirection && +target > 0 && (sell ? +target >= exitQuote : +target <= exitQuote)
    ? `Take Profit must be ${sell ? 'below the Ask' : 'above the Bid'} for a ${sell ? 'sell' : 'buy'}.` : '';
  const metrics = manualRiskMetrics({ quote, direction, volume: +volume, stop: +stop, target: +target, risk: +risk });
  const valid = !stopIssue && !targetIssue && Boolean(metrics && !metrics.issue);
  const affordability = minimumTradeRisk(quote, direction, +stop, +risk);
  const setup = data?.setup;
  const structuralStop = data?.status === 'ENTRY_CONFIRMED' && setup?.direction === direction
    && Number.isFinite(setup?.levels?.stop) && (sell ? setup.levels.stop > exitQuote : setup.levels.stop < exitQuote)
    ? setup.levels.stop : null;
  const money = value => Number.isFinite(value) ? value.toFixed(2) + ' ' + (quote?.currency ?? '') : '—';
  function change(fn, value) { setFrozen(null); fn(value); }
  return <>
    <p>{quick ? 'Choose direction, risk and a structural stop. Volume and target are calculated for you.' : 'Choose Buy or Sell and enter your own order values.'} Manual entry is independent of the AI setup.</p>
    <p role="status">{issue || (quote
      ? `XAUUSD · Bid ${fieldNumber(quote.bid)} · Ask ${fieldNumber(quote.ask)}`
      : 'Checking the live MT5 quote…')}</p>
    {quick ? <div className="quick-trade">
      <div className="entry-alignment"><dl>
        <div><dt>Account balance</dt><dd>{money(quote?.balance)}</dd></div>
        <div><dt>Market entry</dt><dd>{hasDirection ? fieldNumber(entry) : 'Choose direction'}</dd></div>
      </dl></div>
      <h4>1. Direction</h4>
      <div className="manual-buttons" role="group" aria-label="Trade direction">
        {['BUY','SELL'].map(side => <button type="button" key={side} aria-pressed={direction === side}
          className={side === 'BUY' ? 'green' : 'red'} onClick={() => change(setDirection, side)}>{side === 'BUY' ? '↑ BUY' : '↓ SELL'}</button>)}
      </div>
      <h4>2. Maximum risk</h4>
      <div className="manual-buttons" role="group" aria-label="Risk budget">
        {[0.25, 0.5, 0.75, 1].filter(value => value <= maxRisk).map(value =>
          <button type="button" key={value} aria-pressed={+risk === value} onClick={() => change(setRisk, String(value))}>
            {value}% · {money(Math.min(quote?.balance ?? NaN, quote?.equity ?? NaN) * value / 100)}
          </button>)}
      </div>
      <div className="manual-inputs mt5-order-values">
        <label>3. Stop Loss <input type="number" min="0" step={quote?.tick_size ?? 'any'} value={stop}
          placeholder="Enter structural stop price" onChange={event => change(setStop, event.target.value)}/></label>
        <label>4. Target reward/risk (before costs) <select value={rr} onChange={event => change(setRr, event.target.value)}>
          {['1','1.5','2','3'].map(value => <option key={value} value={value}>1:{value}</option>)}
        </select></label>
      </div>
      {structuralStop !== null && <p>Confirmed AI setup structural stop: {fieldNumber(structuralStop)}. <button type="button" onClick={() => change(setStop, fieldNumber(structuralStop))}>Use setup stop</button></p>}
      {affordability && <div className="entry-alignment">
        <h4>Can this trade fit your budget?</h4>
        <dl>
          <div><dt>Minimum broker volume</dt><dd>{affordability.volume} lots</dd></div>
          <div><dt>Minimum estimated loss</dt><dd>{money(affordability.loss)}</dd></div>
          <div><dt>Minimum required risk</dt><dd>{affordability.minRisk.toFixed(2)}%</dd></div>
          <div><dt>Selected risk budget</dt><dd>{money(affordability.budget)}</dd></div>
          <div><dt>Maximum affordable stop distance at minimum lot</dt><dd>{fieldNumber(affordability.maxDistance)}</dd></div>
        </dl>
        {!affordability.affordable && <p role="status" className="red">{affordability.exceedsCap
          ? 'No trade fits the 1% system cap with this stop and current quote.'
          : 'The minimum broker lot exceeds your selected risk budget.'} Keep a technically justified stop; skip this trade if it does not fit.</p>}
      </div>}
      <div className="entry-alignment"><h4>Calculated order</h4><dl>
        <div><dt>Volume (lots)</dt><dd>{volume || (affordability && !affordability.affordable ? "Not affordable" : "—")}</dd></div>
        <div><dt>Take Profit</dt><dd>{target || '—'}</dd></div>
        <div><dt>Estimated maximum loss</dt><dd>{money(metrics?.loss)}</dd></div>
        <div><dt>Estimated net profit</dt><dd>{money(metrics?.profit)}</dd></div>
      </dl></div>
      {frozen && <p>Order values fixed for review. <button type="button" onClick={() => setFrozen(null)}>Recalculate from live price</button></p>}
    </div> : <div className="manual-inputs mt5-order-values">
      <label>MT5 account balance {quote?.currency && `(${quote.currency})`} <input type="number"
        value={quote?.balance ?? ''} placeholder="Waiting for MT5" readOnly/></label>
      <label>Direction <select value={direction} onChange={event => setDirection(event.target.value)}>
        <option value="">Choose direction</option><option value="BUY">Buy</option><option value="SELL">Sell</option>
      </select></label>
      <label>Volume (lots) <input type="number" min={quote?.volume_min} max={quote?.volume_max}
        step={quote?.volume_step ?? 'any'} value={volume} onChange={event => setVolumeOverride(event.target.value)}/></label>
      <label>Stop Loss <input type="number" min="0" step={quote?.tick_size ?? 'any'} value={stop}
        aria-invalid={Boolean(stopIssue)} aria-describedby={stopIssue ? 'manual-stop-issue' : undefined}
        onChange={event => setStop(event.target.value)}/></label>
      <label>Take Profit <input type="number" min="0" step={quote?.tick_size ?? 'any'} value={target}
        aria-invalid={Boolean(targetIssue)} aria-describedby={targetIssue ? 'manual-target-issue' : undefined}
        onChange={event => setTargetOverride(event.target.value)}/></label>
      <label>Risk % <input type="number" min="0" max={maxRisk} step="any" value={risk}
        onChange={event => setRisk(event.target.value)}/></label>
    </div>}
    <details open={!quick}><summary>Detailed risk calculations</summary>
    <div className="entry-alignment" aria-label="Live manual order risk">
      <h4>Live position risk</h4>
      <dl>
        <div><dt>Estimated maximum loss (including costs and tolerance)</dt><dd className={metrics && metrics.loss > metrics.budget ? 'red' : undefined}>{money(metrics?.loss)}</dd></div>
        <div><dt>Estimated profit at current entry (net of costs)</dt><dd>{money(metrics?.profit)}</dd></div>
        <div><dt>Actual risk (worst-case estimate)</dt><dd>{metrics ? metrics.actualRisk.toFixed(2) + '%' : '—'}</dd></div>
        <div><dt>Maximum permitted loss</dt><dd>{money(metrics?.budget)}</dd></div>
        <div><dt>Maximum affordable stop distance (price units)</dt><dd>{metrics ? fieldNumber(metrics.maxStopDistance) : '—'}</dd></div>
        <div><dt>Current spread (price units)</dt><dd>{quote ? fieldNumber(quote.ask - quote.bid) : '—'}</dd></div>
      </dl>
      <p role="status" className={metrics?.issue ? 'red' : undefined}>{metrics ? (metrics.issue || 'Selected volume is within the estimated risk budget; backend checks still apply.') : 'Enter complete order values and wait for valid broker data.'}</p>
      <small>Estimates use the smaller of balance and equity, broker loss tick value, configured costs and entry tolerance. Profit uses the loss tick value as an approximation; actual fills and losses can differ.</small>
    </div>
    </details>
    <p role="status" className={metrics?.issue ? "red" : undefined}>{metrics?.issue || (valid ? "Order fits the estimated risk budget." : affordability && !affordability.affordable ? "Order unavailable at the selected risk." : "Choose direction, risk and stop to calculate an order.")}</p>
    <small>Manual risk limit per order {maxRisk}%. Risk above 0.5% requires AmirCommandEA 4.21.</small>
    {!quick && suggestedVolume !== null && <p>{volumeOverride === null
      ? 'Suggested volume uses your risk budget and rounds down to a broker lot size.'
      : <button type="button" onClick={() => setVolumeOverride(null)}>Use suggested volume</button>}</p>}
    {!quick && sizingReady && suggestedVolume === null && <p>No broker lot size fits the entered risk budget.</p>}
    {!quick && autoTarget && <p>{targetOverride === null
      ? 'Suggested Take Profit uses 1.5 × the entry-to-stop distance before costs.'
      : <button type="button" onClick={() => setTargetOverride(null)}>Use suggested Take Profit</button>}</p>}
    {stopIssue && <p id="manual-stop-issue" className="red">{stopIssue}</p>}
    {targetIssue && <p id="manual-target-issue" className="red">{targetIssue}</p>}
    <EntryOrderButton key={id} provider="manual" setup={{ id, symbol: 'XAUUSD_l', direction }}
      ready={Boolean(quote && direction)} orderValid={valid} volume={+volume} stop={+stop}
      target={+target} risk={+risk} maxRisk={maxRisk} quote={quote}
      calculateReview={quick ? fresh => calculateQuickOrder(fresh, direction, +stop, +risk, +rr) : undefined}
      onPrepared={quick ? calculated => setFrozen({ volume: fieldNumber(calculated.volume), target: fieldNumber(calculated.target) }) : undefined}
      onNewOrder={(retry) => {
        setId(manualRequestId()); setFrozen(retry && quick ? { volume: String(retry.volume), target: String(retry.target) } : null);
        if (retry) {
          setDirection(retry.direction); setVolumeOverride(String(retry.volume)); setStop(String(retry.stop));
          setTargetOverride(String(retry.target)); setRisk(String(retry.risk));
        } else { setDirection(''); setVolumeOverride(null); setStop(''); setTargetOverride(null); }
      }}/>
  </>;
}

function EasyTradeFields({ quote, issue, data, newsBlock, active }) {
  const [risk, setRisk] = useState(0.5);
  const [direction, setDirection] = useState('');
  const [id, setId] = useState(manualRequestId);
  const [prepared, setPrepared] = useState(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const setup = data?.setup;
  const maxRisk = quote?.max_risk_percent ?? 0.5;
  const capital = Math.min(quote?.balance ?? NaN, quote?.equity ?? NaN);
  const money = n => Number.isFinite(n) ? n.toFixed(2) + ' ' + (quote?.currency ?? '') : '—';
  const stopFor = side => data?.status === 'ENTRY_CONFIRMED' && !newsBlock &&
    setup?.direction === side && Number.isFinite(setup?.expires_at) && setup.expires_at > Date.now()/1000 &&
    Number.isFinite(setup?.levels?.stop) && setup.levels.stop > 0 ? setup.levels.stop : null;
  const stop = stopFor(direction);
  const current = prepared && prepared.setupId === setup?.id && prepared.direction === direction &&
    prepared.stop === stop && prepared.risk === risk ? prepared : null;
  const liveMetrics = current && manualRiskMetrics({quote, direction, volume:current.volume, stop:current.stop, target:current.target,risk});
  const affordability = stop === null ? null : minimumTradeRisk(quote,direction,stop,risk);
  async function prepare(side) {
    if (pending || prepared) return;
    setDirection(side); setError('');
    const structural = stopFor(side);
    if (structural === null) {setError('No current confirmed '+side+' setup with a structural stop. Wait or use Quick Trade with your own stop.');return;}
    setPending(true);
    try {
      const response = await fetch('/api/manual-entry/quote',{cache:'no-store'});
      const fresh = await response.json();
      if (!response.ok) throw new Error(fresh.detail || 'MT5 quote unavailable.');
      const order = calculateQuickOrder(fresh,side,structural,risk,1.5);
      if (!order) {
        const minimum = minimumTradeRisk(fresh,side,structural,risk);
        throw new Error(minimum && !minimum.affordable ? 'Minimum lot requires '+minimum.minRisk.toFixed(2)+'% risk. No order fits your selected budget.' : 'The latest quote cannot support this structural stop and target.');
      }
      setPrepared({ ...order, quote:fresh, direction:side, stop:structural, risk, setupId:setup.id });
    } catch (e) {setError(e.message || 'Could not prepare order.');}
    finally {setPending(false);}
  }
  return <div className="quick-trade">
    <p>Choose a maximum loss budget, then Buy or Sell. Only a confirmed matching setup supplies the automatic stop. Nothing is sent until you confirm.</p>
    <div className="entry-alignment"><dl>
      <div><dt>Account balance</dt><dd>{money(quote?.balance)}</dd></div>
      <div><dt>Maximum loss budget</dt><dd>{money(capital*risk/100)}</dd></div>
      <div><dt>Live Bid / Ask</dt><dd>{quote ? fieldNumber(quote.bid)+' / '+fieldNumber(quote.ask) : '—'}</dd></div>
    </dl></div>
    <h4>Maximum risk</h4>
    <div className="manual-buttons" role="group" aria-label="Easy Trade risk">
      {[0.25,0.5,0.75,1].filter(r=>r<=maxRisk).map(r=><button type="button" key={r} disabled={pending || !!prepared} aria-pressed={risk===r}
        onClick={()=>{setRisk(r);setError('');}}>{r}% · {money(capital*r/100)}</button>)}
    </div>
    <p>{issue || newsBlock || (stopFor('BUY') !== null ? 'Confirmed BUY structural stop available.' : stopFor('SELL') !== null ? 'Confirmed SELL structural stop available.' : 'No confirmed structural stop available. Easy Trade will not invent one.')}</p>
    <div className="manual-buttons" role="group" aria-label="Prepare trade direction">
      {['SELL','BUY'].map(side=><button type="button" key={side} className={side==='BUY'?'green':'red'}
        disabled={!active || !quote || pending || !!prepared || risk>maxRisk} onClick={()=>prepare(side)}>{side==='BUY'?'↑ BUY':'↓ SELL'}</button>)}
    </div>
    {pending && <p role="status">Checking latest quote and calculating order…</p>}
    {error && <p role="alert" className="red">{error}</p>}
    {affordability && !affordability.affordable && <p className="red">Minimum estimated loss {money(affordability.loss)} ({affordability.minRisk.toFixed(2)}%). Selected budget {money(affordability.budget)}.</p>}
    {prepared && <div className="entry-alignment">
      <h4>Review prepared {prepared.direction} order</h4><dl>
        <div><dt>Volume</dt><dd>{prepared.volume} lots</dd></div>
        <div><dt>Stop Loss</dt><dd>{fieldNumber(prepared.stop)}</dd></div>
        <div><dt>Take Profit (1:1.5 before costs)</dt><dd>{fieldNumber(prepared.target)}</dd></div>
        <div><dt>Estimated maximum loss</dt><dd>{money(prepared.metrics.loss)}</dd></div>
        <div><dt>Estimated net profit</dt><dd>{money(prepared.metrics.profit)}</dd></div>
      </dl>
      {!current && <p className="red">Setup changed or expired. Do not submit this review.</p>}
      <EntryOrderButton key={id} provider="manual" setup={{id,symbol:prepared.quote.symbol || 'XAUUSD_l',direction:prepared.direction}}
        ready={Boolean(active && current && quote)} orderValid={Boolean(liveMetrics && !liveMetrics.issue)}
        volume={prepared.volume} stop={prepared.stop} target={prepared.target} risk={prepared.risk} maxRisk={maxRisk}
        quote={quote} initialReviewedQuote={prepared.quote} easy
        onNewOrder={()=>{setId(manualRequestId());setPrepared(null);setDirection('');setError('');}}
        onCancelReview={()=>{setPrepared(null);setDirection('');setError('');}}/>
    </div>}
  </div>;
}

function Mt5Order({ provider, data, newsBlock }) {
  const [mode, setMode] = useState('easy');
  const [open, setOpen] = useState(false);
  const [quote, setQuote] = useState(null);
  const [issue, setIssue] = useState('');

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    async function update() {
      try {
        const response = await fetch('/api/manual-entry/quote', { signal: controller.signal, cache: 'no-store' });
        const data = await response.json();
        if (controller.signal.aborted) return;
        setQuote(response.ok ? data : null);
        setIssue(response.ok ? '' : data.detail ?? 'MT5 quote unavailable.');
      } catch {
        if (!controller.signal.aborted) {
          setQuote(null);
          setIssue('MT5 quote unavailable.');
        }
      }
    }
    update();
    const timer = setInterval(update, 5000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [open]);

  return <details className="entry-order mt5-entry" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary><strong>Open position in MT5</strong></summary>
    <div className="manual-buttons mt5-order-values" role="group" aria-label="Entry mode">
      <button type="button" aria-pressed={mode === 'easy'} onClick={() => setMode('easy')}>Easy Trade</button>
      <button type="button" aria-pressed={mode === 'quick'} onClick={() => setMode('quick')}>Quick Trade</button>
      <button type="button" aria-pressed={mode === 'advanced'} onClick={() => setMode('advanced')}>Advanced manual entry</button>
      <button type="button" aria-pressed={mode === 'ai'} onClick={() => setMode('ai')}>AI setup</button>
    </div>
    <div hidden={mode !== 'ai'}><OrderFields key={provider} provider={provider} data={data} newsBlock={newsBlock} quote={quote}/></div>
    <div hidden={mode !== 'easy'}><EasyTradeFields quote={quote} issue={issue} data={data} newsBlock={newsBlock} active={mode === 'easy' && open}/></div>
    <div hidden={mode !== 'quick' && mode !== 'advanced'}><ManualOrderFields quote={quote} issue={issue} quick={mode === 'quick'} data={data}/></div>
  </details>;
}

const tehranTime = new Intl.DateTimeFormat(undefined, {
  timeZone: 'Asia/Tehran', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
});

function postReleaseWait(release, data) {
  const now = Date.now() / 1000;
  if (!release || now < release.at) return '';
  if (!release.reaction_close) {
    return now < release.at + 7200 ? 'Waiting for the post-release calendar update.' : '';
  }
  if (now >= release.expires_at) return '';
  if (!release.reaction) return `Wait for the first verified M15 candle after the news (scheduled close ${tehranTime.format(release.reaction_close * 1000)} Tehran).`;
  const events = data?.setup?.events ?? [];
  const breakout = events.find(event => event.status === 'WAIT_FOR_RETEST');
  if (!breakout || breakout.candle < release.reaction_close) {
    return 'Wait for a fresh M15 breakout after the reaction candle, then a retest and confirmation.';
  }
  if (data.status !== 'ENTRY_CONFIRMED') return data.next_action ?? 'Wait for M15 entry confirmation.';
  return '';
}

function ReleaseCheck({ release, newsBlock }) {
  return <section className="entry-order" aria-labelledby="entry-news-title">
    <h4 id="entry-news-title">Post-release setup check</h4>
    {release ? <>
      <p>{tehranTime.format(release.at * 1000)} Tehran · High-impact USD release</p>
      <dl>{release.events.map(event => <div key={event.title}>
        <dt>{event.title}</dt>
        <dd>Forecast <strong>{event.forecast ?? '—'}</strong></dd>
        <dd>Actual <strong>{event.actual ?? (release.reaction_close ? 'Awaiting published value' : 'Pending release')}</strong></dd>
        {event.actual_url && <dd><a href={event.actual_url} target="_blank" rel="noreferrer">Official release</a></dd>}
      </div>)}</dl>
      {release.reaction && <p>M15 reaction range <strong>{fieldNumber(release.reaction.low)} – {fieldNumber(release.reaction.high)}</strong></p>}
      <p role="status">{newsBlock || (release.reaction_close
        ? 'Follow the current Trade Setup status and check the entry zone.'
        : 'Waiting for the release and the first full M15 candle after it.')}</p>
    </> : <p>No release details available from the calendar.</p>}
  </section>;
}

export function EntryChecklist({ monitors, release }) {
  const [provider, setProvider] = useState('gemini');
  const data = monitors[provider]?.data;
  const status = data?.status;
  const newsBlock = postReleaseWait(release, data);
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
    <ReleaseCheck release={release} newsBlock={newsBlock}/>
    <Mt5Order provider={provider} data={data} newsBlock={newsBlock}/>
    <ol>
      <li><strong>Wait for M15 confirmation.</strong> Look for a close beyond the breakout level, a later retest, and a subsequent close in the setup direction. If the setup is missed, expired, or invalidated, wait for a new one.</li>
      <li><strong>Check the entry zone.</strong> After confirmation, check that the live Ask for a buy or Bid for a sell is inside the zone.</li>
      <li><strong>Review news, costs, and risk.</strong> Check the high-impact USD countdown and any Fed hold. Review the cost-adjusted reward to TP1. Size the order from the stop distance and your planned maximum loss. Skip the setup if the minimum lot exceeds that budget.</li>
      <li><strong>Open and verify in MT5.</strong> If you decide to proceed, open New Order for the setup symbol. Enter the volume, stop loss, and planned take profit, then select Buy or Sell to match the setup. Check the actual fill, volume, and protective orders in the Trade tab.</li>
    </ol>
    <a href={'#signals-' + provider}>View {LABELS[provider]} setup and levels</a>
  </section>;
}
