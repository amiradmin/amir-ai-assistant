export const STATUS_LABEL = {
  NO_SETUP: 'No setup',
  DATA_NOT_READY: 'Data not ready',
  WAIT_FOR_FED_CONFIRMATION: 'Waiting for Fed confirmation',
  WAIT_FOR_BREAKOUT: 'Waiting for breakout',
  WAIT_FOR_RETEST: 'Waiting for retest',
  WAIT_FOR_CONFIRMATION: 'Waiting for M15 confirmation',
  ENTRY_CONFIRMED: 'Entry confirmed',
  ENTRY_MISSED: 'Entry missed',
  SETUP_INVALIDATED: 'Setup invalidated',
  SETUP_EXPIRED: 'Setup expired',
};

export const EVENT_LABEL = {
  WAIT_FOR_RETEST: 'Breakout confirmed',
  WAIT_FOR_CONFIRMATION: 'Retest detected',
  ENTRY_CONFIRMED: STATUS_LABEL.ENTRY_CONFIRMED,
  ENTRY_MISSED: STATUS_LABEL.ENTRY_MISSED,
  SETUP_INVALIDATED: STATUS_LABEL.SETUP_INVALIDATED,
  SETUP_EXPIRED: STATUS_LABEL.SETUP_EXPIRED,
};

export function newEvents(setup, seen, since) {
  return (setup?.events ?? []).flatMap(event => {
    const key = `${setup.id}:${event.status}`;
    if (!EVENT_LABEL[event.status] || event.at < since || seen.has(key)) return [];
    seen.add(key);
    return [{ ...event, key, direction: setup.direction }];
  });
}

export function chartLevels(data) {
  const active = data?.status?.startsWith('WAIT_FOR_') || data?.status === 'ENTRY_CONFIRMED';
  const levels = active ? data.setup?.levels : null;
  return [
    ['Breakout', active ? data.setup?.breakout : null, '#facc55'],
    ['Entry low', levels?.zone[0], '#75baff'],
    ['Entry high', levels?.zone[1], '#75baff'],
    ['Stop loss', levels?.stop, '#ff6b81'],
    ['TP1', levels?.tp1, '#54e3aa'],
    ['TP2', levels?.tp2, '#54e3aa'],
    [data?.price_side ?? 'Bid', data?.price, '#d4dae5'],
  ].filter(([, value]) => Number.isFinite(value));
}

export function positionSize({ balance, risk, currency, spec, levels }) {
  if (!spec || !levels || currency !== spec.currency ||
      ![balance, risk, spec.contract_size, spec.tick_size, spec.tick_value_loss,
        spec.volume_step, spec.volume_min, spec.volume_max].every(x => Number.isFinite(x) && x > 0) ||
      !Number.isFinite(levels.cost) || levels.cost < 0 || risk > 100) return null;
  const distance = Math.max(...levels.zone.map(edge => Math.abs(edge - levels.stop)));
  const lossPerLot = Math.ceil((distance + levels.cost) / spec.tick_size) * spec.tick_value_loss;
  const budget = balance * (risk / 100);
  const ceiling = Math.min(budget / lossPerLot, spec.volume_max);
  if (!Number.isFinite(lossPerLot) || lossPerLot <= 0 ||
      !Number.isFinite(ceiling) || ceiling < spec.volume_min) return null;
  const increments = Math.floor((ceiling - spec.volume_min) / spec.volume_step);
  const volume = Number((spec.volume_min + increments * spec.volume_step).toFixed(8));
  return volume <= ceiling ? volume : null;
}

export function manualEntryZone(quote, direction) {
  if (!quote || !['BUY', 'SELL'].includes(direction)) return null;
  const adverse = quote.entry_tolerance;
  const favorable = quote.favorable_tolerance ?? adverse;
  const entry = direction === 'BUY' ? quote.ask : quote.bid;
  if (![adverse, favorable, entry].every(Number.isFinite) || adverse < 0 || favorable < adverse || entry <= 0) return null;
  return direction === 'BUY' ? [entry - favorable, entry + adverse] : [entry - adverse, entry + favorable];
}

export function manualRiskMetrics({ quote, direction, volume, stop, target, risk }) {
  if (!quote || !['BUY', 'SELL'].includes(direction)) return null;
  const { balance, equity, bid, ask, tick_size: tick, tick_value_loss: tickValue,
    entry_tolerance: tolerance, cost, volume_min: min, volume_max: max,
    volume_step: step, max_risk_percent: maxRisk } = quote;
  const capital = Math.min(balance, equity);
  if (![capital, bid, ask, tick, tickValue, min, max, step, maxRisk, volume, stop, target, risk]
      .every(x => Number.isFinite(x) && x > 0) ||
      ![cost, tolerance].every(x => Number.isFinite(x) && x >= 0) || ask <= bid) return null;
  const sign = direction === 'BUY' ? 1 : -1;
  const entry = sign === 1 ? ask : bid;
  const zone = manualEntryZone(quote, direction);
  if (!zone) return null;
  const [low, high] = zone;
  const minStop = quote.min_stop_distance ?? 0;
  const worst = sign === 1 ? high : low;
  const budget = capital * risk / 100;
  const loss = Math.ceil((Math.max(Math.abs(low - stop), Math.abs(high - stop)) + cost) / tick) * tickValue * volume;
  const profit = (sign * (target - entry) - cost) / tick * tickValue * volume;
  const maxStopDistance = Math.max(0, Math.floor(budget / (tickValue * volume)) * tick - cost - tolerance);
  const actualRisk = loss / capital * 100;
  const steps = (volume - min) / step;
  let issue = '';
  if (risk > maxRisk) issue = 'Risk percentage exceeds the manual order limit.';
  else if (volume < min || volume > max || Math.abs(steps - Math.round(steps)) > 1e-7)
    issue = 'Selected volume does not match broker lot limits or increments.';
  else if ([stop, target].some(value => Math.abs(value / tick - Math.round(value / tick)) > 1e-7))
    issue = 'Stop Loss and Take Profit must match the broker price increment.';
  else if (sign * ((sign === 1 ? low : high) - stop) <= 0 || sign * (target - worst) <= 0 ||
    sign * ((sign === 1 ? bid : ask) - stop) <= minStop || sign * (target - (sign === 1 ? bid : ask)) <= minStop)
    issue = 'Stop Loss and Take Profit must bracket the entry zone and current exit quote.';
  else if (loss > budget) issue = 'Selected volume exceeds the live risk budget.';
  return { entry, loss, profit, budget, actualRisk, maxStopDistance, issue };
}

export function minimumTradeRisk(quote, direction, stop, risk) {
  const zone = manualEntryZone(quote, direction);
  if (!zone) return null;
  const capital = Math.min(quote.balance, quote.equity);
  const { tick_size: tick, tick_value_loss: value, volume_min: volume, cost, entry_tolerance: adverse, max_risk_percent: cap } = quote;
  const entry = direction === 'BUY' ? quote.ask : quote.bid;
  if (![capital,tick,value,volume,cap,risk,stop].every(n => Number.isFinite(n) && n > 0) ||
      !Number.isFinite(cost) || cost < 0 || (direction === 'BUY' ? stop >= quote.bid : stop <= quote.ask)) return null;
  const loss = Math.ceil((Math.max(...zone.map(edge => Math.abs(edge-stop)))+cost)/tick)*value*volume;
  const budget = capital*risk/100;
  const minRisk = loss/capital*100;
  const maxDistance = Math.max(0, Math.floor(budget/(value*volume))*tick-cost-adverse);
  return { loss, budget, minRisk, maxDistance, volume, exceedsCap: loss > capital*cap/100, affordable: loss <= budget };
}

export function calculateQuickOrder(quote, direction, stop, risk, rr) {
  const zone = manualEntryZone(quote, direction);
  if (!zone || !Number.isFinite(rr) || rr <= 0 || !minimumTradeRisk(quote,direction,stop,risk)) return null;
  const entry = direction === 'BUY' ? quote.ask : quote.bid;
  const sign = direction === 'BUY' ? 1 : -1;
  const raw = entry + sign * rr * Math.abs(entry-stop);
  const tick = quote.tick_size;
  const target = Number(((sign === 1 ? Math.ceil(raw/tick) : Math.floor(raw/tick))*tick).toFixed(8));
  const volume = positionSize({balance: Math.min(quote.balance,quote.equity),risk,currency:quote.currency,spec:quote,levels:{zone,stop,cost:quote.cost}});
  if (volume === null) return null;
  const metrics = manualRiskMetrics({quote,direction,volume,stop,target,risk});
  return metrics && !metrics.issue ? {volume,target,metrics} : null;
}
