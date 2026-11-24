// node --test — "Kiểm tra mã": recent tickers (storage may fail) and the pure view.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { RECENT_KEY, RECENT_MAX, checkView, pushRecent, readRecent } from '../js/screens/check/view.js';

const memory = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)) };
};
const broken = { getItem: () => { throw new Error('denied'); }, setItem: () => { throw new Error('denied'); } };

test('pushRecent: newest first, no duplicates, capped at RECENT_MAX', () => {
  const s = memory();
  assert.deepEqual(readRecent(s), []);
  for (const t of ['A1', 'B2', 'C3', 'D4', 'E5', 'F6', 'G7', 'H8', 'I9']) pushRecent(t, s);
  assert.equal(readRecent(s).length, RECENT_MAX);
  assert.deepEqual(pushRecent('C3', s).slice(0, 3), ['C3', 'I9', 'H8']);
  assert.equal(readRecent(s).filter((t) => t === 'C3').length, 1);
  assert.ok(!readRecent(s).includes('A1'));
  assert.match(s.getItem(RECENT_KEY), /^\["C3"/);
});

test('storage that throws or holds junk → empty list, never an exception', () => {
  assert.deepEqual(readRecent(broken), []);
  assert.deepEqual(pushRecent('FPT', broken), []);
  const s = memory();
  s.setItem(RECENT_KEY, '{oops');
  assert.deepEqual(readRecent(s), []);
  s.setItem(RECENT_KEY, '{"a":1}');
  assert.deepEqual(readRecent(s), []);
  s.setItem(RECENT_KEY, '["fpt","<b>",3,"HPG"]');
  assert.deepEqual(readRecent(s), ['HPG']);
});

test('checkView: search box always; recent tickers are links, escaped', () => {
  const empty = String(checkView([]));
  assert.match(empty, /role="combobox"/);
  assert.match(empty, /Kiểm tra mã/);
  assert.doesNotMatch(empty, /Mã đã xem gần đây/);
  const out = String(checkView(['FPT', '<b>']));
  assert.match(out, /href="#\/ma\/FPT"/);
  assert.doesNotMatch(out, /<b>/);
});
