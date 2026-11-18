// node --test — glossary client (lookup), term toggletip, "Con số này nghĩa là gì?",
// Cơ bản/Chuyên sâu level and the AI suggestion review page.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { allTerms, fold, glossaryLoaded, loadGlossary, lookup, resetGlossary, setGlossary } from '../js/core/glossary.js';
import { applyLevel, currentLevel, loadLevel, mountLevelToggle, saveLevel } from '../js/core/level.js';
import { POP_ID, installTerms, term, termCard } from '../js/components/term.js';
import { linkTerms } from '../js/components/term-text.js';
import { EXPLAIN_LABEL, NO_EXPLAIN, explainBody, explainSlot, installExplain, onlyNumbers, requestExplain } from '../js/components/explain.js';
import { explainNumbers, statSectionView } from '../js/screens/ticker/base-rate-card.js';
import { basisView } from '../js/screens/derivatives/view.js';
import { filterTerms, requestSuggestion, reviewError, reviewSuggestion, suggestionsView, termsView } from '../js/screens/glossary/view.js';
import { FakeEl, fakeDocument, fakeWindow } from './_fakedom.js';

const TERMS = [
  { key: 'stop_loss', term: 'Stop-loss', aliases: ['cắt lỗ', 'mức sai'], definition: 'Mức giá bán để chặn lỗ.', example: 'Mua 100, đặt 92.', why: 'Giữ lỗ nhỏ.', level: 'co_ban', source: 'seed', ai_explained: false, label: null },
  { key: 'p10_p90', term: 'P10 / P90', aliases: ['P10', 'P90'], definition: 'Khoảng 10%–90% kết quả.', example: '', why: '', level: 'chuyen_sau', source: 'seed', ai_explained: false, label: null },
  { key: 'dao_han', term: 'Đáo hạn <x>', aliases: ['ngày đáo hạn'], definition: 'Ngày <b>hết hạn</b>.', example: 'x', why: 'y', level: 'chuyen_sau', source: 'ai', ai_explained: true, label: 'AI giải thích' },
];

test('fold mirrors the server lookup form: case, diacritics, đ, separators', () => {
  assert.equal(fold('Cắt lỗ'), 'cat lo');
  assert.equal(fold('STOP-LOSS'), 'stop loss');
  assert.equal(fold('stop_loss'), 'stop loss');
  assert.equal(fold('  Đáo   hạn '), 'dao han');
  assert.equal(fold('P10–P90'), 'p10 p90');
});

test('lookup: key, display term or alias, diacritics-insensitive; unknown → null', () => {
  resetGlossary({ storage: null });
  assert.equal(lookup('stop_loss'), null); // not loaded yet
  setGlossary(TERMS);
  assert.ok(glossaryLoaded());
  for (const q of ['stop_loss', 'Stop-loss', 'STOP LOSS', 'cắt lỗ', 'cat lo', 'CAT-LO', 'muc sai']) assert.equal(lookup(q)?.key, 'stop_loss', q);
  assert.equal(lookup('ngay dao han')?.key, 'dao_han');
  assert.equal(lookup('p10')?.key, 'p10_p90');
  assert.equal(lookup('không có'), null);
  assert.deepEqual(allTerms().map((t) => t.key), ['stop_loss', 'p10_p90', 'dao_han']);
});

test('loadGlossary: one GET per session, session cache reused, failure never rejects', async () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: (k) => store.delete(k) };
  resetGlossary({ storage });
  let calls = 0;
  const fetcher = async (path) => { calls += 1; assert.equal(path, '/api/v2/glossary'); return { data: { items: TERMS } }; };
  await Promise.all([loadGlossary({ fetcher, storage }), loadGlossary({ fetcher, storage })]);
  await loadGlossary({ fetcher, storage });
  assert.equal(calls, 1);
  resetGlossary({ storage: null }); // memory only: the session copy answers
  await loadGlossary({ fetcher, storage });
  assert.equal(calls, 1);
  assert.equal(lookup('cắt lỗ')?.key, 'stop_loss');
  resetGlossary({ storage });
  assert.equal(await loadGlossary({ fetcher: async () => { throw new Error('offline'); }, storage }), null);
  assert.equal(glossaryLoaded(), false);
  const broken = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); }, removeItem() {} };
  await loadGlossary({ fetcher, storage: broken });
  assert.equal(lookup('stop_loss')?.term, 'Stop-loss');
});

test('term(): a real button with toggletip ARIA; label escaped; unknown key → plain text once loaded', () => {
  resetGlossary({ storage: null });
  const before = String(term('stop_loss', 'Stop-<loss>'));
  assert.match(before, /^<button type="button" class="term" data-term="stop_loss" aria-expanded="false" aria-controls="term-pop">Stop-&lt;loss&gt;<\/button>$/);
  setGlossary(TERMS);
  assert.match(String(term('cắt lỗ')), /data-term="stop_loss"[^>]*>Stop-loss</); // alias → canonical key + display term
  assert.equal(String(term('khong_co', 'Chữ thường')), 'Chữ thường');
});

test('popover content: every field escaped, level chip, "AI giải thích" only for AI terms', () => {
  const ai = String(termCard(TERMS[2]));
  assert.ok(!ai.includes('<b>') && !ai.includes('<x>'));
  assert.match(ai, /Đáo hạn &lt;x&gt;/);
  assert.match(ai, /Ngày &lt;b&gt;hết hạn&lt;\/b&gt;\./);
  assert.match(ai, /Chuyên sâu/);
  assert.match(ai, /AI giải thích/);
  assert.match(ai, /Vì sao quan trọng:<\/span> y/);
  const seed = String(termCard(TERMS[0]));
  assert.match(seed, /Cơ bản/);
  assert.doesNotMatch(seed, /AI giải thích/);
  assert.match(String(termCard(null)), /Chưa có định nghĩa/);
});

function termButton(doc, key) {
  const b = new FakeEl('button', doc);
  b.className = 'term';
  b.setAttribute('data-term', key);
  b.setAttribute('aria-expanded', 'false');
  doc.body.append(b);
  return b;
}

test('toggletip: Enter/Space (click) opens, click again closes; Esc closes and keeps focus on the term', () => {
  setGlossary(TERMS);
  for (const popover of [true, false]) {
    const doc = fakeDocument({ popover });
    const win = fakeWindow();
    const ctl = installTerms({ doc, win });
    const pop = doc.body.querySelector(`#${POP_ID}`) ?? ctl.pop;
    assert.equal(pop.getAttribute('role'), 'tooltip');
    assert.equal(pop.getAttribute('popover'), popover ? 'auto' : null);
    const btn = termButton(doc, 'stop_loss');
    btn.focus();
    // Enter / Space on a <button> fire `click`.
    doc.dispatch('pointerdown', { target: btn });
    doc.dispatch('click', { target: btn });
    assert.equal(btn.getAttribute('aria-expanded'), 'true');
    assert.equal(btn.getAttribute('aria-describedby'), POP_ID);
    assert.match(pop.innerHTML, /Mức giá bán để chặn lỗ/);
    assert.equal(popover ? pop.open : !pop.hidden, true);
    doc.dispatch('pointerdown', { target: btn });
    doc.dispatch('click', { target: btn });
    assert.equal(btn.getAttribute('aria-expanded'), 'false');
    assert.equal(btn.getAttribute('aria-describedby'), null);
    // open again, then Esc
    doc.dispatch('click', { target: btn });
    assert.equal(btn.getAttribute('aria-expanded'), 'true');
    if (popover) pop.hidePopover(); // the browser handles Esc for native popovers → `toggle`
    else assert.ok(doc.dispatch('keydown', { key: 'Escape', target: btn }).defaultPrevented);
    assert.equal(btn.getAttribute('aria-expanded'), 'false');
    assert.equal(doc.activeElement, btn);
    assert.equal(ctl.current, null);
  }
});

test('toggletip: hover opens after a delay and hover-out closes; a pinned (clicked) one stays', () => {
  const doc = fakeDocument({ popover: true });
  const win = fakeWindow();
  installTerms({ doc, win });
  const btn = termButton(doc, 'p10_p90');
  doc.dispatch('pointerover', { target: btn, pointerType: 'mouse' });
  assert.equal(btn.getAttribute('aria-expanded'), 'false');
  win.flush();
  assert.equal(btn.getAttribute('aria-expanded'), 'true');
  doc.dispatch('pointerout', { target: btn, relatedTarget: null });
  win.flush();
  assert.equal(btn.getAttribute('aria-expanded'), 'false');
  doc.dispatch('pointerover', { target: btn, pointerType: 'touch' }); // touch: tap only
  win.flush();
  assert.equal(btn.getAttribute('aria-expanded'), 'false');
  doc.dispatch('click', { target: btn });
  doc.dispatch('pointerout', { target: btn, relatedTarget: null });
  win.flush();
  assert.equal(btn.getAttribute('aria-expanded'), 'true');
});

test('linkTerms: glossary matches become term buttons, the rest stays escaped text', () => {
  setGlossary(TERMS);
  const text = 'Giá <chạm> cắt lỗ rồi P10 thấp.';
  const out = String(linkTerms(text, [{ key: 'stop_loss', start: 11, end: 17, text: 'cắt lỗ' }, { key: 'p10_p90', start: 22, end: 25 }, { key: 'x', start: 2, end: 99 }]));
  assert.match(out, /^Giá &lt;chạm&gt; <button[^>]*data-term="stop_loss"[^>]*>cắt lỗ<\/button> rồi <button[^>]*data-term="p10_p90"[^>]*>P10<\/button> thấp\.$/);
  assert.equal(String(linkTerms('<b>', [])), '&lt;b&gt;');
});

test('explain slot: numbers only (strings dropped), escaped JSON in an attribute, nothing when no number', () => {
  assert.deepEqual(onlyNumbers({ a: 1, b: 'FPT', c: NaN, d: [1, 'x', { e: 2 }], f: null }), { a: 1, d: [1, { e: 2 }] });
  const out = String(explainSlot('base_rate', { p50: 0.021, ticker: '<FPT>' }));
  assert.match(out, /<details class="explain" data-explain="base_rate" data-explain-numbers="\{&quot;p50&quot;:0\.021\}">/);
  assert.match(out, /<summary>Con số này nghĩa là gì\?<\/summary>/);
  assert.ok(!out.includes('FPT'));
  assert.equal(explainSlot('x', { name: 'a' }), '');
  // liquidity never sends the owner's position value
  assert.equal(explainNumbers('liquidity', { adtv20: 1e9, exit_position_value: 5e8 }).exit_position_value, undefined);
});

test('explain body states: loading / text (labelled, escaped) / none / error with retry', () => {
  assert.match(String(explainBody({ status: 'loading' })), /role="status">Đang diễn giải…/);
  const t = String(explainBody({ status: 'text', text: 'Giá <b>cao</b>.', label: EXPLAIN_LABEL }));
  assert.match(t, /AI diễn giải số liệu[\s\S]*Giá &lt;b&gt;cao&lt;\/b&gt;\./);
  assert.match(String(explainBody({ status: 'none' })), new RegExp(NO_EXPLAIN));
  const e = String(explainBody({ status: 'error' }));
  assert.match(e, new RegExp(NO_EXPLAIN));
  assert.match(e, /data-explain-retry/);
});

test('requestExplain: POST shape, text / null / 404 (feature hidden) / 500', async () => {
  let sent = null;
  const ok = await requestExplain('drawdown', { current_drawdown: -0.1 }, { level: 'co_ban', send: async (path, body) => { sent = [path, body]; return { data: { text: ' Đang sâu hơn thường lệ. ', source: 'ai', label: 'AI diễn giải số liệu' } }; } });
  assert.deepEqual(sent, ['/api/v2/explain', { kind: 'drawdown', numbers: { current_drawdown: -0.1 }, level: 'co_ban' }]);
  assert.deepEqual(ok, { status: 'text', text: 'Đang sâu hơn thường lệ.', label: 'AI diễn giải số liệu' });
  assert.deepEqual(await requestExplain('k', {}, { send: async () => ({ data: { text: null, source: 'none' } }) }), { status: 'none' });
  assert.deepEqual(await requestExplain('k', {}, { send: async () => { throw Object.assign(new Error('x'), { status: 404 }); } }), { status: 'unavailable' });
  assert.deepEqual(await requestExplain('k', {}, { send: async () => { throw Object.assign(new Error('x'), { status: 500 }); } }), { status: 'error' });
  assert.deepEqual(await requestExplain('k', {}, { send: async () => { throw new TypeError('Failed to fetch'); } }), { status: 'error' });
});

function explainDetails(doc, kind, numbers) {
  const d = new FakeEl('details', doc);
  d.className = 'explain';
  d.setAttribute('data-explain', kind);
  d.setAttribute('data-explain-numbers', JSON.stringify(numbers));
  const body = new FakeEl('div', doc);
  body.className = 'explain-body';
  d.append(body);
  doc.body.append(d);
  return { d, body };
}

test('explain disclosure: first open loads once, then text; 404 hides every disclosure', async () => {
  const doc = fakeDocument();
  let calls = 0;
  let release;
  const send = (path) => { calls += 1; assert.equal(path, '/api/v2/explain'); return new Promise((r) => { release = r; }); };
  const ctl = installExplain({ doc, send, getLevel: () => 'chuyen_sau' });
  const { d, body } = explainDetails(doc, 'base_rate', { p50: 0.5 });
  const filling = ctl.fill(d);
  assert.equal(d.dataset.state, 'loading');
  assert.match(body.innerHTML, /Đang diễn giải/);
  release({ data: { text: 'Một nửa số đợt có lãi.', source: 'ai' } });
  await filling;
  assert.equal(d.dataset.state, 'text');
  assert.match(body.innerHTML, /AI diễn giải số liệu[\s\S]*Một nửa số đợt có lãi\./);
  // same numbers again (after a re-render): cached, no second call
  const again = explainDetails(doc, 'base_rate', { p50: 0.5 });
  await ctl.fill(again.d);
  assert.equal(calls, 1);
  assert.match(again.body.innerHTML, /Một nửa số đợt có lãi/);

  const doc2 = fakeDocument();
  const ctl2 = installExplain({ doc: doc2, send: async () => { throw Object.assign(new Error('nf'), { status: 404 }); } });
  const x = explainDetails(doc2, 'drawdown', { a: 1 });
  await ctl2.fill(x.d);
  assert.ok(doc2.documentElement.hasAttribute('data-explain-off'));
  assert.match(x.body.innerHTML, /Chưa có diễn giải/);

  const doc3 = fakeDocument();
  const ctl3 = installExplain({ doc: doc3, send: async () => { throw Object.assign(new Error('boom'), { status: 503 }); } });
  const y = explainDetails(doc3, 'liquidity', { a: 2 });
  await ctl3.fill(y.d);
  assert.equal(y.d.dataset.state, 'error');
  assert.match(y.body.innerHTML, /Chưa có diễn giải[\s\S]*data-explain-retry/);
  assert.ok(!doc3.documentElement.hasAttribute('data-explain-off'));
});

test('level: Cơ bản by default hides .adv-only (CSS rule), toggle sets data-level + aria-pressed and PUTs', async () => {
  const css = readFileSync(new URL('../css/components.css', import.meta.url), 'utf8');
  assert.match(css, /:root:not\(\[data-level="chuyen_sau"\]\) \.adv-only \{ display: none !important; \}/);
  // advanced elements are marked: P10/P90 columns of the Base rate table, detail lines, basis range
  const sec = String(statSectionView('baserate', 'Base rate', { available: true, summary: 's', detail: ['kỹ thuật'], data: { horizons: [{ horizon: 20, label: '1 tháng', hits: 1, n_episodes: 40, p10: -0.1, p50: 0.01, p90: 0.1 }] } }));
  assert.equal((sec.match(/<th scope="col" class="adv-only">/g) ?? []).length, 2);
  assert.equal((sec.match(/<td class="adv-only">/g) ?? []).length, 2);
  assert.match(sec, /<ul class="notes adv-only"><li>kỹ thuật/);
  assert.match(sec, /1\/40 lần/); // frequency + n stay visible
  assert.match(String(basisView({ current: 1, median: 2, p10: 0, p90: 4, samples: 300 })), /<dt class="adv-only">/);

  const root = new FakeEl('html');
  assert.equal(currentLevel(root), 'co_ban');
  const doc = fakeDocument();
  const group = new FakeEl('div', doc);
  const b1 = new FakeEl('button', doc); b1.setAttribute('data-level', 'co_ban');
  const b2 = new FakeEl('button', doc); b2.setAttribute('data-level', 'chuyen_sau');
  group.append(b1, b2);
  const local = new Map();
  const storage = { getItem: (k) => local.get(k) ?? null, setItem: (k, v) => local.set(k, v) };
  const puts = [];
  const ready = mountLevelToggle(group, { root, storage, fetcher: async () => { throw new Error('offline'); }, send: async (p, b) => { puts.push([p, b]); } });
  assert.equal(root.getAttribute('data-level'), 'co_ban');
  assert.equal(b1.getAttribute('aria-pressed'), 'true');
  assert.equal(await ready, 'co_ban');
  for (const fn of group.listeners.get('click')) fn({ target: b2 });
  assert.equal(root.getAttribute('data-level'), 'chuyen_sau');
  assert.equal(b2.getAttribute('aria-pressed'), 'true');
  assert.equal(b1.getAttribute('aria-pressed'), 'false');
  assert.deepEqual(puts, [['/api/v2/settings/level', { level: 'chuyen_sau' }]]);
  assert.equal(local.get('explain-level'), 'chuyen_sau');
  // server value wins on load; local value is the fallback when GET fails
  assert.equal(await loadLevel({ storage, fetcher: async () => ({ data: { level: 'co_ban' } }) }), 'co_ban');
  assert.equal(await loadLevel({ storage: { getItem: () => 'chuyen_sau', setItem() {} }, fetcher: async () => { throw new Error('x'); } }), 'chuyen_sau');
  assert.equal(await saveLevel('bogus', { storage, send: async () => { throw new Error('500'); } }), false);
  assert.equal(applyLevel('nope', { root }), 'co_ban');
});

test('review page: search is diacritics-insensitive, approve/reject call the right routes, request form', async () => {
  assert.deepEqual(filterTerms(TERMS, 'cat lo').map((t) => t.key), ['stop_loss']);
  assert.deepEqual(filterTerms(TERMS, 'DAO HAN').map((t) => t.key), ['dao_han']);
  assert.equal(filterTerms(TERMS, '').length, 3);
  const list = String(termsView(TERMS, '<q>'));
  assert.match(list, /value="&lt;q&gt;"/);
  assert.match(list, /Chưa có thuật ngữ khớp “&lt;q&gt;”/);

  const sug = String(suggestionsView([{ id: 7, key: 'roe', term: 'ROE <i>', definition: 'Lợi nhuận trên vốn.', example: '', why: '', level: 'co_ban', status: 'pending', label: 'AI giải thích', created_at: '2026-11-18T03:00:00Z' }]));
  assert.match(sug, /ROE &lt;i&gt;/);
  assert.match(sug, /AI giải thích/);
  assert.match(sug, /data-gl-approve="7"[^>]*>Duyệt</);
  assert.match(sug, /data-gl-reject="7"[^>]*>Từ chối</);
  assert.match(String(suggestionsView([])), /Không có đề xuất AI nào chờ duyệt/);

  const calls = [];
  const send = async (p, b) => { calls.push([p, b]); return { data: {} }; };
  await reviewSuggestion(7, 'approve', { send });
  await reviewSuggestion(8, 'reject', { send });
  assert.deepEqual(calls, [['/api/v2/glossary/suggestions/7/approve', {}], ['/api/v2/glossary/suggestions/8/reject', {}]]);
  assert.throws(() => reviewSuggestion(1, 'delete', { send }));
  assert.match(reviewError({ status: 409, code: 'TERM_DUPLICATE' }), /đã có trong bảng/);
  assert.match(reviewError({ status: 500 }), /mã 500/);

  calls.length = 0;
  assert.deepEqual(await requestSuggestion('  ', { send }), { error: 'Nhập thuật ngữ cần giải thích.' });
  assert.deepEqual(await requestSuggestion(' ROE ', { send }), { ok: true });
  assert.deepEqual(calls, [['/api/v2/glossary/suggestions', { term: 'ROE' }]]);
  assert.deepEqual(await requestSuggestion('ROE', { send: async () => { throw Object.assign(new Error('nf'), { status: 404 }); } }), { unavailable: true });
  assert.match(String(suggestionsView([], { available: false })), /Chưa bật tính năng/);
});
