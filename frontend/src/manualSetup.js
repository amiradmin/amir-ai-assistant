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
