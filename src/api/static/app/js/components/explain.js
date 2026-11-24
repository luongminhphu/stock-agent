// explain.js — "Con số này nghĩa là gì?": a native <details> under a card or chart that, on
// first open, asks POST /api/v2/explain for a 1–2 sentence reading of the numbers already on
// screen. The numbers travel in a data attribute (JSON, escaped by html``), so views stay pure.
//
// Only numbers are sent — no ticker, no names, no free text, nothing beyond what the card shows.
// The AI text is always labelled "AI diễn giải số liệu" (MASTER §1.4). When the endpoint does
// not exist yet (404/405, PR 3B not deployed) every disclosure is hidden for the session.
import { post } from '../core/api.js';
import { html, render } from '../core/escape.js';
import { linkTerms } from './term-text.js';

export const EXPLAIN_LABEL = 'AI diễn giải số liệu';
export const NO_EXPLAIN = 'Chưa có diễn giải cho con số này.';
const MAX_KEYS = 40;

/** Keep finite numbers (and arrays/objects of them) only; drop strings and anything else. */
export function onlyNumbers(value, depth = 0) {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (depth > 2 || value === null || typeof value !== 'object') return null;
  if (Array.isArray(value)) {
    const xs = value.slice(0, MAX_KEYS).map((v) => onlyNumbers(v, depth + 1)).filter((v) => v !== null);
    return xs.length ? xs : null;
  }
  const out = {};
  for (const [k, v] of Object.entries(value).slice(0, MAX_KEYS)) {
    const n = onlyNumbers(v, depth + 1);
    if (n !== null) out[k] = n;
  }
  return Object.keys(out).length ? out : null;
}

/**
 * The disclosure. `kind` names the card for the explain agent; `numbers` is a flat object of
 * the values the card shows (ratios as fractions). Renders nothing when there is no number.
 */
export function explainSlot(kind, numbers, summary = 'Con số này nghĩa là gì?') {
  const nums = onlyNumbers(numbers);
  if (!nums) return '';
  return html`<details class="explain" data-explain="${kind}" data-explain-numbers="${JSON.stringify(nums)}">
    <summary>${summary}</summary>
    <div class="explain-body" aria-live="polite"></div>
  </details>`;
}

/** Pure body for each state: loading | text | none | error. */
export function explainBody(state) {
  if (state.status === 'loading') return html`<p class="muted" role="status">Đang diễn giải…</p>`;
  if (state.status === 'text') {
    return html`<p class="src-label">${state.label || EXPLAIN_LABEL}</p><p class="explain-text">${state.html ?? state.text}</p>`;
  }
  if (state.status === 'error') {
    return html`<p class="muted">${NO_EXPLAIN}</p><button type="button" class="btn btn--quiet" data-explain-retry>Thử lại</button>`;
  }
  return html`<p class="muted">${NO_EXPLAIN}</p>`;
}

/**
 * One explain call. Resolves to {status: 'text', text, label} | {status: 'none'} |
 * {status: 'unavailable'} (endpoint missing) | {status: 'error'}. Never rejects.
 */
export async function requestExplain(kind, numbers, { send = post, level } = {}) {
  try {
    const body = { kind, numbers };
    if (level) body.level = level;
    const res = await send('/api/v2/explain', body);
    const d = res?.data ?? {};
    if (typeof d.text === 'string' && d.text.trim() && d.source !== 'none') {
      return { status: 'text', text: d.text.trim(), label: d.label || EXPLAIN_LABEL };
    }
    return { status: 'none' };
  } catch (err) {
    if (err?.status === 404 || err?.status === 405) return { status: 'unavailable' };
    return { status: 'error' };
  }
}

const cache = new Map(); // kind + numbers → settled text/none result (re-renders keep it)

/**
 * Wire every `details.explain` in `doc`: first open → loading → text / none / error.
 * `getLevel` gives the current explanation level; `findTerms` (optional) wraps glossary terms
 * in the returned text.
 */
export function installExplain({ doc = document, send = post, getLevel = () => null, findTerms = null } = {}) {
  async function fill(details) {
    const body = details.querySelector('.explain-body');
    if (!body) return;
    const kind = details.getAttribute('data-explain');
    let numbers;
    try { numbers = JSON.parse(details.getAttribute('data-explain-numbers') || 'null'); } catch { numbers = null; }
    const level = getLevel();
    const key = `${kind}|${level}|${JSON.stringify(numbers)}`;
    let state = cache.get(key);
    if (!state) {
      details.dataset.state = 'loading';
      render(body, explainBody({ status: 'loading' }));
      state = await requestExplain(kind, numbers, { send, level });
      if (state.status === 'unavailable') {
        doc.documentElement.setAttribute('data-explain-off', '');
        state = { status: 'none' };
      } else if (state.status === 'text' && findTerms) {
        state = { ...state, html: await findTerms(state.text).then((m) => linkTerms(state.text, m)).catch(() => null) };
      }
      if (state.status !== 'error') cache.set(key, state);
    }
    details.dataset.state = state.status;
    if (body.isConnected !== false) render(body, explainBody(state));
  }

  doc.addEventListener('toggle', (e) => {
    const d = e.target;
    if (!d?.matches?.('details.explain') || !d.open) return;
    if (d.dataset.state === 'text' || d.dataset.state === 'none' || d.dataset.state === 'loading') return;
    fill(d);
  }, true); // `toggle` does not bubble
  doc.addEventListener('click', (e) => {
    const retry = e.target?.closest?.('[data-explain-retry]');
    if (!retry) return;
    const d = retry.closest('details.explain');
    if (!d) return;
    delete d.dataset.state;
    d.querySelector('summary')?.focus(); // the retry button is about to be replaced
    fill(d);
  });
  return { fill };
}

export function clearExplainCache() { cache.clear(); }
