// node --test src/api/static/app/tests/  — pure core modules, no DOM, no dependencies.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { esc, html, raw } from '../js/core/escape.js';
import { confidenceLabel, fmtFreq, fmtPct, fmtPrice, priceTone } from '../js/core/format.js';
import { compile } from '../js/core/router.js';
import { createStore } from '../js/core/store.js';
import { ApiError, request, setUnauthorizedHandler } from '../js/core/api.js';

test('esc + html escape every interpolation', () => {
  assert.equal(esc(`<img src=x onerror="a('b')">&`), '&lt;img src=x onerror=&quot;a(&#39;b&#39;)&quot;&gt;&amp;');
  const evil = '<script>alert(1)</script>';
  assert.equal(String(html`<b title="${evil}">${evil}</b>`),
    '<b title="&lt;script&gt;alert(1)&lt;/script&gt;">&lt;script&gt;alert(1)&lt;/script&gt;</b>');
  assert.equal(String(html`<ul>${['a', '<b>'].map((x) => html`<li>${x}</li>`)}</ul>`), '<ul><li>a</li><li>&lt;b&gt;</li></ul>');
  assert.equal(String(html`${raw('<i></i>')}${null}${false}${0}`), '<i></i>0');
});

test('Vietnamese number formats', () => {
  assert.equal(fmtPrice(124600), '124.600');
  assert.equal(fmtPrice(-3500.4), '−3.500');
  assert.equal(fmtPrice(null), '—');
  assert.equal(fmtPct(0.0533, { digits: 2 }), '+5,33%');
  assert.equal(fmtPct(-0.0877, { digits: 2 }), '−8,77%');
  assert.equal(fmtPct(0), '0,0%');
  assert.equal(fmtFreq(9, 14), '9/14');
  assert.deepEqual([3, 5, 9, 10, 19, 20].map(confidenceLabel), ['không đủ', 'thấp', 'thấp', 'vừa', 'vừa', 'cao']);
});

test('VN price tone: ceiling/floor before up/down', () => {
  const lim = { ref: 61200, ceil: 65400, floor: 57000 };
  assert.equal(priceTone(65400, lim), 'ceil');
  assert.equal(priceTone(57000, lim), 'floor');
  assert.equal(priceTone(62000, lim), 'up');
  assert.equal(priceTone(61000, lim), 'down');
  assert.equal(priceTone(61200, lim), 'ref');
});

test('router patterns + deep links', () => {
  assert.deepEqual(compile('/ma/:ticker')('/ma/FPT'), { ticker: 'FPT' });
  assert.equal(compile('/ma/:ticker')('/ma/FPT/x'), null);
  assert.deepEqual(compile('/hom-nay')('/hom-nay'), {});
});

test('store: latest load wins, states', async () => {
  let resolveSlow;
  const store = createStore((p, signal) => (p === 'slow'
    ? new Promise((r, j) => { resolveSlow = r; signal.addEventListener('abort', () => j(Object.assign(new Error('x'), { name: 'AbortError' }))); })
    : Promise.resolve(p === 'none' ? [] : [p])));
  const seen = [];
  store.subscribe((s) => seen.push(s.status));
  const slow = store.load('slow');
  await store.load('fast');
  resolveSlow(['stale']);
  await slow;
  assert.deepEqual(store.state.data, ['fast']);
  await store.load('none');
  assert.equal(store.state.status, 'empty');
});

test('api: dedups GETs, normalises v2 and v1 errors, 401 handler', async () => {
  let calls = 0;
  const ok = async () => { calls++; return new Response('{"a":1}', { status: 200 }); };
  const [a, b] = await Promise.all([request('/x', { fetchImpl: ok }), request('/x', { fetchImpl: ok })]);
  assert.deepEqual(a, b);
  assert.equal(calls, 1);

  const v2 = async () => new Response(JSON.stringify({ error: { code: 'INTERNAL', message: 'Lỗi máy chủ', trace_id: 'abc12345' } }), { status: 500 });
  await assert.rejects(request('/y', { fetchImpl: v2 }), (e) => e instanceof ApiError && e.traceId === 'abc12345' && e.code === 'INTERNAL');
  const v1 = async () => new Response(JSON.stringify({ detail: 'Không tìm thấy thesis 999' }), { status: 404 });
  await assert.rejects(request('/z', { fetchImpl: v1 }), /thesis 999/);

  let redirected = false;
  setUnauthorizedHandler(() => { redirected = true; });
  await assert.rejects(request('/w', { fetchImpl: async () => new Response('', { status: 401 }) }));
  assert.ok(redirected);
});

// ── screen cache (stale-while-revalidate, 10/12/2026) ─────────────────────────
import { forget, recall, remember, MAX_ENTRIES } from '../js/core/screen-cache.js';

const statuses = (store) => { const seen = []; store.subscribe((s) => seen.push({ ...s })); return seen; };

test('store shows cached data immediately then refreshes', async () => {
  forget();
  const first = createStore(async () => ({ v: 1 }), { cacheKey: '/s' });
  await first.load();
  let release;
  const second = createStore(() => new Promise((r) => { release = () => r({ v: 2 }); }), { cacheKey: '/s' });
  const seen = statuses(second);
  const p = second.load();
  assert.equal(seen.at(-1).status, 'ready');
  assert.deepEqual(seen.at(-1).data, { v: 1 });
  assert.equal(seen.at(-1).refreshing, true);
  release();
  await p;
  assert.deepEqual(seen.at(-1).data, { v: 2 });
  assert.equal(seen.at(-1).refreshing, false);
  assert.ok(!seen.some((s) => s.status === 'loading'));
});

test('background refresh error keeps cached data', async () => {
  forget();
  await createStore(async () => ({ v: 1 }), { cacheKey: '/e' }).load();
  const store = createStore(async () => { throw new Error('offline'); }, { cacheKey: '/e' });
  const seen = statuses(store);
  await store.load();
  assert.equal(seen.at(-1).status, 'ready');
  assert.deepEqual(seen.at(-1).data, { v: 1 });
  assert.equal(seen.at(-1).refreshing, false);
});

test('cacheKey may be a function of the load params', async () => {
  forget();
  await createStore(async (p) => ({ p }), { cacheKey: (p) => `/t/${p}` }).load('FPT');
  assert.deepEqual(recall('/t/FPT'), { p: 'FPT' });
  assert.equal(recall('/t/HPG'), undefined);
});

test('write request clears screen cache, a failed one does not', async () => {
  remember('k', 1);
  const fail = async () => new Response('{"detail":"x"}', { status: 500, headers: { 'Content-Type': 'application/json' } });
  await assert.rejects(request('/x', { method: 'POST', body: {}, fetchImpl: fail }));
  assert.equal(recall('k'), 1);
  const ok = async () => new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
  await request('/x', { method: 'POST', body: {}, fetchImpl: ok });
  assert.equal(recall('k'), undefined);
});

test('screen cache evicts beyond MAX_ENTRIES', () => {
  forget();
  for (let i = 0; i <= MAX_ENTRIES; i += 1) remember(`k${i}`, i);
  assert.equal(recall('k0'), undefined);
  assert.equal(recall(`k${MAX_ENTRIES}`), MAX_ENTRIES);
});

test('a write during a load is not overwritten by the pre-write response', async () => {
  forget();
  const store = createStore(async () => { forget(); return { v: 'before-write' }; }, { cacheKey: '/w' });
  await store.load();
  assert.equal(recall('/w'), undefined);
});
