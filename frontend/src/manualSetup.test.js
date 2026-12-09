import test from 'node:test';
import assert from 'node:assert/strict';
import { chartLevels, newEvents, positionSize } from './manualSetup.js';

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
