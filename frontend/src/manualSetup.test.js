import test from 'node:test';
import assert from 'node:assert/strict';
import { chartLevels, newEvents, positionSize, manualRiskMetrics, manualEntryZone, minimumTradeRisk, calculateQuickOrder } from './manualSetup.js';

test('alerts are keyed by setup and transition, ignoring old history', () => {
  const events = [{ status: 'WAIT_FOR_RETEST', at: 1 }, { status: 'ENTRY_CONFIRMED', at: 3 }];
  const setup = { id: 8, direction: 'BUY', events };
  const seen = new Set();
  assert.deepEqual(newEvents(setup, seen, 2).map(event => event.key), ['8:ENTRY_CONFIRMED']);
  assert.deepEqual(newEvents(setup, seen, 2), []);
  assert.equal(newEvents({ ...setup, id: 9 }, seen, 2).length, 1);
});

test('chart omits invalidated levels and preserves available quotes', () => {
  const data = { status: 'SETUP_EXPIRED', price: 99, setup: { breakout: 100 }, price_side: 'Bid' };
  assert.deepEqual(chartLevels(data).map(([label, price]) => [label, price]), [['Bid', 99]]);
  assert.equal(chartLevels({ ...data, status: 'WAIT_FOR_BREAKOUT' })[0][1], 100);
});

test('sizing matches the broker denomination and rounds down to the lot grid', () => {
  const spec = { currency: 'USC', contract_size: 100, tick_size: 0.01, tick_value_loss: 100,
    volume_min: 0.01, volume_max: 6, volume_step: 0.01 };
  const options = { balance: 100000, risk: 1, spec, currency: 'USC',
    levels: { zone: [100, 100.2], stop: 99, cost: 0.1 } };
  assert.equal(positionSize(options), 0.07);
  assert.equal(positionSize({ ...options, currency: 'USD' }), null);
  assert.equal(positionSize({ ...options, balance: 10 }), null);
});

const manualQuote = { balance: 1000, equity: 900, currency: 'USD', bid: 99.75, ask: 100,
  tick_size: 0.25, tick_value_loss: 25, entry_tolerance: 0.25, cost: 0.25,
  volume_min: 0.01, volume_max: 5, volume_step: 0.01, max_risk_percent: 1 };
const manualOrder = { quote: manualQuote, direction: 'BUY', volume: 0.01, stop: 98, target: 104, risk: 0.5 };
test('manual risk uses equity, costs and worst permitted entry', () => {
  const m = manualRiskMetrics(manualOrder);
  assert.equal(m.loss, 2.5);
  assert.equal(m.budget, 4.5);
  assert.equal(m.profit, 3.75);
  assert.equal(m.maxStopDistance, 4);
  assert.equal(m.issue, '');
  assert.match(manualRiskMetrics({ ...manualOrder, volume: 0.02 }).issue, /risk budget/);
});
test('manual risk handles sell orders, missing data and invalid lot sizes', () => {
  const m = manualRiskMetrics({ ...manualOrder, direction: 'SELL', stop: 101.75, target: 95.75 });
  assert.equal(m.loss, 2.5);
  assert.equal(m.profit, 3.75);
  assert.equal(m.issue, '');
  assert.equal(manualRiskMetrics({ ...manualOrder, quote: null }), null);
  assert.match(manualRiskMetrics({ ...manualOrder, volume: 0.015 }).issue, /broker lot/);
  assert.match(manualRiskMetrics({ ...manualOrder, risk: 2 }).issue, /manual order limit/);
  assert.match(manualRiskMetrics({ ...manualOrder, stop: 99.9 }).issue, /price increment/);
});

test('manual entry range allows bounded favorable moves without increasing adverse risk', () => {
  const quote = { ...manualQuote, favorable_tolerance: 1 };
  assert.deepEqual(manualEntryZone(quote, 'BUY'), [99, 100.25]);
  assert.deepEqual(manualEntryZone(quote, 'SELL'), [99.5, 100.75]);
  assert.equal(manualRiskMetrics({ ...manualOrder, quote }).loss, 2.5);
  assert.match(manualRiskMetrics({ ...manualOrder, quote, stop: 99.5 }).issue, /bracket/);
  assert.equal(manualEntryZone(null, 'BUY'), null);
});

test('quick trade explains minimum lot risk even when sizing is impossible', () => {
  const m = minimumTradeRisk(manualQuote, 'BUY', 98, 0.1);
  assert.equal(m.loss, 2.5);
  assert.equal(m.affordable, false);
  assert.equal(m.exceedsCap, false);
  assert.equal(calculateQuickOrder(manualQuote, 'BUY', 98, 0.1, 1.5), null);
  const order = calculateQuickOrder(manualQuote, 'BUY', 98, 0.5, 1.5);
  assert.equal(order.volume, 0.01);
  assert.equal(order.target, 103);
  assert.equal(order.metrics.issue, '');
});
