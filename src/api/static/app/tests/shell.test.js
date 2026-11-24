// node --test — shell pieces: number format, strip view, session window, combobox keys.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { fmtNumber } from '../js/core/format.js';
import { inSession, stripView } from '../js/components/market-strip.js';
import { moveActive, TICKER_RE } from '../js/components/search-box.js';

test('fmtNumber: vi-VN grouping, fixed decimals, real minus', () => {
  assert.equal(fmtNumber(1284.564), '1.284,56');
  assert.equal(fmtNumber(1349.8, 1), '1.349,8');
  assert.equal(fmtNumber(-2.5, 1), '−2,5');
  assert.equal(fmtNumber(null), '—');
});

test('stripView: tone + sign + time of the numbers; empty state', () => {
  const out = String(stripView({
    items: [
      { symbol: 'VNINDEX', label: 'VN-Index', price: 1284.56, change: 6.1, change_ratio: 0.0048 },
      { symbol: 'VN30', label: 'VN30', price: 1352.1, change: -2.4, change_ratio: -0.0018 },
      { symbol: 'HNXINDEX', label: 'HNX', price: 231.4, change: 0, change_ratio: 0 },
    ],
    as_of_time: '2026-11-14T07:05:00Z',
  }));
  assert.match(out, /<b>VN-Index<\/b>[\s\S]*1\.284,56[\s\S]*class="chg up">\+0,48%/);
  assert.match(out, /class="chg down">−0,18%/);
  assert.match(out, /class="chg ref">0,00%/);
  assert.match(out, /Số liệu lúc <time datetime="2026-11-14T07:05:00Z">14:05<\/time>/);
  assert.match(String(stripView({ items: [] })), /Chưa có số liệu Market/);
});

test('inSession: Mon–Fri 09:00–15:00 ICT', () => {
  assert.equal(inSession(new Date('2026-11-16T02:00:00Z')), true); // Mon 09:00 ICT
  assert.equal(inSession(new Date('2026-11-16T08:00:00Z')), true); // Mon 15:00 ICT
  assert.equal(inSession(new Date('2026-11-16T08:01:00Z')), false);
  assert.equal(inSession(new Date('2026-11-16T01:59:00Z')), false);
  assert.equal(inSession(new Date('2026-11-15T03:00:00Z')), false); // Sunday
});

test('combobox: arrow keys wrap, Home/End jump, empty list has no highlight', () => {
  assert.equal(moveActive(-1, 'ArrowDown', 3), 0);
  assert.equal(moveActive(2, 'ArrowDown', 3), 0);
  assert.equal(moveActive(-1, 'ArrowUp', 3), 2);
  assert.equal(moveActive(0, 'ArrowUp', 3), 2);
  assert.equal(moveActive(1, 'Home', 3), 0);
  assert.equal(moveActive(0, 'End', 3), 2);
  assert.equal(moveActive(0, 'ArrowDown', 0), -1);
  assert.ok(TICKER_RE.test('FPT') && !TICKER_RE.test('FPT CORP'));
});

test('nav: five items in the same order on both bars; brand goes to Danh mục', async () => {
  const { readFileSync } = await import('node:fs');
  const index = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const want = [['#/danh-muc', 'Danh mục'], ['#/kiem-tra', 'Kiểm tra mã'], ['#/thi-truong', 'Thị trường'], ['#/phai-sinh', 'Phái sinh'], ['#/them', 'Thêm']];
  const top = index.match(/<nav class="tabs"[\s\S]*?<\/nav>/)[0];
  const bottom = index.match(/<nav class="bottom"[\s\S]*?<\/nav>/)[0];
  assert.deepEqual([...top.matchAll(/<a href="([^"]+)">([^<]+)<\/a>/g)].map((m) => [m[1], m[2]]), want);
  assert.deepEqual([...bottom.matchAll(/<a href="([^"]+)">.*?<span>([^<]+)<\/span>/g)].map((m) => [m[1], m[2]]), want);
  assert.match(index, /class="brand" href="#\/danh-muc"/);
});

test('router: empty hash falls back to /danh-muc', async () => {
  const { createRouter } = await import('../js/core/router.js');
  globalThis.location = { hash: '' };
  globalThis.addEventListener = () => {};
  let mounted = null;
  const outlet = { replaceChildren() {}, querySelector: () => null };
  const router = createRouter({ routes: [{ path: '/danh-muc', load: async () => ({ mount: () => { mounted = 'danh-muc'; } }) }], outlet });
  router.start();
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(mounted, 'danh-muc');
});
