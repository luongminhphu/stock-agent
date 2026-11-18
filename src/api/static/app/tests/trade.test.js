// node --test — trade dialog validation, shared number parsing (card view: base-rate-card.test.js).
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { parseNumber } from '../js/components/form-field.js';
import { buildTrade } from '../js/screens/ticker/trade-dialog.js';

test('parseNumber: grouping dots, decimal comma, empty, garbage', () => {
  assert.equal(parseNumber('124.600'), 124600);
  assert.equal(parseNumber('1.349,8'), 1349.8);
  assert.equal(parseNumber('1349.8'), 1349.8);
  assert.equal(parseNumber(' 500 '), 500);
  assert.equal(parseNumber(''), null);
  assert.ok(Number.isNaN(parseNumber('abc')));
});

test('buildTrade: buy body, optional rationale / plan / advice', () => {
  const r = buildTrade({ ticker: 'FPT', side: 'BUY', qty: '1.000', price: '124.600', rationale: ' theo kế hoạch ', planId: 3, adviceId: 9 });
  assert.equal(r.path, '/api/v1/portfolio/buy');
  assert.deepEqual(r.body, { ticker: 'FPT', qty: 1000, price: 124600, rationale: 'theo kế hoạch', thesis_id: 3, advice_id: 9 });
  assert.deepEqual(buildTrade({ ticker: 'FPT', side: 'BUY', qty: '100', price: '1' }).body, { ticker: 'FPT', qty: 100, price: 1 });
});

test('buildTrade: sell cannot exceed holdings; validation messages', () => {
  assert.match(buildTrade({ ticker: 'FPT', side: 'SELL', qty: '1500', price: '124600', held: 1000 }).errors.qty, /Chỉ đang nắm 1\.000 cp/);
  assert.equal(buildTrade({ ticker: 'FPT', side: 'SELL', qty: '500', price: '124600', held: 1000 }).path, '/api/v1/portfolio/sell');
  const e = buildTrade({ ticker: 'FPT', side: 'X', qty: '1,5', price: '-3' }).errors;
  assert.deepEqual(Object.keys(e).sort(), ['price', 'qty', 'side']);
  assert.ok(buildTrade({ ticker: 'FPT', side: 'BUY', qty: '', price: '' }).errors.price);
});
