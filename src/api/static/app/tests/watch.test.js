import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildWatch } from '../js/screens/board/watch-dialog.js';

test('watch: uppercases, trims, note optional', () => {
  assert.deepEqual(buildWatch({ ticker: ' fpt ', note: '' }).body, { ticker: 'FPT' });
  assert.deepEqual(buildWatch({ ticker: 'hpg', note: ' chờ thép hồi ' }).body, { ticker: 'HPG', note: 'chờ thép hồi' });
});

test('watch: invalid tickers rejected next to the field', () => {
  assert.match(buildWatch({ ticker: '' }).errors.ticker, /Nhập Ticker/);
  assert.match(buildWatch({ ticker: 'F-T' }).errors.ticker, /chữ và số/);
  assert.match(buildWatch({ ticker: 'AB' }).errors.ticker, /3–10/);
});
