// term-text.js — wrap glossary terms found by POST /api/v2/glossary/find in a paragraph.
// Built from spans: plain text segments are escaped by html``, matches become term() buttons.
// No markup string is ever parsed.
import { post } from '../core/api.js';
import { html } from '../core/escape.js';
import { term } from './term.js';

/**
 * Pure: `text` + server matches ({key, start, end}, code-point offsets on the NFC text, sorted,
 * non-overlapping) → SafeHtml. Invalid or overlapping matches are skipped, never trusted.
 */
export function linkTerms(text, matches) {
  const chars = Array.from(String(text ?? '').normalize('NFC'));
  const parts = [];
  let at = 0;
  for (const m of matches ?? []) {
    const s = Number(m?.start);
    const e = Number(m?.end);
    if (!Number.isInteger(s) || !Number.isInteger(e) || s < at || e <= s || e > chars.length || !m.key) continue;
    if (s > at) parts.push(chars.slice(at, s).join(''));
    parts.push(term(m.key, chars.slice(s, e).join('')));
    at = e;
  }
  if (at < chars.length) parts.push(chars.slice(at).join(''));
  return html`${parts}`;
}

/** POST /api/v2/glossary/find → matches (empty on any failure). */
export async function findTerms(text, { send = post } = {}) {
  try {
    const res = await send('/api/v2/glossary/find', { text: String(text).slice(0, 4000) });
    return res?.data?.matches ?? [];
  } catch {
    return [];
  }
}
